"""Explicit-click local adapters. Loading widgets never sends requests or writes."""
from streamlit_recording import RecordingClient, RecordingError, digest, require_local_ui


def _client(st):
    require_local_ui(st.get_option("server.address"), st.context.headers,
                     cors=st.get_option("server.enableCORS"), xsrf=st.get_option("server.enableXsrfProtection"))
    return RecordingClient.installed()


def _error(st, exc):
    if isinstance(exc, RecordingError):
        st.error(f"{exc} ({exc.code})")
    else:
        st.error("기록 결과를 확정할 수 없습니다. 미확인 요청을 먼저 조회하세요.")


def _saved(st, result):
    status = ("별도 계산 없음" if result["receipt"].get("derived_state_at_commit") == "NOT_REQUIRED" else
              "계산 반영 완료" if result["refresh"].get("status") == "complete" else "계산 반영 대기")
    st.success("기록 저장 완료 · " + status)
    st.caption("요청 번호: " + result["receipt"]["request_id"])
    if result.get("journal_warning"):
        st.warning("원장 저장은 확인했습니다. 이 PC의 복구 기록 마무리가 지연되어 새 저장 전에 같은 요청을 다시 확인해야 합니다.")
    with st.expander("저장 확인서"):
        st.json(result["receipt"])


def render_recording_recovery(st):
    with st.expander("공통 기록 연결 · 미확인 요청 복구"):
        st.caption("이 PC의 공통 기록 요청을 확인합니다. 응답이 끊기면 새 기록 전에 원래 요청을 확인하세요.")
        if st.button("미확인 요청 조회", key="recording_pending_load"):
            try:
                st.session_state["recording_pending"] = _client(st).journal.pending()
                if st.session_state["recording_pending"] is None:
                    st.info("미확인 요청이 없습니다.")
            except (RecordingError, OSError, ValueError) as exc:
                _error(st, exc)
        pending = st.session_state.get("recording_pending")
        if pending:
            st.warning("이 요청의 저장 여부를 먼저 확인하세요. 입력 내용과 요청 번호를 유지합니다.")
            st.json(pending)
            if st.button("원래 요청의 저장 확인서 조회", key="recording_receipt_check"):
                try:
                    result = _client(st).recover(expected_request=pending)
                    st.cache_data.clear()
                    st.session_state["recording_recovered"] = result
                    st.session_state["recording_pending"] = None
                except (RecordingError, OSError, ValueError) as exc:
                    _error(st, exc)
            consent = st.checkbox("위 원래 요청을 같은 번호·같은 내용으로 재전송", value=False, key="recording_resend_confirm_" + pending["request_id"])
            if st.button("같은 요청 재전송", key="recording_resend", disabled=not consent):
                try:
                    st.session_state["recording_recovered"] = _client(st).recover(resend=True, expected_request=pending)
                    st.cache_data.clear()
                    st.session_state["recording_pending"] = None
                except (RecordingError, OSError, ValueError) as exc:
                    _error(st, exc)
        if st.session_state.get("recording_recovered"):
            _saved(st, st.session_state["recording_recovered"])


def render_startpoint_history(st):
    if st.button("보관된 시작점 버전 조회", key="api_startpoint_history_load"):
        try:
            st.session_state["api_startpoint_history"] = _client(st).target({"kind":"ACCOUNT_STARTPOINT"})["value"]
        except (RecordingError, OSError, ValueError) as exc:
            _error(st, exc)
    history = st.session_state.get("api_startpoint_history")
    if history is not None:
        versions = {v["request_id"]:v for v in history["recent_versions"]}
        if not versions:
            st.info("보관된 시작점 후보가 없습니다. 미확인 잔고로 시작점을 만들지 않습니다.")
            return
        selected = st.selectbox("보관된 시작점 버전", list(versions), key="api_startpoint_history_id",
                                format_func=lambda k: f"{versions[k]['version']} · {versions[k]['as_of_date']} · {versions[k]['recorded_at']}")
        st.caption("최근 25개 버전입니다. 이전 버전은 원래 요청 번호의 저장 확인서로 보존됩니다." if history["truncated"] else "이전 버전과 근거를 보존합니다. 보관만으로 성과 계산에 적용되지 않습니다.")
        if st.button("선택 버전의 원래 저장 확인서 조회", key="api_startpoint_receipt_load"):
            try:
                receipt = _client(st).transport("/api/v1/receipts/" + selected)
                if receipt.get("request_id") != selected or receipt.get("command") != "ACCOUNT_STARTPOINT_DECLARE":
                    raise RecordingError("RECEIPT_MISMATCH")
                st.json(receipt)
            except (RecordingError, OSError, ValueError) as exc:
                _error(st, exc)


