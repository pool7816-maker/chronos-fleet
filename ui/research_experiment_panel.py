"""Explicit offline research forms. Never opens DB, collects, or loads production plans."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone


def render_research_experiment_panel(st):
    from research_observations import (AXES, SIGNALS, ASSESSORS, TIMINGS, OPPORTUNITIES,
                                       DEPLOYMENTS, SOURCE_REGISTRY, read_json, validate_sources,
                                       make_observation, digest, encode, ResearchError)
    from research_replay import run_experiment
    from research_artifacts import build_zip, example_experiment, example_sources, read_observation_zip
    with st.expander("기회 관찰 · 오프라인 비교 연구"):
        st.caption("사용자가 제공한 자료로 연구합니다. 생산 전략 변경·수집·DB 저장·주문을 실행하지 않습니다.")
        st.caption("비교 기준은 제공된 연구 일정입니다. 실제 v2 전체 재현과 인과 기여도는 미인증입니다.")
        with st.expander("원천 안내와 파일 예시"):
            st.dataframe([{"원천": v["label"], "공식 안내": v["url"], "주의": v["caveat"]}
                          for v in SOURCE_REGISTRY.values()], hide_index=True)
            st.download_button("빈 원천 파일 예시", encode(example_sources()), "research_sources.json",
                               mime="application/json", key="research_source_template")
            st.download_button("합성 비교 예시 (실제 시장 자료 아님)", encode(example_experiment()),
                               "synthetic_research_experiment.json", mime="application/json",
                               key="research_experiment_template")
            st.caption("각 자료에는 관측일·공표 시각·확보 시각·원본 버전·발췌 원문이 필요합니다. "
                       "공표 시각이나 원본 버전을 모르면 당시 정보로 인정하지 않습니다.")
        source_file = st.file_uploader("관찰 근거 자료 파일", type=["json"], key="research_sources_upload")
        if source_file is not None:
            try:
                pack = read_json(source_file.getvalue())
                records = validate_sources(pack)
                labels = {r["evidence_id"]: f"{r['label']} · {r['observed_on']} · {r['evidence_id'][:8]}"
                          for r in records}
            except (ResearchError, TypeError, KeyError) as exc:
                st.error(f"근거 자료를 읽지 못했습니다: {exc}")
            else:
                with st.form("research_observation_form"):
                    timing = st.selectbox("관찰 기록 방식", list(TIMINGS), format_func=TIMINGS.get)
                    past = st.date_input("과거 복기 대상일 (복기일 때 사용)",
                                         value=date.today() - timedelta(days=1),
                                         max_value=date.today() - timedelta(days=1))
                    axes = {}
                    for code, label in AXES.items():
                        st.write(label)
                        signal = st.selectbox(label + " 평가", list(SIGNALS), format_func=SIGNALS.get,
                                              key="research_signal_" + code)
                        assessor = st.selectbox(label + " 평가 출처", list(ASSESSORS), format_func=ASSESSORS.get,
                                                key="research_assessor_" + code)
                        ids = st.multiselect(label + " 근거 문서·자료", list(labels), format_func=labels.get,
                                             key="research_evidence_" + code)
                        # input-governance: allow-free-text — 각 축의 판단 근거를 원문 메모로 보존
                        memo = st.text_area(label + " 근거 메모", key="research_memo_" + code)
                        axes[code] = {"signal": signal, "assessor": assessor, "evidence_ids": ids, "memo": memo}
                    opportunity = st.selectbox("기회 수준 (사용자 평가)", list(OPPORTUNITIES),
                                               format_func=OPPORTUNITIES.get)
                    deployment = st.selectbox("관찰용 배치 수준", list(DEPLOYMENTS), format_func=DEPLOYMENTS.get)
                    memo = st.text_area("종합 근거·반증 조건 메모")
                    invalidation = st.text_area("반증·관찰 중단 조건 메모")
                    confirmed = st.checkbox("제공 자료와 평가를 확인했습니다", value=False)
                    submitted = st.form_submit_button("기회 관찰 자료 만들기")
                current = digest([pack, axes, timing, past.isoformat(), opportunity, deployment, memo, invalidation])
                if submitted:
                    if not confirmed:
                        st.warning("자료와 평가를 확인한 뒤 만들어 주세요.")
                    else:
                        try:
                            cutoff = datetime.combine(past, time(23, 59, 59), tzinfo=timezone(timedelta(hours=9))).isoformat()
                            observation = make_observation(pack, axes, opportunity=opportunity, deployment=deployment,
                                                           timing=timing, cutoff=cutoff if timing == "HINDSIGHT" else None,
                                                           memo=memo, invalidation=invalidation)
                            st.session_state["research_observation_download"] = {
                                "selection": current, "observation": observation,
                                "zip": build_zip(sources=pack, observation=observation)}
                        except (ResearchError, OSError, TypeError, KeyError) as exc:
                            st.error(f"관찰 자료를 만들지 못했습니다: {exc}")
                saved = st.session_state.get("research_observation_download")
                if saved and saved["selection"] == current:
                    observation = saved["observation"]
                    st.caption("실제 기록 시각: " + observation["payload"]["recorded_at"])
                    st.dataframe([{"축": AXES[code], "평가": SIGNALS[row["signal"]],
                                   "선언된 당시 자료 조건 충족": row["eligible_by_declared_lineage"]}
                                  for code, row in observation["payload"]["axes"].items()], hide_index=True)
                    st.dataframe([{"자료": row["label"], "관측일": row["observed_on"],
                                   "제공 값": row.get("value"), "단위": row["unit"],
                                   "선언된 당시 자료 조건 충족": row["lineage"]["eligible_by_declared_lineage"],
                                   "제외 사유": ", ".join(row["lineage"]["exclusions"])}
                                  for row in observation["payload"]["consumer_watch"] + observation["payload"]["rates_context"]],
                                 hide_index=True)
                    st.caption("시각 조건 충족도 원천 진위·축 독립성·매매 신호를 인증하지 않습니다.")
                    st.download_button("관찰 자료 ZIP 보관", saved["zip"],
                                       "opportunity_" + observation["sha256"][:12] + ".zip",
                                       mime="application/zip", key="research_observation_zip")
        previous_file = st.file_uploader("이전 기회 관찰 ZIP (비교 연결 시 선택)", type=["zip"], key="research_previous_upload")
        previous_sources = previous_observation = None
        previous_hash = None
        if previous_file is not None:
            try:
                previous_sources, previous_observation = read_observation_zip(previous_file.getvalue())
                previous_hash = previous_observation["sha256"]
                st.caption("연결할 관찰 해시: " + previous_hash)
            except ResearchError as exc:
                st.error(f"이전 관찰 자료를 읽지 못했습니다: {exc}")
                return
        experiment_file = st.file_uploader("동일 조건 비교 자료 파일", type=["json"], key="research_experiment_upload")
        if experiment_file is not None:
            try:
                spec = read_json(experiment_file.getvalue())
                selection = digest([spec, previous_hash])
            except ResearchError as exc:
                st.error(f"비교 파일을 읽지 못했습니다: {exc}")
                return
            with st.form("research_experiment_form"):
                st.caption("USD·조정가격 연구 단위·동일 입금 시점으로 비교합니다. 수수료/슬리피지만 계산하며 "
                           "환전·세금·결제·실제 주문수량은 계산하지 않습니다.")
                confirmed = st.checkbox("일정·입금·비용·기간을 확인했습니다", value=False)
                submitted = st.form_submit_button("오프라인 비교 계산")
            if submitted:
                if not confirmed:
                    st.warning("비교 조건을 확인한 뒤 계산해 주세요.")
                else:
                    try:
                        result = run_experiment(spec, observation=previous_observation)
                        st.session_state["research_experiment_download"] = {
                            "selection": selection, "result": result,
                            "zip": build_zip(sources=previous_sources, observation=previous_observation, experiment=spec, result=result)}
                    except (ResearchError, KeyError, TypeError, OverflowError) as exc:
                        st.error(f"비교를 실행하지 못했습니다: {exc}")
            saved = st.session_state.get("research_experiment_download")
            if saved and saved["selection"] == selection:
                result = saved["result"]
                st.dataframe([{"일정": row["label"], "비용 후 TWR (%)": row["metrics"]["twr_pct"],
                               "최대 낙폭 (%)": row["metrics"]["mdd_pct"],
                               "비용 (USD)": row["metrics"]["cost_usd"],
                               "수중 기간 (거래 세션)": row["metrics"]["longest_underwater_sessions"],
                               "마지막까지 미회복": row["metrics"]["unrecovered_at_end"]}
                              for row in result["payload"]["results"].values()], hide_index=True)
                st.caption("합성/제공 일정 연구 결과. 실제 v2 통제군·사전 등록·OOS 진위 미인증. 생산 승격 기준은 UNSET입니다.")
                st.download_button("입력·비교 결과 ZIP 보관", saved["zip"],
                                   "research_" + result["sha256"][:12] + ".zip",
                                   mime="application/zip", key="research_result_zip")
                with st.expander("가정·해시·일정별 상세 결과"):
                    st.json(result)

        st.write("상담에서 읽을 연구 자료 보관")
        st.caption("검증된 원문 ZIP을 이 본체의 비공개 보관 폴더에 저장합니다. 기존 상담 읽기 도구로 선택해 읽을 수 있습니다.")
        artifact_file = st.file_uploader("보관할 연구 ZIP", type=["zip"], key="research_catalog_upload")
        with st.form("research_catalog_publish"):
            publish_confirm = st.checkbox("이 연구 ZIP의 본체 보관을 확인했습니다", value=False)
            publish_submit = st.form_submit_button("상담용 연구 ZIP 보관")
        if publish_submit:
            if artifact_file is None or not publish_confirm:
                st.warning("ZIP을 선택하고 보관을 확인하세요.")
            else:
                from research_artifacts import publish_artifact
                try:
                    receipt = publish_artifact(artifact_file.getvalue())
                    st.success("연구 ZIP을 보관했습니다. 원문 해시: " + receipt["sha256"])
                except Exception as exc:
                    st.error(f"보관하지 못했습니다: {type(exc).__name__}: {exc}")
