# ══════════════════════════════════════════════════════════════════════
# list_openai_models.py — OpenAI 모델 ID 스모크 (v2026.07.12)
#
# ai_models.py 의 gpt-* api_id 가 실제 계정에서 유효한지 10초 확인용.
# secrets.json 의 OPENAI_API_KEY 로 /v1/models 를 조회해:
#   ① 레지스트리에 등록된 ID 의 존재 여부 판정 (✅/❌)
#   ② 계정에서 보이는 gpt-5* / luna / sol 계열 전체 ID 나열
# ID 가 다르면 ai_models.py 의 api_id 두 줄만 고치면 된다.
#
# 사용: python -X utf8 list_openai_models.py
# ══════════════════════════════════════════════════════════════════════

import sys


def main() -> int:
    from database import get_openai_key
    from ai_models import OPENAI_ID_MAP

    key = get_openai_key()
    if not key:
        print("❌ OPENAI_API_KEY 가 secrets.json 에 없습니다 — 먼저 기입하세요.")
        return 1

    import requests
    try:
        resp = requests.get(
            "https://api.openai.com/v1/models",
            headers={"Authorization": f"Bearer {key}"}, timeout=30)
        resp.raise_for_status()
        ids = sorted(m["id"] for m in resp.json().get("data", []))
    except Exception as e:
        print(f"❌ /v1/models 조회 실패: {e}")
        return 1

    print(f"═══ OpenAI 모델 ID 스모크 (계정 가시 모델 {len(ids)}종) ═══")
    print("\n[레지스트리 등록 ID 검증]")
    ok = True
    for k, api in OPENAI_ID_MAP.items():
        found = api in ids
        ok &= found
        print(f"  {'✅' if found else '❌'} {k}: api_id='{api}' "
              f"{'(존재)' if found else '(계정에 없음 — 아래 목록에서 실제 ID 확인)'}")

    print("\n[gpt-5 / luna / sol 계열 실제 ID 목록]")
    hits = [i for i in ids
            if "gpt-5" in i or "luna" in i.lower() or "sol" in i.lower()]
    for i in hits or ["(해당 계열 없음 — 전체 목록 확인 필요)"]:
        print(f"  - {i}")

    if not ok:
        print("\n→ ai_models.py 의 해당 api_id 를 위 실제 ID 로 정정 후 "
              "Streamlit 재시작 (3개 페이지 자동 반영).")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
