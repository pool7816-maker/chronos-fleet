from datetime import date
from pathlib import Path
import json
import sqlite3
import pytest
import database
import platform_api_core as core
import platform_ui_data as ui
from platform_api import create_app, AccessPolicy
from tests.test_platform_api import asgi, OWNER, ORIGIN


def test_same_snapshot_reference_ranges_zero_account_certification_and_no_network(temp_db,monkeypatch):
    monkeypatch.setattr(database,'kst_today',lambda:date(2027,3,1))
    with database.db_session(write=True) as con:
        for day,price,ret in [('2026-06-01',100,1),('2026-06-02',102,2),('2026-06-03',101,-1)]:
            con.execute('INSERT INTO portfolio_daily_state(date,ticker,weight_pct,daily_ret_pct) VALUES(?,?,?,?)',(day,'QQQM',100,ret))
            con.execute('INSERT INTO portfolio_etf(date,ticker,price) VALUES(?,?,?)',(day,'QQQ',price))
    before=Path(temp_db.path).read_bytes()
    result=ui.read_performance({})
    assert result['requested_start']=='2026-03-01' and result['requested_end']=='2027-03-01'
    assert result['account_comparison_state']=='UNVERIFIED' and result['observation_count']==2
    assert result['observed_start']=='2026-06-02' and result['years']==[2027,2026]
    custom=ui.read_performance({'period':'CUSTOM','start':'2026-06-03','end':'2026-06-03'})
    assert custom['observation_count']==1 and all(p['date']=='2026-06-03' for p in custom['points'])
    assert ui.read_performance({'period':'YEAR','year':'2027'})['reference_state']=='EMPTY'
    assert Path(temp_db.path).read_bytes()==before
    for query in ({'period':'YEAR','year':'2028'},{'period':'CUSTOM','start':'2026-06-03','end':'2026-06-02'},
                  {'period':'CUSTOM','start':'2026-06-03','end':'2028-01-01'},{'sql':'delete'}, {'period':'guess'}):
        with pytest.raises(core.APIError):ui.read_performance(query)


def test_empty_and_missing_qqq_do_not_certify_or_drop_missing_comparator(temp_db):
    result=ui.read_performance({})
    assert result['reference_state']=='EMPTY' and result['reference_return_pct'] is None
    with database.db_session(write=True) as con:
        con.execute('INSERT INTO portfolio_daily_state(date,ticker,weight_pct,daily_ret_pct) VALUES(?,?,?,?)',
                    (database.kst_today().isoformat(),'QQQM',100,1))
    result=ui.read_performance({})
    assert not result['points'] and result['qqq_reference_return_pct'] is None


def test_performance_coverage_parity_with_advisor_and_owned_benchmark_connection(temp_db):
    from analyzers.account_performance_coverage import capture
    from analyzers.performance import load_benchmark_returns
    from chronos_mcp.records import _performance_record
    with database.db_session(write=True) as con:
        con.execute("INSERT INTO trades(date,ticker,action,quantity,price,leg_type) VALUES(?,?,?,?,?,?)",
                    ('2026-10-01','CASH','BUY',100,1,'EXTERNAL_CASH'))
    result=ui.read_performance({'period':'CUSTOM','start':'2026-10-01','end':'2026-10-02'})
    with sqlite3.connect(temp_db.path) as con:
        con.execute('PRAGMA query_only=ON')
        con.execute('BEGIN')
        expected=capture(con,'2026-10-01','2026-10-02')
        records,_,body=_performance_record(con,{'date_from':'2026-10-01','date_to':'2026-10-02'})
        assert json.loads(body)['account_coverage']==result['account_coverage']==expected
        load_benchmark_returns('QQQ',con=con)
        assert con.execute('SELECT 1').fetchone()[0]==1
        assert records[0].metadata['authority']=='INTERNAL_SNAPSHOT_PERFORMANCE_NOT_ACCOUNT_RETURN_OR_ORDER_AUTHORITY'
    assert result['account_comparison_state']=='UNVERIFIED'


def test_ui_projection_uses_current_engine_and_hides_dirty_evidence(temp_db,monkeypatch):
    import analyzers.portfolio_policy_view as policy
    monkeypatch.setattr(policy,'build_portfolio_policy_evidence',lambda *a,**k:{'status':'OK','total_value_usd':100,
        'total_pnl_usd':5,'holdings':[{'ticker':'QQQM','current_pct':100,'is_satellite':False,'target_pct':None}]})
    snapshot={'record_state':{'trade_revision':1},'portfolio':{'found':True,'dirty':False,'integrity_ok':True,'source_revision':1,
        'daily_rows':[{'ticker':'QQQM','shares':1,'pnl_usd':5,'pnl_pct':5,'daily_ret_pct':0}]},'policy':{},
        'packet':{'portfolio':{'holdings':[{'ticker':'QQQM','shares':1,'price_asof':'2026-10-01','market_value_usd':100}]}}}
    view=ui.briefing_view(snapshot)
    assert view['state']=='AVAILABLE' and view['pnl_usd']==5 and view['daily_counts']['flat']==1
    assert view['holdings'][0]['target_pct'] is None
    snapshot['portfolio']['dirty']=True
    view=ui.briefing_view(snapshot)
    assert view['state']=='PENDING' and view['total_usd'] is view['pnl_usd'] is None
    assert view['holdings'][0]['target_pct'] is None and view['daily_counts']['unknown']==1