def _review_and_save(st, key, command, body, target, *, context=None, invalid=False, operation=False):
    signature = digest({"command": command, "target": target, "body": body,
                        "target_sha256": None if context is None else context["target_sha256"]})
    review_key = key + "_review"
    current = st.session_state.get(review_key)
    if current and current["signature"] != signature:
        del st.session_state[review_key]
        current = None
    last = st.session_state.get(key + "_saved")
    repeated = bool(last and last["signature"] == signature)
    from record_taxonomy import COMMAND_TYPES
    label = "매매 기록" if operation else COMMAND_TYPES[command]
    preview_label = ("변경 전후 미리보기" if command == "TRADE_GROUP_REVISE" else
                     "배당 입금 미리보기" if command == "DIVIDEND_RECORD" else label + " 미리보기")
    if st.button(preview_label,
                 key=key + "_preview", disabled=invalid or repeated):
        try:
            import uuid
            client = _client(st)
            if operation:
                preview = client.preview_trade(body)
            elif command == "BROKER_TOSS_DIVIDEND_DAY_IMPORT":
                preview = client.preview_broker_dividend_day(body, target, context=context)
            elif command in {"BROKER_MERITZ_TRADE_IMPORT", "BROKER_MERITZ_TRADE_REVISE", "BROKER_MERITZ_TRADE_VOID",
                              "BROKER_TOSS_TRADE_IMPORT", "BROKER_TOSS_TRADE_REVISE", "BROKER_TOSS_TRADE_VOID",
                              'BROKER_FX_DAY_IMPORT','BROKER_FX_DAY_REVISE'}:
                preview = client.preview_broker_trade(command, body, target, context=context)
            else:
                preview = client.preview(command, body, target, context=context)
            current = {"signature": signature, "preview": preview, "nonce": uuid.uuid4().hex}
            st.session_state[review_key] = current
        except (RecordingError, OSError, ValueError) as exc:
            st.session_state.pop(review_key, None)
            current = None
            _error(st, exc)
    if current:
        preview = current["preview"]
        st.caption(preview["notice"])
        left, right = st.columns(2)
        with left:
            st.write("변경 전")
            st.json(preview["before"])
        with right:
            st.write("변경 후")
            st.json(preview["after"])
        confirmed = st.checkbox("대상과 변경 전후·연결 현금을 확인했습니다", value=False,
                                key=key + "_confirm_" + current["nonce"])
        if st.button("확인한 내용 한 번 저장", key=key + "_save", disabled=not confirmed or invalid):
            try:
                result = _client(st).submit(preview)
                st.cache_data.clear()
                st.session_state[key + "_saved"] = {"signature": signature, "result": result}
                st.session_state.pop(review_key, None)
                st.rerun()
            except (RecordingError, OSError, ValueError) as exc:
                # Never allow a stale or uncertain preview to generate another UUID.
                st.session_state.pop(review_key, None)
                _error(st, exc)
    if last:
        _saved(st, last["result"])
        if repeated and command != "TRADE_GROUP_REVISE":
            st.info("이 입력은 이미 저장했습니다. 별개의 실제 사실만 새로 기록하세요.")
            if st.button("별개의 새 배당 입력 시작" if command == "DIVIDEND_RECORD" else "별개의 새 기록 시작", key=key + "_new"):
                st.session_state.pop(key + "_saved", None)
                st.rerun()


