# 운영 전환 준비 묶음 1 — 복구·기록 재개·특수 도구

2026-10-25. `b36cf42`의 승인 GitHub·Drive 동기화와 이번 시작 MATCH를 확인했다.
이 문서는 준비된 구현과 후속 실제 전환을 구분한다. 과거 명령 예시는 이번 실행 승인이 아니다.
사용자는 복구 키에 현재 H: USB를 사용할 수 있다고 했고, 보존 정책은 **삭제 없이 보관**을 선택했다.
실제 개인 파일·USB·외부 전달 증거는 Git 제외 `logs/release_readiness/20261025/`를 따른다.

## 원래 거래·현금·판단 확인서의 계산 재개

선택 migration 14 `platform_record_effects`는 원래 v12 확인서에 FK로 연결된 append-only 이력만 추가한다.
기존 12/13 SQL·서명·확인서·금융 사실을 수정하거나 가짜 v13 command receipt를 만들지 않는다.
v11 조회와 v12 원래 기록, v13 공통 명령은 각각 기존 구조에서 호환된다. 14 없이 v13 계산 재개도 유지한다.
원래 v12 확인서의 새 재개 기능은 14 적용 전에는 필요한 선택 이관을 명확히 안내한다.
**실제 운영 DB에 12/13/14를 적용하지 않았다.** 실제 전환 때 최신 backup/status/plan/apply 경계를 따른다.

14 이후 새 거래·현금은 사실+원 확인서+pending 갱신 이력을 같은 commit에 저장한다.
판단은 NONE/complete이며 불필요한 포트폴리오 계산을 실행하지 않는다.
기록 후 계산 결과는 별도 이력이다. 결과 기록 실패는 원 사실을 보존하고 미완료로 남긴다.
이관 전 확인서는 당시 계산 결과가 영속되지 않았으므로 `ORIGINAL_REFRESH_NOT_RECORDED`로 표시한다.
GET에서 이력을 생성하거나 과거 성공을 추정하지 않는다.

PC·모바일의 동일한 확인서 ID 조회/계산 복구 화면으로 두 형식을 사용한다.
명시 재개는 원 금융 요청과 다른 UUID·최신 원장/개인 입력/이력 token·사용자 확인·writer·백업 ACK를 요구한다.
두 형식을 가로지르는 retry UUID 재사용을 거절하고 source/retry OS lock으로 동시 claim을 직렬화한다.
원래 사실·체결 가격을 재저장하지 않고 **현재** 원장/가격으로 파생만 재구성한다.
타임아웃/단절 뒤 GET 확인과 같은 retry의 결과 재조회는 추가 계산을 실행하지 않는다.
최종 ACK 실패가 이미 완료한 파생 계산까지 원자 취소한다는 주장은 하지 않는다.

## PC 전용 특수 도구

`operator_tools.py`는 파일 bytes·원본 경로 fingerprint·기존 가격 cache/선택 backup에 결속한 plan을 만든다.
plan은 DB 연결/네트워크/쓰기 0이다. 실행은 정확한 plan SHA/새 보호 증거 폴더/PRIMARY/명시 Apply를 요구한다.
source를 먼저 보존하고 불변 pending을 남긴다. 완료 증거가 없으면 불명 상태로 조사하며 자동 재실행하지 않는다.
파일만 남은 pending을 삭제해 해결하지 않는다.

| 안정 코드 | 입력과 실행 경계 |
|---|---|
| CSV_BACKFILL | `date,keyword,value` CSV, 8개 정본 지표 코드/유한값/날짜/중복/10,000행 검증. 별도 승인된 LEGACY 정비 시간·전체 일관 backup·live lease·같은 transaction의 값/lineage 저장. API_ONLY/FROZEN에서는 차단 |
| PRICE_SNAPSHOT_IMPORT | 기존 해시 포함 조정가격 JSON 검증. 당시 provider/확보 시각/요청 기간을 보존하고 기존 cache도 별도 보존. 다운로드·가격 생산 채택·계좌 전체 성과 인증 없음 |
| RESEARCH_ZIP_PUBLISH | 기존 전체 ZIP 재계산/검증과 해시 이름의 불변 보관을 재사용. 명시 CLI의 신뢰된 API channel이며 원장/DB·주문 권한을 부여하지 않음 |

