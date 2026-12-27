import asyncio, random, time
from collections import defaultdict, deque
from typing import Any
from urllib.parse import quote
import httpx
from .config import settings

class TMSFailure(RuntimeError):
    def __init__(self, message: str, *, ambiguous: bool = True, status_code: int | None = None):
        super().__init__(message)
        self.ambiguous = ambiguous
        self.status_code = status_code

class KeyRateLimiter:
    """A process-local sliding-window limiter, keyed by the secret token (never logged)."""
    def __init__(self, limit: int = 30, window: float = 60):
        self.limit, self.window = limit, window
        self._calls: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()
    async def wait(self, key: str):
        async with self._lock:
            q = self._calls[key]; now = time.monotonic()
            while q and now - q[0] >= self.window: q.popleft()
            delay = max(0, self.window - (now - q[0])) if len(q) >= self.limit else 0
            if delay: await asyncio.sleep(delay)
            now = time.monotonic()
            while q and now - q[0] >= self.window: q.popleft()
            q.append(now)

limiter = KeyRateLimiter()

class TMSClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.api_key = api_key or settings.tms_api_key
        self.base_url = (base_url or settings.tms_base_url).rstrip("/")
        self.timeout = settings.request_timeout
        self.transport = transport
    async def request(self, method: str, path: str, *, params=None, json=None, idempotency_key=None) -> Any:
        if not self.api_key: raise TMSFailure("TMS API key is not configured")
        headers = {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}
        if idempotency_key: headers["Idempotency-Key"] = idempotency_key
        last_error = None
        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
            for attempt in range(6):
                await limiter.wait(self.api_key)
                try:
                    response = await client.request(method, self.base_url + path, headers=headers, params=params, json=json)
                    if response.status_code == 429:
                        retry_after = response.headers.get("Retry-After", "1")
                        try: delay = max(0.2, min(float(retry_after), 60))
                        except ValueError: delay = 1
                        await asyncio.sleep(delay); continue
                    if response.status_code >= 500:
                        last_error = f"TMS server returned {response.status_code}"
                        if attempt < 5:
                            await asyncio.sleep(min(8, .35 * 2**attempt) + random.uniform(0, .25)); continue
                        break
                    if response.status_code >= 400:
                        raise TMSFailure(f"TMS request rejected with status {response.status_code}", ambiguous=False, status_code=response.status_code)
                    if not response.content: return {}
                    try: return response.json()
                    except ValueError as exc: raise TMSFailure("TMS returned malformed JSON") from exc
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    last_error = type(exc).__name__
                    if attempt < 5:
                        await asyncio.sleep(min(8, .35 * 2**attempt) + random.uniform(0, .25)); continue
        raise TMSFailure(last_error or "TMS request failed")
    async def ndr_page(self, page: int = 1, status: str = "open", per_page: int = 50):
        data = await self.request("GET", "/v1/ndr", params={"status": status, "page": page, "per_page": per_page})
        if not isinstance(data, dict): raise TMSFailure("Malformed NDR response")
        # The live sandbox currently wraps page rows in `data`; keep `events` for older fixtures.
        rows = data.get("events", data.get("data"))
        if not isinstance(rows, list): raise TMSFailure("Malformed NDR response")
        return {**data, "events": rows}
    async def all_ndrs(self, status="open"):
        page, out = 1, []
        while page:
            data = await self.ndr_page(page, status)
            out.extend(data["events"])
            page = data.get("next_page")
            if page is not None and not isinstance(page, int): raise TMSFailure("Malformed pagination cursor")
        return out
    async def shipment(self, awb): return await self.request("GET", f"/v1/shipments/{quote(awb,safe='')}")
    async def pincode(self, code): return await self.request("GET", f"/v1/pincodes/{quote(code,safe='')}")
    async def write(self, awb, kind, payload, idempotency_key):
        paths = {"reattempt": "/reattempt", "address_update": "/address", "prepaid": "/payment-mode", "rto": "/rto", "opt_out": "/opt-out"}
        if kind not in paths: raise TMSFailure("Unsupported operation")
        return await self.request("POST", f"/v1/shipments/{quote(awb,safe='')}{paths[kind]}", json=payload, idempotency_key=idempotency_key)