def render_api_trade_panel(st):
    from database import kst_today
    from record_taxonomy import TRADE_ACTIONS, TRADE_TYPES
    st.caption("실제 체결만 기록합니다. 수수료·환율은 직접 확인한 값을 입력하고, 수수료가 없으면 0을 입력하세요.")
    cols = st.columns(3)
    day = cols[0].date_input("매매일", value=kst_today(), max_value=kst_today(), key="api_new_trade_date")
    ticker = cols[1].text_input("체결 티커", key="api_new_trade_ticker").strip().upper()
    action = cols[2].selectbox("매수/매도", list(TRADE_ACTIONS), index=None, format_func=TRADE_ACTIONS.get, key="api_new_trade_action")
    trade_type = st.selectbox("매매 유형", list(TRADE_TYPES), index=None, format_func=TRADE_TYPES.get, key="api_new_trade_type")
    cols = st.columns(4)
    quantity = cols[0].number_input("체결 수량 (주)", min_value=0., value=None, step=.01, format="%.8f", key="api_new_trade_quantity")
    price = cols[1].number_input("실제 체결가 (USD)", min_value=0., value=None, step=.01, format="%.8f", key="api_new_trade_price")
    fee = cols[2].number_input("실제 수수료 (USD)", min_value=0., value=None, step=.01, format="%.8f", key="api_new_trade_fee")
    fx = cols[3].number_input("실제 적용 환율", min_value=0., value=None, step=1., key="api_new_trade_fx")
    deposit = False
    if trade_type == "INVEST" and action == "BUY":
        deposit = st.checkbox("이 매수 대금 전부가 새 외부 입금이며 별도로 입금 기록하지 않았습니다", value=False, key="api_new_trade_deposit")
    memo = st.text_input("체결 메모 (선택)", key="api_new_trade_memo")
    body = dict(date=day.isoformat(), ticker=ticker, action=action, trade_type=trade_type,
                quantity=quantity, price_usd=price, fee_usd=fee, fx_rate=fx, new_deposit=deposit, memo=memo)
    invalid = (not ticker or action is None or trade_type is None or fee is None
               or any(value is None or value <= 0 for value in (quantity, price, fx)))
    _review_and_save(st, "api_new_trade", "TRADE", body, {"kind": "NEW"}, invalid=invalid, operation=True)


def render_api_external_cash_panel(st):
    from database import kst_today
    from record_taxonomy import EXTERNAL_CASH_DIRECTIONS
    st.caption("계좌 밖 입출금을 기록합니다. 매매 대금·배당·이미 자동 생성된 신규 입금은 중복 입력하지 마세요.")
    day = st.date_input("입출금일", value=kst_today(), max_value=kst_today(), key="api_external_cash_date")
    direction = st.selectbox("입출금 유형", list(EXTERNAL_CASH_DIRECTIONS), index=None,
                             format_func=EXTERNAL_CASH_DIRECTIONS.get, key="api_external_cash_direction")
    cols = st.columns(2)
    usd = cols[0].number_input("실제 입출금 (USD)", min_value=0., value=None, step=.01, key="api_external_cash_usd")
    fx = cols[1].number_input("입출금 적용 환율", min_value=0., value=None, step=1., key="api_external_cash_fx")
    body = {"date":day.isoformat(), "direction":direction, "amount_usd":usd, "fx_rate":fx}
    if st.checkbox("실제 원화 금액도 별도 확인했습니다", value=False, key="api_external_cash_krw_known"):
        body["amount_krw"] = st.number_input("실제 입출금 원화 금액", min_value=0., value=None, step=1., key="api_external_cash_krw")
    body["memo"] = st.text_input("입출금 메모 (선택)", key="api_external_cash_memo")
    invalid = direction is None or any(v is None or v <= 0 for v in (usd, fx, body.get("amount_krw", 1)))
    _review_and_save(st, "api_external_cash", "EXTERNAL_CASH_RECORD", body, {"kind":"NEW"}, invalid=invalid)


