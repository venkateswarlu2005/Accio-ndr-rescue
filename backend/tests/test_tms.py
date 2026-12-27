import asyncio, sys, time
from pathlib import Path
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.tms import KeyRateLimiter, TMSClient

def test_pagination_contract():
    calls=[]
    def handler(req):
        page=int(req.url.params["page"]); calls.append(page)
        body={"events":[{"ndr_id":str(page)}],"next_page":page+1 if page<2 else None}
        return httpx.Response(200,json=body)
    async def run(): return await TMSClient("key",transport=httpx.MockTransport(handler)).all_ndrs()
    assert [x["ndr_id"] for x in asyncio.run(run())]==["1","2"]
    assert calls==[1,2]

def test_live_data_envelope_is_normalized():
    def handler(req):
        return httpx.Response(200,json={"data":[{"ndr_id":"N-1"}],"page":1,"per_page":50,"total":2000,"next_page":2})
    async def run(): return await TMSClient("key",transport=httpx.MockTransport(handler)).ndr_page()
    result=asyncio.run(run())
    assert result["events"]==[{"ndr_id":"N-1"}] and result["next_page"]==2

def test_500_retry():
    attempts=[]
    def handler(req):
        attempts.append(1)
        return httpx.Response(500) if len(attempts)==1 else httpx.Response(200,json={"ok":True})
    async def run(): return await TMSClient("key",transport=httpx.MockTransport(handler)).request("GET","/test")
    assert asyncio.run(run())=={"ok":True} and len(attempts)==2

def test_429_retry_after():
    attempts=[]
    def handler(req):
        attempts.append(1)
        if len(attempts)==1: return httpx.Response(429,headers={"Retry-After":"0.2"})
        return httpx.Response(200,json={"ok":True})
    async def run(): return await TMSClient("key",transport=httpx.MockTransport(handler)).request("GET","/test")
    before=time.monotonic(); assert asyncio.run(run())=={"ok":True}
    assert time.monotonic()-before>=0.18 and len(attempts)==2

def test_per_key_limiter():
    limiter=KeyRateLimiter(limit=1,window=.03)
    async def run():
        await limiter.wait("secret"); start=time.monotonic(); await limiter.wait("secret"); return time.monotonic()-start
    assert asyncio.run(run())>=.025
