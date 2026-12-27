import asyncio, sys
from pathlib import Path
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.db import Base
from app.main import execute_operation, store_event
from app.models import Conversation, Shipment, TMSOperation
from app.tms import TMSFailure

def make_db(tmp_path):
    engine=create_engine(f"sqlite:///{tmp_path/'test.db'}")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine,expire_on_commit=False)()

def test_duplicate_event_is_ignored(tmp_path):
    db=make_db(tmp_path)
    event={"awb":"A-1","ndr_id":"N-1","reason_code":"CUSTOMER_NOT_REACHABLE","customer":{},"address":{}}
    assert store_event(db,event) is True
    db.commit()
    assert store_event(db,event) is False
    db.close()

def test_duplicate_reschedule_uses_one_write(tmp_path):
    db=make_db(tmp_path)
    shipment=Shipment(awb="A-2",ndr_id="N-2",reason_code="CUSTOMER_NOT_REACHABLE");db.add(shipment);db.flush()
    conversation=Conversation(shipment_id=shipment.id);db.add(conversation);db.commit()
    class Client:
        calls=0
        async def write(self,*args): self.calls+=1; return {"request_id":"r-1"}
    client=Client();payload={"date":"2030-01-02","slot":"morning","note":"customer request"}
    assert asyncio.run(execute_operation(db,conversation,shipment,client,"reattempt",payload))
    assert asyncio.run(execute_operation(db,conversation,shipment,client,"reattempt",payload))
    assert client.calls==1
    assert db.scalar(select(TMSOperation).where(TMSOperation.shipment_id==shipment.id)).status=="succeeded"
    db.close()

def test_lost_success_response_reconciles_without_second_write(tmp_path):
    db=make_db(tmp_path)
    shipment=Shipment(awb="A-3",ndr_id="N-3",reason_code="CUSTOMER_NOT_REACHABLE");db.add(shipment);db.flush()
    conversation=Conversation(shipment_id=shipment.id);db.add(conversation);db.commit()
    class Client:
        writes=0
        async def write(self,*args): self.writes+=1; raise TMSFailure("connection closed after commit")
        async def shipment(self,awb): return {"timeline":[{"date":"2030-01-02","slot":"morning"}]}
    client=Client();payload={"date":"2030-01-02","slot":"morning","note":"customer request"}
    assert asyncio.run(execute_operation(db,conversation,shipment,client,"reattempt",payload))
    assert client.writes==1 and shipment.status=="rescued"
    db.close()
