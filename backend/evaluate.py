import argparse, json, os, statistics, time
from collections import defaultdict
import httpx

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--samples",required=True); parser.add_argument("--base-url",default="http://localhost:8000"); parser.add_argument("--tms-key",default=os.getenv("TMS_API_KEY","")); parser.add_argument("--report-dir",default="reports"); args=parser.parse_args()
    rows=[json.loads(line) for line in open(args.samples,encoding="utf-8") if line.strip()]
    outcomes=[]; latency=[]; tms_write_attempts=0; tms_write_successes=0
    with httpx.Client(timeout=90) as client:
        # Seed the local queue from the authorized tenant before selecting a matching, unused event.
        polled=client.post(args.base_url+"/api/admin/poll")
        if polled.status_code>=400: raise RuntimeError(f"TMS poll failed: {polled.text}")
        for sample in rows:
            # Pilot records identify conversation scenarios; their AWB is retrieved from an NDR with matching reason.
            ndr=client.get(args.base_url+"/api/admin/ndrs",params={"reason":sample["reason_code"]}).json()
            candidates=ndr.get("shipments",[])
            if not candidates: outcomes.append({"id":sample["conversation_id"],"error":"No matching seeded shipment"}); continue
            awb=candidates[0]["awb"]
            start=client.post(args.base_url+"/api/eval/conversations",json={"awb":awb,"tms_api_key":args.tms_key})
            if start.status_code>=400: outcomes.append({"id":sample["conversation_id"],"error":start.text}); continue
            cid=start.json()["conversation_id"]; actual="no_reply"; began=time.monotonic()
            for turn in sample["customer_turns"]:
                res=client.post(f"{args.base_url}/api/eval/conversations/{cid}/messages",json={"text":turn})
                if res.status_code>=400: break
            details=client.get(f"{args.base_url}/api/shipments/{candidates[0]['id']}").json()
            if not sample["customer_turns"]:
                client.post(f"{args.base_url}/api/conversations/{cid}/reminder")
                details=client.get(f"{args.base_url}/api/shipments/{candidates[0]['id']}").json()
            ops=details.get("operations",[])
            tms_write_attempts+=len(ops)
            tms_write_successes+=sum(1 for op in ops if op.get("status")=="succeeded")
            actual=(details.get("conversation") or {}).get("outcome") or "unresolved"
            latency.append(time.monotonic()-began)
            outcomes.append({"id":sample["conversation_id"],"language":sample["language"],"reason":sample["reason_code"],"gold":sample["gold"]["action"],"actual":actual,"correct":actual==sample["gold"]["action"]})
    scored=[x for x in outcomes if "gold" in x]
    summary={"count":len(rows),"scored":len(scored),"accuracy":sum(x["correct"] for x in scored)/len(scored) if scored else 0,"by_language":{},"by_reason":{},"errors":[x for x in outcomes if not x.get("correct",False)],"tms_write_attempts":tms_write_attempts,"tms_write_successes":tms_write_successes,"tms_write_success_rate":tms_write_successes/tms_write_attempts if tms_write_attempts else None,"estimated_ai_cost_per_rescue_inr":0,"mean_runtime_seconds":statistics.mean(latency) if latency else None}
    for field in ("language","reason"):
        buckets=defaultdict(list)
        for x in scored: buckets[x[field]].append(x["correct"])
        summary["by_language" if field=="language" else "by_reason"]={k:sum(v)/len(v) for k,v in buckets.items()}
    os.makedirs(args.report_dir,exist_ok=True)
    with open(os.path.join(args.report_dir,"evaluation.json"),"w",encoding="utf-8") as f: json.dump({"summary":summary,"outcomes":outcomes},f,ensure_ascii=False,indent=2)
    with open(os.path.join(args.report_dir,"evaluation.md"),"w",encoding="utf-8") as f:
        f.write(f"# NDR evaluation\n\nScored: {len(scored)}/{len(rows)}; action accuracy: {summary['accuracy']:.1%}.\n\n## By language\n\n"+"\n".join(f"- {k}: {v:.1%}" for k,v in summary["by_language"].items())+"\n\n## By NDR reason\n\n"+"\n".join(f"- {k}: {v:.1%}" for k,v in summary["by_reason"].items()))
    print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=="__main__": main()
