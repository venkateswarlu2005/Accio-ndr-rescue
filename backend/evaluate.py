"""Run the pilot conversation set against an authorized Dellivery sandbox."""

import argparse
import json
import os
import statistics
import time
from collections import defaultdict
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()


def wait_for_poll(client: httpx.Client, base_url: str, timeout_seconds: int) -> dict:
    response = client.post(f"{base_url}/api/admin/poll")
    response.raise_for_status()
    job_id = response.json().get("id")
    if not job_id:
        return response.json()
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        status = client.get(f"{base_url}/api/admin/poll/status")
        status.raise_for_status()
        job = status.json()
        if job.get("id") == job_id and job.get("status") == "succeeded":
            return job.get("result", {})
        if job.get("id") == job_id and job.get("status") == "failed":
            raise RuntimeError(f"TMS poll failed: {job.get('error', 'unknown error')}")
        time.sleep(2)
    raise TimeoutError("TMS poll did not finish before the configured timeout")


def run(args: argparse.Namespace) -> dict:
    samples_path = Path(args.samples)
    samples = [json.loads(line) for line in samples_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not samples:
        raise ValueError(f"No evaluation conversations found in {samples_path}")
    if not args.tms_key:
        raise ValueError("Set TMS_API_KEY or pass --tms-key for the authorized sandbox")

    base_url = args.base_url.rstrip("/")
    outcomes: list[dict] = []
    latencies: list[float] = []
    used_ids: set[str] = set()
    write_attempts = write_successes = 0

    with httpx.Client(timeout=120) as client:
        poll_result = wait_for_poll(client, base_url, args.poll_timeout)
        for index, sample in enumerate(samples, start=1):
            brand = sample.get("brand", "")
            ndr = client.get(
                f"{base_url}/api/admin/ndrs",
                params={"reason": sample["reason_code"], "brand": brand, "limit": 500},
            )
            ndr.raise_for_status()
            candidate = next((row for row in ndr.json().get("shipments", []) if row["id"] not in used_ids), None)
            if candidate is None:
                outcomes.append({"id": sample.get("conversation_id"), "brand": brand, "language": sample.get("language"), "reason": sample["reason_code"], "error": "No unused shipment matched this brand and reason"})
                continue
            used_ids.add(candidate["id"])

            started = client.post(
                f"{base_url}/api/eval/conversations",
                json={"awb": candidate["awb"], "tms_api_key": args.tms_key, "brand": brand},
            )
            if started.is_error:
                outcomes.append({"id": sample.get("conversation_id"), "brand": brand, "language": sample.get("language"), "reason": sample["reason_code"], "error": f"Conversation start failed: HTTP {started.status_code}"})
                continue
            conversation_id = started.json()["conversation_id"]
            began = time.monotonic()
            error = None
            for turn in sample.get("customer_turns", []):
                result = client.post(f"{base_url}/api/eval/conversations/{conversation_id}/messages", json={"text": turn})
                if result.is_error:
                    error = f"Message failed: HTTP {result.status_code}"
                    break
            if not sample.get("customer_turns"):
                client.post(f"{base_url}/api/conversations/{conversation_id}/reminder").raise_for_status()

            details_response = client.get(f"{base_url}/api/shipments/{candidate['id']}")
            details_response.raise_for_status()
            details = details_response.json()
            actual = (details.get("conversation") or {}).get("outcome") or "unresolved"
            operations = details.get("operations", [])
            write_attempts += len(operations)
            write_successes += sum(operation.get("status") == "succeeded" for operation in operations)
            row = {
                "id": sample.get("conversation_id"),
                "brand": brand,
                "language": sample.get("language"),
                "reason": sample["reason_code"],
                "gold": sample.get("gold", {}).get("action"),
                "actual": actual,
                "correct": actual == sample.get("gold", {}).get("action"),
                "runtime_seconds": round(time.monotonic() - began, 3),
                "tms_operations": len(operations),
            }
            if error:
                row["error"] = error
            outcomes.append(row)
            latencies.append(row["runtime_seconds"])
            if index % 25 == 0:
                print(f"Processed {index}/{len(samples)} pilot conversations")

    scored = [row for row in outcomes if "gold" in row]
    def accuracy_by(field: str) -> dict:
        groups: dict[str, list[bool]] = defaultdict(list)
        for row in scored:
            groups[str(row.get(field, "unknown"))].append(bool(row["correct"]))
        return {key: sum(values) / len(values) for key, values in sorted(groups.items())}

    summary = {
        "count": len(samples),
        "scored": len(scored),
        "accuracy": sum(row["correct"] for row in scored) / len(scored) if scored else 0,
        "by_brand": accuracy_by("brand"),
        "by_language": accuracy_by("language"),
        "by_reason": accuracy_by("reason"),
        "errors": [row for row in outcomes if row.get("error") or not row.get("correct", False)],
        "tms_poll": poll_result,
        "tms_write_attempts": write_attempts,
        "tms_write_successes": write_successes,
        "tms_write_success_rate": write_successes / write_attempts if write_attempts else None,
        "estimated_ai_cost_per_rescue_inr": 0,
        "mean_runtime_seconds": statistics.mean(latencies) if latencies else None,
        "note": "Inference cost is zero because this build uses deterministic workflows; hosting cost is excluded.",
    }

    output_dir = Path(args.report_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "evaluation.json").write_text(json.dumps({"summary": summary, "outcomes": outcomes}, ensure_ascii=False, indent=2), encoding="utf-8")
    error_lines = []
    for row in summary["errors"]:
        description = row.get("error") or f"expected {row.get('gold')}, got {row.get('actual')}"
        error_lines.append(f"- {row.get('id')}: {description}")
    report = [
        "# NDR evaluation",
        "",
        f"Scored: {len(scored)}/{len(samples)}; action accuracy: {summary['accuracy']:.1%}.",
        "",
        "## By brand",
        "",
        *[f"- {key}: {value:.1%}" for key, value in summary["by_brand"].items()],
        "",
        "## By language",
        "",
        *[f"- {key}: {value:.1%}" for key, value in summary["by_language"].items()],
        "",
        "## By NDR reason",
        "",
        *[f"- {key}: {value:.1%}" for key, value in summary["by_reason"].items()],
        "",
        "## Errors and mismatches",
        "",
        *error_lines,
    ]
    (output_dir / "evaluation.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", default="data/sample_conversations.jsonl")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--tms-key", default=os.getenv("TMS_API_KEY", ""))
    parser.add_argument("--report-dir", default="reports")
    parser.add_argument("--poll-timeout", type=int, default=600)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
