# W09 — 원천 공개·주간 상태와 계좌 재생의 구간 연결

2026-11-05 KST · 기준 `9a085ef` · `codex/source-signal-stream`.
기존 [제공 입력 계좌 분할·재개](ACCOUNT_STREAM_REPLAY_20261104.md)에 원천 신호를 연결하는 별도 연구 계약이다.
방법론 정본·config/digest/THRESHOLDS의 수치·의미와 UNSET을 변경하지 않는다.

## 기존 계약과 계산 보존

기존 `v2_signal_replay.replay`의 500판단/10,000원천 record/4MB 상한과 결과 계약을 유지한다.
원래 알고리즘의 작은 내부 단계만 continuation을 받는다. 선언한 원천 bytes/공개·확보 시각을 검증하고,
가용 시각별 최신 vintage 선택과 주간 지속/해제 상태, 직전 판단/행 SHA·cursor를 구간 사이에 이어받는다.
이전 원천 이벤트를 다시 적용해 지속 주수를 늘리지 않는다. 늦은 revision은 확보 이후부터만 소비한다.

리팩터 전 자체 신호 코드의 Green/월간 revision/누락 세 가지와 원천→계좌 두 모드의 합성 결과 hash를
보존해 대조한다. 고정 engine identity mock은 이 회귀 시험에서만 쓰며 실제 source 검사를 우회하지 않는다.
실제 오래된 capsule/hash·실패 자료는 바꾸지 않는다. 엔진 소스가 달라지면 새 입력은 새 identity를 요구한다.

## 별도 스트림 계약

`v2_signal_stream`은 최대 256판단씩, 전체 10,000판단을 처리한다. 원천 10,000개/기존 의미·
단위/기간·공표≤확보≤현재 시각과 최초 UNKNOWN·선언 신선도/coverage 검사를 유지한다.
header에는 원천을 한 번 담고 매 chunk는 index/판단 시각만 받는다. checkpoint는 원천을 복제하지 않는다.
header·chunk/checkpoint는 4MB 이내이며 상태 여유를 위한 header 상한은 더 작다.

`v2_source_account_stream`은 같은 구간의 판단과 계좌 frame/event를 결속한다.
NFCI는 정확 Friday 관측만 허용하고 non-Friday Indeed는 원래 규칙대로 hash 목록으로 구분한다.
helper를 거치지 않은 직접 JSONL header도 이 투영 규칙을 검사한다.
원천으로 파생하는 항목은 기존 여섯 가지다: Layer0/Layer1·QQQ MDD·SMA20/60·자료 준비 여부.
거시/거품·개별 전술·cap 등 나머지 입력은 `PROVIDED_FROZEN_INPUTS`다. 자료 누락/UNKNOWN이
기존 broader gate를 올리지 못하며 여섯 항목을 전체 v2/17개 통제 인증으로 표시하지 않는다.

두 모드는 기존 `METHODOLOGY_PERSISTENCE`/`RUNTIME_CORE`를 그대로 사용한다.
원천 결과는 짧은 단일 재생의 원래 행/hash와 같고, 계좌는 같은 파생 입력을 기존 account stream에
넣은 행·현금/FIFO·미결제/지연 주문·탄약/기어·누적 성과와 같아야 한다.
header와 정확 checkpoint/prefix를 유지하면 분할 수가 달라도 결과/hash가 같다.
전체 원천 header는 미래 자료도 결속하므로 미래 자료 수정 시 외부 receipt/계좌 chain root는 달라질 수 있다.
그때에도 과거 as-of 근거·경제적 계획/체결·자본 값은 달라지지 않아야 한다.

## 명시 파일 도구·중단 보존

`header_from_specs(source_spec, account_spec, mode)`로 만든 header를 JSONL 첫 줄에,
이후 `start_index/frames/events`를 최대 256개씩 기록한다. 별도 CLI는 다음과 같다.

```text
replay_v2_source_account_stream.py --input <절대 JSONL> --output-directory <새 로컬 private 폴더>
```

입력 파일은 64MB 이내이며 절대경로/일반 파일·상위 junction/symlink/UNC를 확인한다.
입력의 bytes SHA·크기/수정시각·파일 식별자가 실행 전후 같아야 성공 manifest를 만든다.
출력은 Windows의 `D:\chronos-data\record-rehearsals` 또는 사용자 Local AppData Temp 아래,
Git 외부의 새 폴더로 제한한다. Drive/UNC 출력과 기존 폴더 덮어쓰기는 거절한다.
공개 연구 원본 보관 위치는 계속 `G:\내 드라이브\시장 상황 분석`이며 계좌 포함 새 출력은 로컬에 둔다.

행/원천 결과·checkpoint·각 bytes/SHA manifest를 구간별로 남긴다. 실패 시 마지막 완결 checkpoint와
부분 파일을 보존한다. 재개는 다른 새 폴더에서 같은 header·코드/환경과 아래 외부 결속을 모두 요구한다.
`--resume-checkpoint`, `--expected-checkpoint-sha256`, `--expected-prefix-sha256`.
순서/중복/겹침·child count·원천/cursor·환경/엔진·hash가 다르면 이어가지 않는다.
이 self-hash는 선언 파일의 결속이지 실제 원본 진위·과거 공개/vintage의 독립 인증이 아니다.

## 실제 검사와 잔여

변경 전 hash 회귀·짧은 분할별 동일성·공개 사이의 revision/주간 상태·미래 자료 독립성·더 넓은 gate,
501 합성 세션의 연결·기존 500 거절·NEW 재개/외부 pin·cloud 차단·원본 변경 후 실패를 검사한다.
501 단위 검사의 일부 자료 누락은 의도적으로 BLOCKED_DATA다. 이를 완전 원천/건전 데이터 인증으로 읽지 않는다.
별도 private CLI 재생의 정확 source 수·coverage·건수/시간은 실행 증거가 정본이다.

이번 전체 compile/non-live·실제 별도 합성 재생·동기화/현재 운영 읽기 결과는
`D:\chronos-data\record-rehearsals\20261105-source-signal-stream-72de3a19`의 단계별 결과와
`FINAL_RESULT.json`/`AUTONOMOUS_RESULT.md`/`manifest.json`을 따른다. 파일 부재는 완료가 아니다.
앞 W08 `9a085ef`는 590 compile/3916 passed·합성 100k frozen 재생 약 82.33초·master/GitHub/Drive 반영을 완료했다.
UK BOE/FTSE 제한 raw 대조도 새 연구 manifest에 보존했으며 전체 논문/OOS/사용권 인증은 아니다.

공통 실제 ETF/가격·분배/기업행사·원천 진위/당시 vintage, 나머지 전술 원천, 전체 통제군·독립 위기/비용/OOS,
90/126/252 실제 관측과 수치 수용/승격은 남는다. 합성 501 또는 재시작을 실제 관측으로 세지 않는다.
운영 DB·원장·수집/백필·generation 발행/lease·자동 shadow·알림/예약·정책·주문은 연결/변경하지 않는다.