CSV 지표 사전은 `market_input_taxonomy.py`를 본체와 CLI가 공유한다. 분류를 자유문으로 확장하지 않는다.
수동 자료의 날짜는 원래 UI 계약상 사용자 관측일 진술이며 과거 공개 시각/vintage 인증이 아니다.
기존 backup의 모든 테이블/구조와 현재를 대조하되 방금 획득한 자신의 `collect_lease` 내용만 제외한다.
lease 소유·run·만료를 같은 writer transaction에서 다시 확인하고 원천 값+meta를 함께 저장한다.
수집/shadow/생산 재판정·자동 backfill은 호출하지 않는다.

API_ONLY 전환 후 기존 Streamlit 쓰기 버튼은 계속 사용할 수 있다고 안내하지 않는다.
일반 입력은 App/PC 관리로, 위 특수 도구는 승인된 CLI로 보존한다.
CSV가 필요하면 다른 writer/예약을 멈추고 보호된 정비 절차로 LEGACY 상태를 **별도 승인·검증**해야 한다.
CLI가 호스트 정책을 스스로 변경하지 않는다. 정비 완료 후 API_ONLY 복귀와 단독 writer 확인을 수행한다.
전체 원장·세금·오프라인 연구/ZIP 생성의 기존 읽기/다운로드 기능도 삭제하지 않는다.

예시(준비/파일 검토만):

```bat
venv\Scripts\python.exe -X utf8 operator_tools.py --tool CSV_BACKFILL --source <검토할 CSV 절대경로> --backup-manifest <검증 백업 manifest>
venv\Scripts\python.exe -X utf8 operator_tools.py --tool PRICE_SNAPSHOT_IMPORT --source <확보한 조정가격 JSON>
venv\Scripts\python.exe -X utf8 operator_tools.py --tool RESEARCH_ZIP_PUBLISH --source <선택한 ZIP>
```

## 암호화 복구와 USB 키 분리

`recovery_vault.py`는 검증된 기존 kit v1/v2만 받아 표준 **age v1.3.2**로 암호화한다.
age 공개키 파일 1개로 암호화하며 백업 서버에 비밀키가 필요하지 않다. 암호 알고리즘을 자체 구현하지 않는다.
`setup_recovery_identity.py`는 명시 실행에서만 새 이동식 USB 폴더에 비밀키를 직접 생성한다.
로컬에는 공개키·그 지문과 설치 증거만 보관한다. 비밀키를 stdout/환경/명령행/로컬 임시 파일에 넣지 않는다.
복원 명령행에는 비밀값 대신 USB 파일 경로만 사용한다. USB 분리·안전 보관 확인은 사람의 후속 단계다.
H:는 해당 확인 시 exFAT/Removable/USB였다. exFAT 파일 권한을 NTFS 보호 ACL로 인증하지 않는다.
다른 PC에서는 드라이브 문자가 같다는 이유만으로 같은 USB라고 신뢰하지 않는다.

도구는 전역 설치 없이 private 위치에서 버전·실행 파일 SHA를 pin한다.
다운로드 원본은 공식 GitHub release asset이며 게시 SHA-256을 TLS로 대조했다.
이는 Sigsum proof 검증이나 Windows Authenticode 서명 인증과 다르며 그 인증을 주장하지 않는다.

암호화 전후에 원 kit 전체 inventory와 공개키 bytes를 재대조한다. 새 대상만 만들고 기존 자료를 덮어쓰지 않는다.
임시 평문 ZIP은 보호된 임시 파일에만 존재하며 close에서 제거된다. 원본/백업 보존 정책의 삭제와 구분한다.
원래 경로/파일명·인증·역할 목록은 암호문 안에만 포함한다. 공개 envelope에는 임의 암호문 이름,
SHA/크기/생성 시각/공개키 지문·도구 지문/kit 지문과 KEEP_ALL만 남긴다.
SHA는 별도 보관·선택해야 한다. 파일과 함께 바꿀 수 있는 SHA만으로 출처 서명을 인증하지 않는다.

복호화는 전체 age stream 인증이 성공한 다음에만 ZIP을 해석한다.
경로 탈출/Windows 특수 경로/중복·대소문자 충돌·링크·한도 초과를 거절하며 inventory/각 SHA/DB 전체를 재대조한다.
실패 시 원 암호문과 새 불완전 폴더를 보존하며 성공 proof를 발행하지 않는다.
복원한 설정·인증은 설치하지 않는다. 기존 kit/hash·옛 ZIP/capsule을 새 형식으로 덮어쓰지 않는다.

