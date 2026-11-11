import json

from platform_api import AccessPolicy,create_app
from tests.test_platform_api import OWNER,ORIGIN,asgi


def test_new_sync_status_is_owner_only_and_cannot_claim_whole_financial_completion(monkeypatch):
    import broker_sync_status
    calls=[]
    value={'status':'CURRENT','financial_complete':False,'types':[{'kind':'UNKNOWN','mode':'OBSERVATION_ONLY'}]}
    monkeypatch.setattr(broker_sync_status,'load',lambda:calls.append(True) or value)
    app=create_app(AccessPolicy(OWNER,ORIGIN))
    assert asgi(app,'/api/v1/broker-sync-status',headers=[])[0]==401 and not calls
    status,headers,raw=asgi(app,'/api/v1/broker-sync-status')
    assert status==200 and json.loads(raw)==value and headers[b'cache-control']==b'no-store'