def render_api_available_cash_panel(st, key_prefix):
    from database import kst_today
    from record_taxonomy import CASH_ADJUSTMENTS
    prefix = key_prefix + "_api_cash"
    st.caption("한국시간 오늘의 실제 사용 가능 USD를 확인합니다. 원장과의 차이와 대사 유형은 저장 전에 확인하세요.")
    cash = st.number_input("실제 사용 가능 USD", min_value=0., value=None, step=.01, format="%.8f", key=prefix + "_value")
    adjustment = st.selectbox("현금 대사 유형", list(CASH_ADJUSTMENTS), index=None, format_func=CASH_ADJUSTMENTS.get, key=prefix + "_type")
    memo = st.text_input("현금 대사 메모 (선택)", key=prefix + "_memo")
    body = {"as_of_date":kst_today().isoformat(), "available_cash_usd":cash, "adjustment_type":adjustment, "memo":memo}
    _review_and_save(st, prefix, "AVAILABLE_CASH_CONFIRM", body, {"kind":"NEW"}, invalid=cash is None or adjustment is None)


def render_api_manual_panel(st, keyword):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from database import kst_today
    from manual_observations import INDICATORS
    spec = INDICATORS[keyword]
    prefix = "api_manual_" + digest(keyword)[:12]
    cols = st.columns(2)
    day = cols[0].date_input("기록 기준일", value=kst_today(), max_value=kst_today(), key=prefix + "_date")
    value = cols[1].number_input(spec["label"] + " (" + spec["unit"] + ")", min_value=float(spec["minimum"]),
                                max_value=float(spec["maximum"]), value=None, step=.1, key=prefix + "_value")
    st.caption("수치의 조사·관측일과 발표·확보 시각을 구분합니다. 모르는 근거는 비워 두고 이유를 남기세요.")
    observation = st.date_input("조사·관측일 (미확인 시 비움)", value=None, max_value=day, key=prefix + "_observation")
    evidence = {"observation_date":observation.isoformat() if observation else None}
    partial_time = False
    for field, label in (("publication_at", "발표"), ("retrieved_at", "자료 확보")):
        cols = st.columns(2)
        d = cols[0].date_input(label + "일 (한국시간, 미확인 시 비움)", value=None, max_value=kst_today(), key=prefix + "_" + field + "_date")
        t = cols[1].time_input(label + " 시각 (한국시간, 미확인 시 비움)", value=None, key=prefix + "_" + field + "_time")
        partial_time = partial_time or bool(d) != bool(t)
        evidence[field] = datetime.combine(d, t, tzinfo=ZoneInfo("Asia/Seoul")).isoformat() if d and t else None
    if partial_time:
        st.warning("발표·확보 시각은 날짜와 시간을 함께 입력하거나 함께 비워 두세요.")
    evidence["source_ref"] = st.text_input("출처 URL·외부 문서 ID (선택)", key=prefix + "_source") or None
    evidence["unknown_reason"] = st.text_input("미확인 근거 사유 메모 (해당 시 필수)", key=prefix + "_unknown") or None
    memo = st.text_input("관측 메모 (선택)", key=prefix + "_memo")
    body = {"date":day.isoformat(), "keyword":keyword, "value":value, "provenance":evidence, "memo":memo}
    incomplete = any(evidence[field] is None for field in ("observation_date", "publication_at", "retrieved_at", "source_ref"))
    target = {"kind":"INDICATOR_DATE", "keyword":keyword, "date":day.isoformat()}
    _review_and_save(st, prefix, "MANUAL_OBSERVATION_SET", body, target,
                     invalid=value is None or partial_time or (incomplete and not evidence["unknown_reason"]))


