"""User-triggered, in-memory review bundle panel; rendering causes no DB/network I/O."""
from __future__ import annotations


def render_review_bundle_panel(st):
    with st.expander("월간 검토 자료 묶음"):
        st.caption("시장·현금·포트폴리오를 같은 읽기 시점으로 묶습니다. 원문 일지와 ETF 자료는 별도로 선택해 참고합니다.")
        if st.button("검토 자료 만들기", key="review_bundle_build"):
            st.session_state.pop("review_bundle_download", None)
            try:
                from review_bundle import capture_current_bundle, bundle_zip, strict_json
                files = capture_current_bundle()
                manifest = strict_json(files["manifest.json"])
                portfolio = strict_json(files["portfolio.json"])
                st.session_state["review_bundle_download"] = {
                    "bytes": bundle_zip(files), "created_at": manifest["created_at"],
                    "portfolio_status": portfolio["status"],
                    "market_date": manifest["snapshot"]["market_date"]}
            except Exception as exc:
                st.error(f"자료 묶음을 만들 수 없습니다: {type(exc).__name__}: {exc}")
        download = st.session_state.get("review_bundle_download")
        if download:
            st.caption(f"생성 시각: {download['created_at']} · 시장 저장일: {download['market_date']}")
            if download["portfolio_status"] != "OK":
                st.warning("포트폴리오 자료를 확인할 수 없어 비중·목표 표를 보류했습니다. 상태와 사유는 묶음에 있습니다.")
            st.caption("현재 주문 판단은 최신 판단 패킷을 사용합니다. 이 묶음은 생성 시점의 연구 참고 자료입니다.")
            st.download_button("검토 자료 내려받기", data=download["bytes"],
                               file_name="chronos_review_bundle.zip", mime="application/zip",
                               key="review_bundle_download_button", on_click="ignore")
