"""Confirmed offline account/campaign UI. No DB, network or default persistence."""

def render_account_research_panel(st):
    from research_observations import read_json, encode, digest
    from research_account_artifacts import example, build
    import v2_account_replay as account
    import v2_research_campaign as campaign
    import v2_research_robustness as robustness
    render_qqq_retrospective_panel(st)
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
            mode=st.radio("계산 범위",list(robustness.UI_MODES),format_func=robustness.UI_MODES.get)
            ablations=st.multiselect("제외 비교할 연구 통제 묶음",list(robustness.ABLATIONS),format_func=robustness.ABLATIONS.get)
            cost_bps=st.number_input("비교 수수료 (bp)",min_value=0.,max_value=1000.,value=15.,step=1.)
            slippage=st.number_input("비교 불리한 체결가격 (bp)",min_value=0.,max_value=1000.,value=5.,step=1.)
            delay=st.number_input("추가 체결 지연 (거래일)",min_value=0,max_value=10,value=1,step=1)
            use_oos=st.checkbox("별도 검증 기간을 나눕니다",value=False)
            oos=st.date_input("별도 검증 시작일",value=None)
            confirmed=st.checkbox("자료·비용·결제 가정이 연구용임을 확인했습니다",value=False)
            submitted=st.form_submit_button("연구 계산")
        selection=digest([spec,source_spec,source_mode,mode,use_oos,oos.isoformat() if oos else None,ablations,cost_bps,delay,slippage])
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
                    elif mode=="ROBUSTNESS":
                        options={"ablations":ablations,"cost_bps":[cost_bps],"delay_sessions":[0,delay] if delay else [0],"slippage_bps":[slippage],"oos_start":oos.isoformat() if use_oos else None}
                        result=robustness.run(calculation_spec,**options)
                        from research_bundle_artifacts import build as build_bundle
                        portable=build_bundle("ROBUSTNESS",calculation_spec,result,options)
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
        elif mode=="ROBUSTNESS":
            st.dataframe([{"비교":k,"비용 후 TWR (%)":v["metrics"]["twr_pct"],"관측된 MDD (%)":v["metrics"]["mdd_pct"],"총 비용 (USD)":v["metrics"]["cost_usd"]} for k,v in body["variants"].items()],hide_index=True)
            st.caption("전술 묶음 제외 비교이며 개별 룰의 원천 기여도를 인증하지 않습니다. 1·3·5·10년은 실제 기간이 충족된 창만 계산합니다.")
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


def render_qqq_retrospective_panel(st):
    with st.expander("확보한 QQQ 가격의 소급 연구"):
        st.caption("2026-10-04에 확보한 별도 연구 가격입니다. 과거에 알고 있던 신호·원본 날짜 정정·사전등록 OOS로 사용하지 않습니다.")
        with st.form("qqq_retrospective_confirm"):
            cost=st.number_input("QQQ 진입 수수료 (bp)",min_value=0.,max_value=1000.,value=7.,step=1.)
            confirmed=st.checkbox("소급 가격·분수 단위·진입 비용만 반영하는 비교임을 확인했습니다",value=False)
            submit=st.form_submit_button("보관 QQQ 가격 검토")
        if submit:
            if not confirmed:st.warning("연구 가정을 확인해 주세요.")
            else:
                try:
                    from qqq_retrospective_research import load_local,run
                    from research_bundle_artifacts import build
                    value=load_local();result=run(value,commission_bps=cost)
                    portable=build("QQQ_RETROSPECTIVE",value,result,{"commission_bps":cost})
                    st.session_state["qqq_retrospective_output"]={"cost":cost,"result":result,"zip":portable}
                except Exception as exc:st.error("보관 연구 자료를 확인하지 못했습니다: "+str(exc))
        saved=st.session_state.get("qqq_retrospective_output")
        if saved and saved["cost"]==cost:
            from research_observations import encode
            r=saved["result"]
            st.write(f"확인한 가격 {r['payload']['sessions']}거래일 · 확보 시각 {r['payload']['known_at']}")
            st.caption("제공자의 조정 가격 진단이며 전체 전략 성과나 인증된 총수익률이 아닙니다. SPY·NTSX·RPAR와 v2 가격 원천은 별도로 필요합니다.")
            st.download_button("QQQ 소급 연구 JSON 받기",encode(r),"qqq_retrospective.json",mime="application/json")
            st.download_button("QQQ 입력·결과 ZIP 받기",saved["zip"],"qqq_retrospective.zip",mime="application/zip")
            with st.expander("QQQ 연구 범위·근거"):
                st.json(r)