def render_api_dividend_panel(st):
    from database import kst_today
    st.caption("실제 받은 순입금과 적용 환율을 입력하세요. 저장 확인과 계산 반영 상태를 따로 표시합니다.")
    columns = st.columns(3)
    day = columns[0].date_input("입금일", value=kst_today(), max_value=kst_today(), key="api_dividend_date")
    ticker = columns[1].text_input("배당 원천 티커", key="api_dividend_ticker").strip().upper()
    net = columns[2].number_input("실수령 금액 (USD)", min_value=0., value=None, step=.01, format="%.4f", key="api_dividend_net")
    fx = st.number_input("입금일 적용 환율", min_value=.01, value=None, step=1., key="api_dividend_fx")
    known = st.checkbox("세전 배당과 원천세를 함께 확인했습니다", value=False, key="api_dividend_tax_known")
    body = {"date": day.isoformat(), "source_ticker": ticker, "net_cash_usd": net, "fx_rate": fx}
    if known:
        gross = st.number_input("세전 배당 (USD)", min_value=0., value=None, step=.01, key="api_dividend_gross")
        tax = st.number_input("원천세 (USD)", min_value=0., value=None, step=.01, key="api_dividend_tax")
        body.update(gross_usd=gross, withholding_usd=tax)
    else:
        st.caption("세전 배당·원천세는 미확인으로 남깁니다.")
    body["source_ref"] = st.text_input("외부 문서 ID·근거 (선택)", key="api_dividend_source")
    body["memo"] = st.text_input("메모 (선택)", key="api_dividend_memo")
    invalid = not ticker or net is None or net <= 0 or fx is None or (known and (gross is None or tax is None))
    _review_and_save(st, "api_dividend", "DIVIDEND_RECORD", body, {"kind": "NEW"}, invalid=invalid)


def render_api_broker_trade_panel(st):
    from broker_meritz_settlement import COMMANDS
    from broker_toss_settlement import COMMANDS as TOSS_COMMANDS
    from record_taxonomy import COMMAND_TYPES

    with st.expander("증권사 결제 매매 연결"):
        st.caption("메리츠는 실제 USD 예수금 변동·체결·RP를, 토스는 결제 완료 거래와 고유 주문번호·수수료를 대조합니다. 원화 기준 미확인은 보존합니다.")
        command = st.selectbox("증권사·매매 처리 유형", tuple(code for code in COMMAND_TYPES if code in COMMANDS | TOSS_COMMANDS),
                               index=None, format_func=COMMAND_TYPES.__getitem__, key="api_broker_trade_command")
        if command is None:
            st.info("증권사와 처리 유형을 선택하면 API 결제 후보를 조회할 수 있습니다.")
            return
        prefix = "api_toss" if command in TOSS_COMMANDS else "api_meritz"
        route = "/api/v1/broker-toss-trade-reviews" if command in TOSS_COMMANDS else "/api/v1/broker-trade-reviews"
        if st.button("API 결제 후보 조회", key=prefix + "_load"):
            try:
                st.session_state[prefix + "_candidates"] = _client(st).transport(route)
            except (RecordingError, OSError, ValueError) as exc:
                st.session_state.pop(prefix + "_candidates", None)
                _error(st, exc)
        items = {row["code"]: row["label"] for row in st.session_state.get(prefix + "_candidates", {}).get("items", [])}
        catalog = st.session_state.get(prefix + "_candidates", {})
        if "verified" in catalog:
            st.caption(f"최근 API 결제 확인 {catalog['verified']}건 · 총 원장 반영 {catalog['recorded']}건 · 추가 확인 {catalog['rejected']}건")
        elif catalog.get("status"):
            st.warning("API 결제 연결과 원천 근거를 확인하지 못했습니다. 기존 기록은 보존합니다.")
        if not items:
            st.info("조회 후 API 결제·USD 차감이 확인된 후보를 표시합니다.")
        review_id = st.selectbox("API 결제 사건", tuple(items), index=None, format_func=items.__getitem__, key=prefix + "_review_id")
        reason = st.text_area("기장·정정·취소 사유 메모", max_chars=16000, key=prefix + "_reason")
        if command is not None:
            _review_and_save(st, prefix + "_trade", command, {"review_id": review_id, "reason": reason},
                             {"kind": "NEW"}, invalid=review_id is None or not reason.strip())


