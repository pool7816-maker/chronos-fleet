# W08 — 불변 사본의 대량 generation 이력 검사

2026-11-05 KST · 기준 `a3c41a5` · `codex/offline-generation-capacity`.
운영 기록자/새 generation 발행을 바꾸지 않고 대량 이력 검증을 별도 오프라인 작업으로 준비한다.
이전 성과 검토 묶음은 587 compile/3,887 passed와 실제 Streamlit·GitHub/Drive 반영을 완료했다.
그 실제 결과는 private `20261105-performance-followup-4c81d6e2`의 최종 결과/manifest를 따른다.

## 범위와 운영 예산

기존 전체 이력 재생은 매번 모든 사건을 검증하고 처음 상태를 UNKNOWN으로 시작한다.
현재 운영 read 8초·write 3초, 기존 archived audit 호출의 최대 30초는 그대로 둔다.
기존 상한을 넓히거나 100,000 저장 가능 숫자를 실제 성능 인증으로 바꾸지 않는다.

새 도구는 별도 계약 `OFFLINE_PINNED_COPY_FULL_REPLAY`다. 이미 보관한 사본을 새 private 위치에
복사한 뒤 원래 frozen runner로 모든 사건을 재생한다. 기본 전체 작업은 60초, 명시 상한은 600초다.
이는 검증 전용 사본의 유한 작업 예산이며 정상 운영 기록/조회 예산과 무관하다.
중단 뒤 디스크 cursor/prefix를 신뢰해 앞 사건을 건너뛰는 재개 기능은 없다.

## 입력 결속과 새 사본

`inspect_generation_snapshot.py plan`은 사본 파일·별도 SHA, frozen capsule·별도 manifest SHA,
외부 보관한 sequence/SHA pin, 작업 예산과 새 private plan 출력을 받는다.
경로·파일 hash/크기/수정시각·파일 식별자, 세대/manifest·외부 pin·도구 소스 hash와 생성시각을 결속한다.
`run`은 plan의 정확 SHA와 새 private job 디렉터리를 요구한다. plan은 1시간 이내여야 한다.

- 현재 설치 설정의 DB, 지정 SSD 운영 DB와 retired G: DB는 연결 전 거절한다.
  호스트 설정은 경로 차단용으로만 읽으며 인증/설정 원문을 출력·복사하지 않는다.
- 절대경로의 일반 단독 파일만 허용한다. symlink/junction·hard link alias, SQLite sidecar
  `-wal/-shm/-journal`, 형식/크기 오류를 거절한다. 사본의 파일 상한은 2,000,000,000 bytes다.
- 기존 job·파일이나 Git 작업 폴더 안에 진단 결과를 덮어쓰지 않는다.
  Windows 출력은 `D:\chronos-data\record-rehearsals` 또는 사용자 Local AppData의 Temp 아래로 제한한다.
  Drive/UNC 출력은 파일시스템 조회 전에 차단하고, junction은 상위 경로부터 확인한다.
  새 job에 원본과 같은 SHA의 snapshot을 만들어 작업하고 원본은 보존한다.
- 원래 frozen runner를 `-I -S -B` 별도 프로세스에서 실행한다. mode=ro/query_only와 SQL authorizer,
  쓰기/네트워크 거부·등록 소스/로드 경로·환경 검사, 모든 사건/원본 record/상태/event/publication/prefix 재생을 유지한다.
- parent 전체 deadline은 복사·자식 실행·후검사를 포함한다. timeout은 자식을 종료하고 미확인 결과를 남긴다.
  stdout 크기·보고서 contract/hash·manifest/세대·pin·사건 수/권한 플래그도 대조한다.
- 종료 후 원본/복사본의 SHA·원본 식별자/sidecar, frozen capsule·도구 정체성을 다시 확인한다.
  실패/timeout의 새 복사본·입출력 증거·plan/result를 보존하고 자동 삭제·재시도하지 않는다.

정상 결과도 `VERIFIED_OFFLINE_FULL_REPLAY`다. 원본 진위·당시 공개/vintage·실제 관측/OOS나
생산 용량 인증은 false다. 사본 파일 hash는 입력 bytes 결속이지 외부 신뢰나 실계좌 인증이 아니다.
처음/재시작의 전체 재생 없이 DB 자기 hash 또는 저장 cursor를 신뢰하는 경로는 없다.

## 검증과 실제 증거

새 도구 검사는 격리 합성 DB·실제 frozen child로 수행한다. 부모 DB/소켓 연결을 막고도 새 사본
전체 재생이 가능함을 확인한다. 변경/만료/미래 plan·다른 소스/도구·외부 pin 오류,
sidecar/하드링크/운영 경로·Git/Drive/UNC 출력·기존 job, timeout/잘못된 출력과 실행 중 원본/사본 변경을 검사한다.
정상 운영 세 가지 예산이 달라지지 않았는지도 확인한다.

100,000 사건의 별도 합성 구조 fixture와 외부 synthetic pin을 만들며 실제 frozen 사본 재생을 시도한다.
이를 자연 수집 100,000건·유효 관측 또는 실제 운영 write 3초/100k 인증으로 표시하지 않는다.
정확한 건수·시간/bytes·성공 여부와 실패는 아래 개인 증거가 정본이다. 출력 파일 부재는 성공이 아니다.
새 원본 생성/운영 migration·lease 획득·발행·DB/설정·예약/알림·주문은 실행하지 않는다.

개인 실제 결과:
`D:\chronos-data\record-rehearsals\20261105-generation-capacity-f4d8c5b1`의
단계별 synthetic-build-result/synthetic-capacity-result와 최종 FINAL_RESULT.json/manifest.json.
부모 소스 hash/전체 compile·non-live pytest는 별도 `logs/validation` receipt로 확인한다.
첫 전체 검사의 590 compile/3913 passed 뒤 사본 출력의 로컬 범위 보호를 보완했으며,
이후 새 전체 검증과 마지막 source의 100k 재검사 결과를 최종 근거로 사용한다.
이전 소스/논문 연구·복구·실패/ZIP/capsule/hash는 그대로 보존한다.

W08 실제 기록자는 현재 설치·동일 완료 run·살아 있는 동일 lease와 실제 lock/commit 비용 계측이 남는다.
새 세대의 한정 발행·자동 shadow·생산 전환은 이 도구에 연결하지 않는다.
W09 전체 원천 전술/실 ETF·W10 실제 관측/OOS/UNSET·W11 비교·W12 남은 raw 범위,
네 수동 원본 지표/폼 종료와 사용자 실제 사실·물리 검증은 계속 별도다.
