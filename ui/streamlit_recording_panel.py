"""Local Streamlit adapters for two common commands. No implicit HTTP or writes."""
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
    st.success("원장 저장 완료 · " + ("계산 반영 완료" if result["refresh"].get("status") == "complete" else "계산 반영 대기"))
    st.caption("요청 번호: " + result["receipt"]["request_id"])
    if result.get("journal_warning"):
        st.warning("원장 저장은 확인했습니다. 이 PC의 복구 기록 마무리가 지연되어 새 저장 전에 같은 요청을 다시 확인해야 합니다.")
    with st.expander("저장 확인서"):
        st.json(result["receipt"])


def render_recording_recovery(st):
    with st.expander("공통 기록 연결 · 미확인 요청 복구"):
        st.caption("매매 정정·배당은 본인 HTTPS 기록 서버를 사용합니다. 응답이 끊기면 새 기록 전에 원래 요청을 확인하세요.")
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
                    st.session_state["recording_recovered"] = result
                    st.session_state["recording_pending"] = None
                except (RecordingError, OSError, ValueError) as exc:
                    _error(st, exc)
            consent = st.checkbox("위 원래 요청을 같은 번호·같은 내용으로 재전송", value=False, key="recording_resend_confirm_" + pending["request_id"])
            if st.button("같은 요청 재전송", key="recording_resend", disabled=not consent):
                try:
                    st.session_state["recording_recovered"] = _client(st).recover(resend=True, expected_request=pending)
                    st.session_state["recording_pending"] = None
                except (RecordingError, OSError, ValueError) as exc:
                    _error(st, exc)
        if st.session_state.get("recording_recovered"):
            _saved(st, st.session_state["recording_recovered"])


def _review_and_save(st, key, command, body, target, *, context=None, invalid=False):
    signature = digest({"command": command, "target": target, "body": body,
                        "target_sha256": None if context is None else context["target_sha256"]})
    review_key = key + "_review"
    current = st.session_state.get(review_key)
    if current and current["signature"] != signature:
        del st.session_state[review_key]
        current = None
    last = st.session_state.get(key + "_saved")
    repeated = bool(last and last["signature"] == signature)
    if st.button("변경 전후 미리보기" if command == "TRADE_GROUP_REVISE" else "배당 입금 미리보기",
                 key=key + "_preview", disabled=invalid or repeated):
        try:
            import uuid
            preview = _client(st).preview(command, body, target, context=context)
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
                st.session_state[key + "_saved"] = {"signature": signature, "result": result}
                st.session_state.pop(review_key, None)
                st.rerun()
            except (RecordingError, OSError, ValueError) as exc:
                # Never allow a stale or uncertain preview to generate another UUID.
                st.session_state.pop(review_key, None)
                _error(st, exc)
    if last:
        _saved(st, last["result"])
        if repeated and command == "DIVIDEND_RECORD":
            st.info("이 입력은 이미 저장했습니다. 별개의 실제 배당만 새로 기록하세요.")
            if st.button("별개의 새 배당 입력 시작", key=key + "_new"):
                st.session_state.pop(key + "_saved", None)
                st.rerun()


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
