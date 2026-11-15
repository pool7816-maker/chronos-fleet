"""Explicit designated-writer admission of prospective, fully matched Toss trades."""
import time
import uuid


def post_verified_initials():
    import platform_broker_toss_trades as broker
    try:
        if not broker.CONFIG.is_file():return None
        config=broker.read_enrollment()
        if not config['automatic_initial_records']:return None
        import broker_trade_import as importer
        import platform_api_core as core
        import platform_commands as commands
        import server_runtime
        reviews,held=broker.load_reviews(config)
        server=server_runtime.load()
        if server['writes_enabled'] is not True:raise ValueError('WRITER_REQUIRED')
        gate=server_runtime.writer_gate(server)
        result={'status':'COMPLETE','verified':len(reviews),'stored':0,'already_recorded':0,'needs_review':held}
        deadline=time.monotonic()+45
        for review_id,(source,_) in reviews.items():
            if result['stored']>=8 or time.monotonic()>=deadline:
                result['status']='ADMISSION_PENDING';break
            if source['operation']!='BROKER_TOSS_TRADE_IMPORT':
                result['needs_review']+=1;continue
            with core.readonly_snapshot() as snapshot:
                con=snapshot.connection
                previous=importer.head(con,source['account_uuid'],source['event_key'],provider='toss')
                if previous:
                    if previous['content_sha256']!=importer.economic(source,'toss') or previous['source']['operation']=='BROKER_TOSS_TRADE_VOID':
                        result['needs_review']+=1
                    else:result['already_recorded']+=1
                    continue
                prepared=broker.prepare(con,source['operation'],{'review_id':review_id,
                    'reason':'API 실제 결제·고유 주문번호·수수료 대조'},preview_only=True)
                token=core.record_state(con)['state_token']
            request={'contract_version':1,'command':source['operation'],
                'request_id':str(uuid.uuid5(uuid.UUID(config['account_uuid']),'TOSS_INITIAL:'+source['event_key'])),
                'target':{'kind':'NEW'},'expected_state_token':token,'expected_target_sha256':None,'confirmed':True,
                'body':{'review_id':review_id,'reason':'API 실제 결제·고유 주문번호·수수료 대조',
                    'expected_review_sha256':prepared['review_sha256']}}
            commands.execute(server['owner_login'],request,writes_enabled=True,new_record_guard=gate.require_ready)
            result['stored']+=1
        if result['needs_review'] and result['status']=='COMPLETE':result['status']='REVIEW_REQUIRED'
        return result
    except Exception:
        return {'status':'ADMISSION_PENDING','reason_code':'BROKER_TOSS_TRADE_ADMISSION_REQUIRED'}
