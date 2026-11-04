"""No-network routing from legacy forms to the authenticated common UI."""
from write_authority import policy


def common_app_url():
    import server_runtime
    from streamlit_recording import HTTPSAPI
    value = server_runtime.load()
    # Reuse the exact HTTPS/private-origin validator without making an HTTP call.
    return HTTPSAPI(value["origin"]).origin + "/app/"


def render_common_recording_link(st, label):
    st.info(label + "은 공통 기록 화면에서 입력·미리보기·저장 확인을 진행하세요.")
    try:
        st.link_button("공통 기록 화면 열기", common_app_url())
    except (OSError, KeyError, ValueError, RuntimeError):
        st.caption("이 설치의 공통 기록 화면 연결을 먼저 확인해야 합니다.")


def legacy_writes_allowed():
    return policy() == "LEGACY"
