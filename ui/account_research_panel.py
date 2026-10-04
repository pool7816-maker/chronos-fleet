"""Confirmed offline account/campaign UI. No DB, network or default persistence."""

def render_account_research_panel(st):
    from research_observations import read_json, encode, digest
    from research_account_artifacts import example, build
    import v2_account_replay as account
    import v2_research_campaign as campaign
    with st.expander("기간별 원장 · 동일 자본 비교"):
        st.caption("매도·결제·FIFO·분할·분배금·환전의 연구 계산입니다. 실제 주문이나 계좌 원장에는 적용하지 않습니다.")
        st.download_button("합성 입력 예시 받기",encode(example()),"synthetic_account_research.json",
                           mime="application/json",key="account_research_example")
        uploaded=st.file_uploader("동결 계좌 연구 입력",type=["json"],key="account_research_upload")
        if uploaded is None:
            st.info("합성 예시로 계산 흐름을 확인하거나, 출처와 시각이 포함된 연구 입력을 선택하세요.")
            return
        try:
            spec=read_json(uploaded.getvalue())
        except Exception as exc:
            st.error("입력 자료를 읽지 못했습니다: "+str(exc))
            return
        source_file=st.file_uploader("원천 신호 이력 (선택)",type=["json"],key="account_signal_sources")
        source_spec=None
        if source_file is not None:
            try:source_spec=read_json(source_file.getvalue())
            except Exception as exc:
                st.error("원천 신호 자료를 읽지 못했습니다: "+str(exc))
                return
        import v2_account_sources as source_bridge
        with st.form("account_research_confirm"):
            source_mode=st.radio("원천 계산 기준",list(source_bridge.MODES),format_func=source_bridge.MODES.get) if source_spec is not None else "METHODOLOGY_PERSISTENCE"
            mode=st.radio("계산 범위",list(campaign.UI_MODES),format_func=campaign.UI_MODES.get)
            use_oos=st.checkbox("별도 검증 기간을 나눕니다",value=False)
            oos=st.date_input("별도 검증 시작일",value=None)
            confirmed=st.checkbox("자료·비용·결제 가정이 연구용임을 확인했습니다",value=False)
            submitted=st.form_submit_button("연구 계산")
        selection=digest([spec,source_spec,source_mode,mode,use_oos,oos.isoformat() if oos else None])
        if submitted:
            if not confirmed or use_oos and oos is None:
                st.warning("연구 가정과 검증 시작일을 확인해 주세요.")
            else:
                try:
                    source_result=source_bridge.replay(source_spec,spec,source_mode) if source_spec is not None else None
                    calculation_spec=source_result["payload"]["derived_account_spec"] if source_result else spec
                    if mode=="ACCOUNT_PATH":
                        result=source_result["payload"]["account_result"] if source_result else account.replay(spec)
                        portable=build(calculation_spec,result,source_input=source_spec,source_result=source_result)
                    else:
                        result=campaign.run(calculation_spec,oos_start=oos.isoformat() if use_oos else None)
                        portable=None
                    st.session_state["account_research_output"]={"selection":selection,"result":result,"zip":portable,"source_result":source_result}
                except Exception as exc:
                    st.error("연구 계산을 완료하지 못했습니다: "+str(exc))
        saved=st.session_state.get("account_research_output")
        if not saved or saved["selection"]!=selection:return
        result=saved["result"];body=result["payload"]
        st.caption("제공한 입력의 연구 결과입니다. 실제 원천 진위·전체 전술 원천 재현·실제 세금·생산 승격을 인증하지 않습니다.")
        if mode=="COMMON_COMPARISON":
            st.dataframe([{"비교 대상":k,"비용 후 TWR (%)":v["metrics"]["twr_pct"],
                           "관측된 MDD (%)":v["metrics"]["mdd_pct"],
                           "총 비용 (USD)":v["metrics"]["cost_usd"],
                           "미회복":v["metrics"]["unrecovered_at_end"]}
                           for k,v in body["results"].items()],hide_index=True)
            st.caption("동일 자본·적립·가격·수수료·결제 조건. 검증 기준은 미정이며 소급 입력은 사전등록으로 인정하지 않습니다.")
        else:
            last=body["rows"][-1]["payload"]
            st.write(f"최종 평가액 USD {last['nav_usd']:,.2f} · 사용 가능 현금 USD {last['cash_usd']:,.2f}")
            st.caption("미결제 대금과 미체결 주문은 상세 결과에 별도로 남습니다.")
        st.download_button("연구 결과 JSON 받기",encode(result),"account_research_"+result["sha256"][:12]+".json",
                           mime="application/json",key="account_research_json")
        if saved["zip"]:
            st.download_button("입력·재생 검증 ZIP 받기",saved["zip"],"account_research_"+result["sha256"][:12]+".zip",
                               mime="application/zip",key="account_research_zip")
            st.caption("상담에 쓰려면 위의 '상담용 연구 ZIP 보관'에서 이 ZIP을 명시적으로 보관하세요.")
        if saved.get("source_result"):
            st.caption("원천에서 지속·해제와 핵심 6개 feature를 다시 계산했습니다. 경제 국면과 별도 전술 통제는 제공 입력입니다.")
            st.download_button("원천 연결 검사 결과 받기",encode(saved["source_result"]),"source_account_bridge.json",
                               mime="application/json",key="account_source_result_json")
        with st.expander("가정·시점·원장 상세"):
            st.json(result)