def render_api_broker_fx_panel(st):
    from record_taxonomy import BROKER_PROVIDERS,COMMAND_TYPES
    from broker_fx_cash import COMMANDS
    with st.expander('환전 통화별 정산 원장'):
        st.caption('원화·달러 정산 이동을 보관합니다. 현재 잔액은 증권사 잔고 화면에서 확인하며 주식 원화 원가 배정은 별도 확인이 필요합니다.')
        if st.button('환전 근거·기록 조회',key='api_fx_load'):
            try:
                st.session_state['api_fx_catalog']=_client(st).transport('/api/v1/broker-fx-reviews')
                st.session_state['api_fx_journal']=_client(st).transport('/api/v1/broker-fx-ledger')
            except (RecordingError,OSError,ValueError) as exc:_error(st,exc)
        catalog=st.session_state.get('api_fx_catalog',{})
        if 'verified' in catalog:
            st.caption(f"기장 후보 {catalog['verified']}일 · 기존 기록 확인 {catalog['recorded']}일 · 추가 확인 {catalog['rejected']}일")
        if catalog.get('status'):st.info('환전 원천 연결과 자동 반영 설정을 확인하세요.')
        journal=st.session_state.get('api_fx_journal',{}).get('items',[])
        if journal:
            st.dataframe([{'증권사':BROKER_PROVIDERS[row['provider']],'보고 일자':row['day'],
                'KRW 순이동':row['totals']['KRW']['net'],'USD 순이동':row['totals']['USD']['net'],
                '연결 근거':row['pairing_label']} for row in journal],hide_index=True)
        provider=st.selectbox('환전 증권사',tuple(BROKER_PROVIDERS),index=None,
            format_func=BROKER_PROVIDERS.__getitem__,key='api_fx_provider')
        command=st.selectbox('환전 기록 유형',tuple(c for c in COMMAND_TYPES if c in COMMANDS),index=None,
            format_func=COMMAND_TYPES.__getitem__,key='api_fx_command')
        if provider is None or command is None:return
        items={row['code']:row['label'] for row in catalog.get('items',[])
            if row['provider']==provider and row['command']==command}
        code=st.selectbox('보고된 환전 일자',tuple(items),index=None,format_func=items.__getitem__,key='api_fx_review_id')
        reason=st.text_area('환전 기장·정정 사유 메모',max_chars=16000,key='api_fx_reason')
        _review_and_save(st,'api_fx',command,{'review_id':code,'reason':reason},{'kind':'NEW'},
            invalid=code is None or not reason.strip())


def render_api_broker_dividend_import_panel(st):
    from datetime import timedelta
    from database import kst_today
    from platform_broker_dividends import COMMAND, CONFIG

    if not CONFIG.is_file():
        return
    st.markdown("**토스에서 받은 배당 묶음**")
    st.caption("결제일을 선택하면 검토 범위의 USD 배당과 증권사 환율을 불러옵니다.")
    day = st.date_input("토스 배당 결제일", value=None, max_value=kst_today() - timedelta(days=1),
                        key="api_broker_dividend_day")
    body = {"day": day.isoformat() if day else None}
    _review_and_save(st, "api_broker_dividend", COMMAND, body, {"kind": "NEW"}, invalid=day is None)


