"""Explicit AAII upload review, with content-bound in-memory results only."""
from datetime import date, datetime, timezone
import hashlib
import re

from ui.broker_review_panel import _display_number

MAX_UPLOAD_BYTES = 2 * 1024**2


def _review_file(raw, *, retrieved_at):
    # The native parser and its dependency are loaded only after an explicit click.
    from collectors.aaii import parse_candidate
    return parse_candidate(raw, schema="NATIVE_XLS_REPORTED_V1", scale="fraction", retrieved_at=retrieved_at)


def _quality_labels():
    from collectors.aaii_xls import QUALITY_LABELS
    return QUALITY_LABELS


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError()
    return date.fromisoformat(value).isoformat()


def _validate(candidate, source_sha):
    if (not isinstance(candidate, dict) or candidate.get("contract") != "chronos.aaii_candidate.v1"
            or candidate.get("authority") != "CANDIDATE_ONLY" or candidate.get("canonical_write") is not False
            or candidate.get("schema") != "NATIVE_XLS_REPORTED_V1" or candidate.get("scale") != "fraction"
            or candidate.get("raw_sha256") != source_sha or not isinstance(candidate.get("selected"), dict)
            or not isinstance(candidate.get("native_quality"), dict)
            or not isinstance(candidate.get("observations"), list) or not 1 <= len(candidate["observations"]) <= 2600):
        raise ValueError()
    _day(candidate["selected"].get("reported_date"))
    for observation in candidate["observations"]:
        if not isinstance(observation, dict):
            raise ValueError()
        _day(observation.get("reported_date"))
    for field in ("bullish", "neutral", "bearish", "value"):
        if _display_number(candidate["selected"].get(field)) == "미확인":
            raise ValueError()


def render_aaii_native_review_panel(*, review_file=None, key_prefix="aaii_native"):
    import streamlit as st

    with st.expander("AAII 공식 Excel 원본 검토", expanded=False):
        st.caption("직접 받은 원본을 검토합니다. 기존 수동 입력과 운영 지표는 변경하지 않습니다.")
        upload = st.file_uploader("AAII 공식 Excel 원본", type=["xls"], max_upload_size=2,
                                  key=key_prefix + "_upload")
        cache_key, source_key = key_prefix + "_cached", key_prefix + "_source_sha256"
        raw, fingerprint = None, None
        if upload is not None:
            try:
                if type(upload.size) is not int or not 0 < upload.size <= MAX_UPLOAD_BYTES:
                    raise ValueError()
                # UploadedFile is already in memory. No filesystem, parsing,
                # network or persistence occurs while binding a changed upload.
                raw = upload.getvalue()
                if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_UPLOAD_BYTES:
                    raise ValueError()
                fingerprint = hashlib.sha256(raw).hexdigest()
            except Exception:
                st.warning("2MB 이하의 Excel 원본을 선택해 주세요. 이 파일의 기존 검토 결과는 지웠습니다.")
        if fingerprint != st.session_state.get(source_key) or fingerprint is None:
            st.session_state.pop(cache_key, None)
        st.session_state[source_key] = fingerprint
        if st.button("선택한 AAII 원본 검토", disabled=raw is None or fingerprint is None, key=key_prefix + "_review"):
            st.session_state.pop(cache_key, None)
            try:
                candidate = (review_file or _review_file)(raw, retrieved_at=datetime.now(timezone.utc).isoformat())
                _validate(candidate, fingerprint)
                st.session_state[cache_key] = candidate
            except Exception:
                st.error("원본 검토를 완료하지 못했습니다. 파일 형식과 최신 보고 행의 누락·품질을 확인해 주세요.")
        candidate = st.session_state.get(cache_key)
        if candidate is None:
            st.info("파일을 고른 뒤 검토 버튼을 눌러 주세요. 파일 선택이나 화면 재실행만으로 원본을 해석하지 않습니다.")
            return
        selected, observations, quality = candidate["selected"], candidate["observations"], candidate["native_quality"]
        st.caption(f"선택한 Reported Date: {selected['reported_date']} · 원본 확인 시각: {candidate.get('retrieved_at', '미확인')}")
        columns = st.columns(4)
        for column, title, field, unit in zip(columns, ("상승 전망", "중립 전망", "하락 전망", "Bull-Bear Spread"),
                                              ("bullish", "neutral", "bearish", "value"), ("%", "%", "%", "%p")):
            column.metric(title, _display_number(selected[field]) + " " + unit)
        dates = [observation["reported_date"] for observation in observations]
        st.caption(f"원본 보고일 범위: {min(dates)} ~ {max(dates)} · 보고 행 {len(dates):,}개")
        counts = []
        for field, label in (("candidate_valid_rows", "후보 값 확인 행"), ("flagged_rows", "품질 검토 행"),
                             ("missing_component_rows", "구성 비율 누락 행"), ("invalid_component_rows", "구성 비율 오류 행"),
                             ("sum_diagnostic_conflict_rows", "비율 합계 검토 행"), ("cached_spread_conflict_rows", "기존 Spread 값 검토 행")):
            count = quality.get(field)
            counts.append({"품질 항목": label, "행 수": count if type(count) is int and count >= 0 else None})
        st.dataframe(counts, hide_index=True, width="stretch")
        quality_labels = _quality_labels()
        flagged = []
        for observation in observations:
            native = observation.get("native_row", {})
            codes = native.get("quality_codes", []) if isinstance(native, dict) else []
            if codes:
                flagged.append({"Reported Date": observation["reported_date"],
                    "품질 검토": " · ".join(quality_labels.get(code, "기타 품질 검토") for code in codes)})
        if flagged:
            st.dataframe(flagged, hide_index=True, width="stretch")
        if quality.get("history_complete_without_flags") is not True:
            st.warning("과거 원본에 미확인 품질 항목이 있어 전체 이력을 검증 완료로 취급하지 않습니다.")
        st.info("Reported Date는 조사 종료일과 공표 시각을 확정하지 않습니다. 업로드 파일의 원천 진위·반복 자동 수집도 별도 확인이 필요합니다.")
        st.caption("표시는 소수점 두 자리이며 원본 정밀도는 유지합니다. 검토 결과는 이 화면에만 있고, 수동 입력 폼과 운영 지표는 유지됩니다.")