Drive 외부 보관은 기존 전용 OAuth/drive.file/고정 폴더와 pinned rclone을 사용한다.
업로드 대상은 암호문과 최소 envelope **2개뿐**이다. 비밀키·평문 kit·해제 ZIP은 업로드하지 않는다.
immutable 전송 후 provider ID/size/MD5를 별도 조회하고 새 폴더 재다운로드·독립 SHA/USB 복호화로 검증한다.
이 복구 묶음의 외부 전달 증거는 금융 기록을 허용하는 주기 DB backup ACK와 별개다.
보존은 KEEP_ALL이며 sync/delete/자동 정리·기존 백업 삭제는 구현하지 않는다. 증가 용량은 운영에서 관측해야 한다.

## 실제 전환에 넘길 실행 순서

1. 검증 소스/개인 자료/복구 key·암호문 envelope SHA/외부 복원 증거를 보존한다.
2. 사용자의 기록 중단 시간을 정하고 현재 source/host/Advisor/설정·예약의 before/after plan을 새로 대조한다.
3. 기존 앱·수집·예약 writer를 중지하고 live lease 완료를 기다린다. source를 FROZEN으로 보호한다.
4. 새 SSD 보호 저장소에 최신 일관 DB/연구/개인 자료를 준비한다. 과거 kit를 최신 운영 DB로 덮어쓰지 않는다.
5. host/Advisor/서버 경로·구 경로 retirement를 검토 적용하고 Advisor RO를 확인한다.
6. 필요한 선택 12/13/14는 status/plan·직전 backup·명시 apply·기존 원장/이관 보존 확인을 거친다.
7. 읽기 서버/백업을 무인 신원으로 확인한 뒤 단독 collector/감시·정기 알림/외부 관측을 단계 적용한다.
8. 보호된 시험 사본의 기록/단절·중복·파생 재개를 확인하고 실제 로그아웃/재부팅·외부 복구를 검증한다.
9. 최신 정기 DB ACK와 실패 시 새 저장 차단을 확인한 뒤 실제 금융 기록 활성화를 별도 결정한다.

새 PC의 실행 환경·신뢰·Tailscale 장치·키/인증 복구와 옛 PC writer 중지는 별도 이전 검증이다.
같은 PC의 암호화/복원 성공은 새 PC/로그아웃 무인 운용, 5분 손실/1시간 운영 복구 인증이 아니다.
이번 묶음은 실제 SSD 전환·운영 DB 이관·예약/정기 알림·기록 권한을 활성화하지 않는다.
자동 주문 OFF·전략·새 세대/shadow·신선도/acceptance UNSET은 유지한다.

## 검증과 증거 재사용

원래 12/13 이관 불변·14 append-only/사실 원자성·원/공통 확인서의 재개/단절·UUID 충돌을 격리 DB로 검증한다.
도구는 합성 CSV/가격/ZIP·검증 사본을 쓰며 실제 소급·가격 다운로드·ZIP 발행은 실행하지 않는다.
암호화 단위 시험의 가짜 helper와 실제 pinned age의 USB/오키·손상 거부/외부 왕복 증거를 구분한다.
Node 시험/build와 개발 의존성 점검을 수행한다. 확인된 Vite/Windows 개발 서버 취약점은 같은 7계열 수정판으로
갱신하고 esbuild도 허용된 수정판으로 고정한다. 운영은 계속 dist 정적 파일이며 개발 서버를 노출하지 않는다.
최종 소스 고정 후 전체 Python compile/비-live pytest를 한 번 실행하고 동일 source의 main 반영에는 receipt를 재사용한다.

공식 근거: [age README/사용법](https://github.com/FiloSottile/age/blob/main/README.md),
[age v1.3.2](https://github.com/FiloSottile/age/releases/tag/v1.3.2),
[Vite Windows 경로 보안 수정](https://github.com/vitejs/vite/security/advisories/GHSA-fx2h-pf6j-xcff),
[esbuild Windows 개발 서버 보안 수정](https://github.com/evanw/esbuild/security/advisories/GHSA-g7r4-m6w7-qqqr).
