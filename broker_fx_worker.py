"""Designated post-collection FX admission; revisions always require review."""
import time
import uuid


def post_verified_initials():
    import platform_broker_fx as broker
    if not broker.CONFIG.is_file():return None
    try:
        config=broker.read_enrollment()
        if not config['automatic_initial_records']:return None
        import platform_api_core as core
        import platform_commands as commands
        import server_runtime
        from broker_fx_read import head
        reviews,held,already=broker.load_reviews(config)
        server=server_runtime.load()
        if server['writes_enabled'] is not True:raise ValueError('FX_WRITER_REQUIRED')
        gate=server_runtime.writer_gate(server)
        result={'status':'COMPLETE','verified':len(reviews),'stored':0,'already_recorded':already,'needs_review':held}
        deadline=time.monotonic()+45
        for code,(source,_,_) in reviews.items():
            if result['stored']>=8 or time.monotonic()>deadline:
                result['status']='ADMISSION_PENDING';break
            with core.readonly_snapshot() as snapshot:
                con=snapshot.connection
                previous=head(con,source['provider'],source['account_uuid'],source['cash_day'])
                if previous is not None:
                    if previous['content_sha256']==core.digest(source):result['already_recorded']+=1
                    else:result['needs_review']+=1
                    continue
                prepared=broker.prepare(con,'BROKER_FX_DAY_IMPORT',{'review_id':code,
                    'reason':'증권사 종료일 환전 정산·통화별 이동 대조'},preview_only=True)
                token=core.record_state(con)['state_token']
            request_id=str(uuid.uuid5(uuid.UUID(source['account_uuid']),'FX_INITIAL:'+source['provider']+':'+source['cash_day']))
            request={'contract_version':1,'command':'BROKER_FX_DAY_IMPORT','request_id':request_id,
                'target':{'kind':'NEW'},'expected_state_token':token,'expected_target_sha256':None,'confirmed':True,
                'body':{'review_id':code,'reason':'증권사 종료일 환전 정산·통화별 이동 대조',
                        'expected_review_sha256':prepared['review_sha256']}}
            commands.execute(server['owner_login'],request,writes_enabled=True,new_record_guard=gate.require_ready)
            result['stored']+=1
        if result['needs_review'] and result['status']=='COMPLETE':result['status']='REVIEW_REQUIRED'
        return result
    except Exception:
        return {'status':'ADMISSION_PENDING','reason_code':'BROKER_FX_ADMISSION_REQUIRED'}
