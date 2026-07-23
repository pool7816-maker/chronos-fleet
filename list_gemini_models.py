# ══════════════════════════════════════════════════════════════════════
# list_gemini_models.py — Gemini 모델 ID 스모크 (v2026.07.19)
#
# ai_models.py 의 gemini-* api_id 가 실제 계정/키에서 유효한지 10초 확인용.
# secrets.json 의 GEMINI_API_KEY 로 /v1beta/models 를 조회해:
#   ① 레지스트리에 등록된 ID 의 존재 여부 판정 (✅/❌)
#   ② 계정에서 보이는 gemini-3* 계열 전체 ID 나열
# ID 가 다르면 ai_models.py 의 gemini-* api_id 두 줄만 고치면 된다
# (list_openai_models.py 와 동일한 단일 수정점 계약).
#
# 사용: python -X utf8 list_gemini_models.py
# ══════════════════════════════════════════════════════════════════════

import sys


def main() -> int:
    from database import get_gemini_key
    from ai_models import GEMINI_ID_MAP

    key = get_gemini_key()
    if not key:
        print("❌ GEMINI_API_KEY 가 secrets.json 에 없습니다 — 먼저 기입하세요.")
        return 1

    import requests
    try:
        resp = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"key": key, "pageSize": 200}, timeout=30)
        resp.raise_for_status()
        # 응답 model.name 은 "models/gemini-3.6-flash" 형태 → 접두 제거
        ids = sorted(m["name"].split("/", 1)[-1]
                     for m in resp.json().get("models", []))
    except Exception as e:
        print(f"❌ /v1beta/models 조회 실패: {e}")
        return 1

    print(f"═══ Gemini 모델 ID 스모크 (계정 가시 모델 {len(ids)}종) ═══")
    print("\n[레지스트리 등록 ID 검증]")
    ok = True
    for k, api in GEMINI_ID_MAP.items():
        found = api in ids
        ok &= found
        print(f"  {'✅' if found else '❌'} {k}: api_id='{api}' "
              f"{'(존재)' if found else '(계정에 없음 — 아래 목록에서 실제 ID 확인)'}")

    print("\n[gemini-3 계열 실제 ID 목록]")
    hits = [i for i in ids if "gemini-3" in i]
    for i in hits or ["(gemini-3 계열 없음 — 전체 목록 확인 필요)"]:
        print(f"  - {i}")

    if not ok:
        print("\n→ ai_models.py 의 해당 gemini-* api_id 를 위 실제 ID 로 정정 후 "
              "Streamlit 재시작 (3개 페이지 자동 반영).")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