def test_canonical_options_never_default_financial_classification():
    from record_taxonomy import TRADE_TYPES,CASH_ADJUSTMENTS,COMMAND_TYPES,EXTERNAL_CASH_DIRECTIONS
    from decision_journal import INTENTIONS,TIMINGS
    from research_topics import topic_options
    opts=ui.form_options()
    assert {r['code']:r['label'] for r in opts['trade_types']}==TRADE_TYPES
    assert {r['code']:r['label'] for r in opts['cash_adjustments']}==CASH_ADJUSTMENTS
    assert {r['code']:r['label'] for r in opts['command_types']}==COMMAND_TYPES
    assert {r['code']:r['label'] for r in opts['cash_directions']}==EXTERNAL_CASH_DIRECTIONS
    assert {r['code']:r['label'] for r in opts['intentions']}==INTENTIONS
    assert {r['code']:r['label'] for r in opts['timings']}==TIMINGS
    assert opts['topics']==topic_options()


def test_read_only_host_disables_form_without_trial_write(temp_db,monkeypatch):
    assert ui.record_writer_available()
    monkeypatch.setenv('CHRONOS_FORCE_READ_ONLY','1')
    assert not ui.record_writer_available()


def test_authenticated_static_files_csp_manifest_and_path_guard(tmp_path):
    from starlette.testclient import TestClient

    (tmp_path/'index.html').write_text('app',encoding='utf-8')
    (tmp_path/'manifest.webmanifest').write_text('{}',encoding='utf-8')
    (tmp_path/'secret.json').write_text('{"secret":true}',encoding='utf-8')
    app=create_app(AccessPolicy(OWNER,ORIGIN),web_directory=tmp_path)
    assert asgi(app,'/app/',headers=[])[0]==401
    status,headers,body=asgi(app,'/app/')
    assert status==200 and body==b'app' and b"script-src 'self'" in headers[b'content-security-policy']
    assert headers[b'cache-control']==b'no-store'
    m_status,m_headers,m_body=asgi(app,'/app/manifest.webmanifest')
    assert m_status==200 and m_body==b'{}' and m_headers[b'content-type'].startswith(b'application/manifest+json')
    t_status,_,t_body=asgi(app,'/app/../secret.json')
    s_status,_,s_body=asgi(app,'/app/secret.json')
    assert t_status==404 and json.loads(t_body)['code']=='WEB_NOT_FOUND'
    assert s_status==404 and json.loads(s_body)['code']=='WEB_NOT_FOUND'
    with TestClient(app,base_url='http://chronos.example.ts.net',client=('127.0.0.1',1234)) as client:
        assert client.get('/app/').status_code==401
        auth={'tailscale-user-login':OWNER}
        index=client.get('/app/',headers=auth)
        assert index.status_code==200 and index.content==b'app'
        assert "script-src 'self'" in index.headers['content-security-policy']
        assert index.headers['cache-control']=='no-store'
        manifest=client.get('/app/manifest.webmanifest',headers=auth)
        assert manifest.status_code==200 and manifest.content==b'{}'
        assert manifest.headers['content-type'].startswith('application/manifest+json')
        escaped=client.get('/app/%2e%2e/secret.json',headers=auth)
        secret=client.get('/app/secret.json',headers=auth)
        assert escaped.status_code==404 and escaped.json()['code']=='WEB_NOT_FOUND'
        assert secret.status_code==404 and secret.json()['code']=='WEB_NOT_FOUND'


def test_manifest_icons_and_no_private_browser_cache():
    root=Path(__file__).resolve().parents[1]/'web'
    manifest=json.loads((root/'public/manifest.webmanifest').read_text(encoding='utf-8'))
    assert manifest['scope']==manifest['start_url']=='/app/'
    assert {i['sizes'] for i in manifest['icons']}=={'192x192','512x512'}
    worker=(root/'public/sw.js').read_text(encoding='utf-8')
    assert 'caches.open' not in worker and 'no-store' in worker
    for file in (root/'src').glob('*'):
        if file.suffix in ('.tsx','.mjs'):assert 'localStorage' not in file.read_text(encoding='utf-8')
