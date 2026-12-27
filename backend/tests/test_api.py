import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings

def test_health(monkeypatch):
    monkeypatch.setattr(settings,"enable_eval",False)
    with TestClient(app) as client:
        assert client.get("/health").json()=={"status":"ok"}
        assert client.post("/api/eval/conversations",json={"awb":"x","tms_api_key":"x"}).status_code==404

