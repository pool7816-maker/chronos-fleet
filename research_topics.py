"""일지 발췌와 MCP 절 선택의 공통 주제 정본. 판단/주문 권위 없음."""
from __future__ import annotations

TOPIC_VERSION = "chronos.research_topics.v1"
# (안정 코드, 한글 라벨, 제목/본문 패턴, 우선 제목 패턴)
TOPICS = (
    ("assessment", "현재 판단", r"레짐|사분면|종합.*판정|압축.*결론|종합.*보고|시장.*판단", r"레짐.*(?:선고|판정|확정)|현재.*사분면|종합.*판정|압축.*결론"),
    ("period_change", "기간 변화", r"전월.*대비|지난주.*대비|전주.*대비|변화|전환|달라", r"전월.*대비|지난주.*대비|전주.*대비"),
    ("risk", "위험·반증", r"risk|위험|리스크|실패|패배|보류|철회|반증", r"risk.*시나리오|risk\s+[a-z]\b|위험.*조건|반증|철회"),
    ("actions", "행동 조건", r"시나리오|액션|전술.*지침|실행.*우선|잔여.*조건|대응|조건|현금|SGOV", r"실행.*우선|전술.*지침|본대.*조건|행동.*조건"),
    ("reflection", "회고·교훈", r"사령관.*리뷰|회고|복기|메타인지|심리|교훈|운용.*철학", r"사령관.*리뷰|사령관.*회고|운용.*철학|교훈"),
    ("opportunity", "기회·미실행", r"기회|opportunity|미실행|놓친|상방", r"기회.*(?:비용|평가|조건)|미실행|놓친"),
    ("deployment", "현금·배치", r"배치|배분|적립|투입|deploy|사용.*현금", r"현금.*(?:배치|투입)|배치.*조건|deployment"),
    ("process_outcome", "과정·결과", r"과정|결과|운|실력|process|outcome", r"과정.*결과|운.*실력|process.*outcome"),
    ("optionality", "선택권", r"선택권|옵셔널리티|optionality|여력|대기.*가치", r"선택권|옵셔널리티|optionality"),
    ("stage_constraints", "단계·제약", r"단계|제약|승격|준비도|M1|FULLY_LIVE|관문", r"단계.*제약|승격.*조건|준비도|관문"),
)
TOPIC_PATTERNS = {"all": "", **{code: pattern for code, _, pattern, _ in TOPICS}}
TOPIC_ALIASES = {"current_assessment": "assessment", "action_conditions": "actions"}


def normalize_topic(code: str) -> str:
    result = TOPIC_ALIASES.get(code, code)
    if result not in TOPIC_PATTERNS:
        raise ValueError("unsupported section topic")
    return result


def topic_options() -> list[dict]:
    return [{"code": code, "label": label} for code, label, _, _ in TOPICS]