def render_api_trade_editor(st, trade_id, group_id):
    target = {"kind": "TRADE_GROUP", "trade_group_id": group_id} if group_id else {"kind": "LEGACY_TRADE", "trade_id": int(trade_id)}
    prefix = "api_trade_" + digest(target)[:16]
    st.caption("선택한 자산의 수량·단가·원화 금액·메모를 정정합니다. 날짜·종목·매수/매도 구조 변경은 공통 브리핑의 원장 관리에서 확인하세요.")
    if st.button("기록 서버에서 이 거래 확인", key=prefix + "_load"):
        try:
            value = _client(st).target(target)
            st.session_state[prefix + "_target"] = value
            st.session_state.pop(prefix + "_review", None)
        except (RecordingError, OSError, ValueError) as exc:
            _error(st, exc)
    context = st.session_state.get(prefix + "_target")
    if not context:
        return
    rows = context["value"]["rows"]
    asset = next((r for r in rows if r["ticker"] != "CASH" and (not group_id or r["leg_type"] == "ASSET")), None)
    if asset is None or (not group_id and asset["leg_type"] in {"AUTO_CASH", "RECONCILIATION", "RECONCILIATION_EXTERNAL"}):
        st.info("현금·대사 행은 이 자산 정정 화면에서 변경할 수 없습니다.")
        return
    # Bind widget defaults to the exact server snapshot, not just the row ID.
    widget = prefix + "_" + context["target_sha256"][:12]
    st.write(f"ID {asset['id']} · {asset['date']} · {asset['ticker']} · {asset['action']}")
    st.json({"선택 거래와 연결 현금": rows})
    cols = st.columns(3)
    q = cols[0].number_input("수량 (주)", value=float(asset["quantity"]), min_value=0., step=.0001, format="%.4f", key=widget + "_quantity")
    p = cols[1].number_input("체결 단가 (USD)", value=float(asset["price"]), min_value=0., step=.01, format="%.4f", key=widget + "_price")
    amount = cols[2].number_input("투입 원화 금액 (원)", value=None if asset["amount_krw"] is None else float(asset["amount_krw"]),
                                  min_value=0., step=1., key=widget + "_amount")
    # input-governance: allow-free-text — 원래 메모 원문을 보존·정정하며 새 유형을 분류하거나 추론하지 않는다.
    memo = st.text_input("기존 메모 원문", value=asset["memo"] or "", key=widget + "_memo")
    changes = {key: value for key, value in {"quantity": q, "price": p, "amount_krw": amount, "memo": memo}.items()
               if value != (asset[key] or "" if key == "memo" else asset[key])}
    cash_changes = {}
    st.caption("수량만 고치면 기존 원화 금액과 연결 현금을 보존합니다. 실제 현금도 잘못 기록된 경우에만 아래에서 각각 선택하세요.")
    for row in rows:
        kind = row["leg_type"]
        if kind not in {"AUTO_CASH", "EXTERNAL_CASH"}:
            continue
        label = "매매 대금 현금" if kind == "AUTO_CASH" else "외부 입금"
        if st.checkbox(label + "도 실제 확인한 금액으로 정정", value=False, key=widget + "_change_" + kind):
            usd = st.number_input(label + " USD", value=float(row["quantity"]), min_value=0., step=.01, format="%.4f", key=widget + "_usd_" + kind)
            krw = st.number_input(label + " 원화 금액", value=None if row["amount_krw"] is None else float(row["amount_krw"]),
                                  min_value=0., step=1., key=widget + "_krw_" + kind)
            cash_changes[kind] = {"quantity": usd, "amount_krw": krw}
    reason = st.text_input("정정 사유 메모", key=widget + "_reason")
    body = {"changes": changes, "reason": reason}
    if cash_changes:
        body["cash_changes"] = cash_changes
    invalid = not reason.strip() or not (changes or cash_changes) or q <= 0 or p <= 0
    _review_and_save(st, prefix, "TRADE_GROUP_REVISE", body, target, context=context, invalid=invalid)
