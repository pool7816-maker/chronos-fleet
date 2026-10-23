# 실제 자료 복구 준비와 내용에 결속한 복구 묶음

2026-10-23. `31fd2bf`의 GitHub·Drive 승인 동기화는 완료됐고 시작 검사도 MATCH였다.
전날 개인 운영 기록에는 새 전용 텔레그램 봇 인증·본인 대화 결속·승인된 시험 1회와
삼성폰 메시지/푸시 수신 사용자 확인이 있다. 완료한 연결 시험을 다시 요구하지 않는다.
정기 발송은 disabled, 예약/외부 전원 꺼짐 감시는 미연결이다. 새 PC에서는 개인 인증을 별도 확인한다.

## 복구 역할과 실제 저장 위치

`recovery_kit.py`의 새 config schema 2는 기존 7역할을 유지하면서
`database_roles=["ORIGINAL_TEXT"]`를 명시할 수 있다. 이 역할은 검증한 DB 백업의
실제 `external_intelligence` 테이블과 `raw_text` 열, 전체 typed table inventory에 결속된다.
다른 역할·중복 코드·없는 테이블/열·view는 거절한다. 실제 저장된 행이 0개면 0개로 보존한다.
파일 역할과 DB 역할의 합집합이 7역할을 모두 충족해야 한다. 별도 원문 파일이 있으면
DB 역할과 함께 ORIGINAL_TEXT 파일도 선택할 수 있다. 형식을 맞추기 위한 빈 원문 폴더를 만들지 않는다.

이 증거는 **선택 DB 안의 보관 범위**다. 모든 외부 원문의 존재·진위·발행 시각,
모든 ZIP의 수집 완전성을 인증하지 않는다. 일반 파일로 SQLite를 복사하는 금지는 유지한다.
과거 이관 DB/다른 SQLite는 별도 일관 백업·복구 계약으로 보존해야 한다.

## 검토 내용 고정

schema 2 plan SHA는 설정뿐 아니라 DB manifest의 실제 bytes SHA, DB SHA,
DB 역할의 테이블 inventory, 각 선택 자산의 파일/빈 폴더/길이/SHA와 원본 경로 fingerprint를 포함한다.
같은 경로의 내용만 바뀌어도 예전 plan SHA로 묶음 생성을 시작하지 않는다.
복사 전후의 변경 검사도 유지한다. 시간/원본이 바뀌면 새 plan을 검토하고 옛 증거는 보존한다.

새 `chronos.private_recovery_kit.v2`는 이 review를 담는다. 검증/새 폴더 복원 시 실제 사본의
자산 root/역할/내용과 DB 백업을 review에 다시 대조한다. review SHA만 다시 계산하거나
manifest inventory만 현재 파일로 바꿔 거짓 역할/내용을 통과시키지 못한다.
SHA는 훼손 검출이며 서명이 아니다. 별도로 보관·선택한 kit manifest SHA가 계속 필요하다.

기존 config schema 1의 plan SHA와 `chronos.private_recovery_kit.v1` 생성/검증·복원 형식은 유지한다.
과거 ZIP·capsule·kit의 hash나 manifest를 새 형식으로 덮어쓰지 않는다. 새 리허설은 schema 2를 사용한다.

## 개인 자료 발견과 리허설 경계

Drive와 로컬의 실제 자료 선택·크기/hash·개인 설정은 Git 제외
`logs/recovery_rehearsal/`의 개인 운영 증거를 따른다. 계정·봇 token/chat ID·인증 본문은 정본 문서에 넣지 않는다.
Google Drive 스킬의 검색/폴더/metadata로 관련 원본을 식별하고 기존 폴더·공유·과거 파일을 바꾸지 않는다.
연구 폴더 밖의 방법론 참고본·경제 지식·내보내기/이관 archive와 Google native 자료는 각각 구분한다.
시험용 작은 DB가 있는 과거 cloud 검증 폴더를 최신 운영 복구본으로 승격하지 않는다.
Google native 문서의 shortcut/metadata는 실제 내용 백업이 아니다. 별도 export가 없으면 미포함으로 표시한다.

운영 DB를 사용하는 새 snapshot은 기존 `server_backup`의 mode=ro/query_only·같은 읽기 transaction과
SQLite backup/전체 inventory 검증을 쓴다. 원본을 raw copy하거나 쓰기/DDL/수집하지 않는다.
선택 파일과 복구 사본은 새 로컬 보호 폴더에만 만든다. 설정·인증은 opaque 복원하며 설치하지 않는다.
운영 경로 변경·원본 retirement·v12/13·예약 교체·writer·정기 알림·서버 재시작은 별도 검토 대상이다.
실제 수행된 단계와 미수행 단계, 파일/로컬 restore와 새 PC 운영 복구는 개인 receipt에서 구분한다.

로컬 kit는 암호화/클라우드 외부 보관 기능이 아니다. 인증 포함 kit를 일반 Drive에 업로드하지 않는다.
별도 암호화·키 분리·외부 보존, 무인/재부팅·삼성 실제 기록, 손실 5분/복구 1시간 실측은 후속이다.
기존 자동 주문 OFF·생산 세대/shadow·전략/전술/UNSET·이관 SQL과 금융 기록 권한은 유지한다.

## 검증 재사용

기존 v1 회귀와 새 DB 원문/파일 선택·내용 변경·잘못된 역할·복원 변조는 격리된 합성 DB/파일에서 시험한다.
관련 시험 후 소스/문서를 고정하고 전체 compile + 비 live_api pytest를 한 번 실행한다.
main fast-forward 뒤에는 같은 전체 시험을 반복하지 않고 source receipt 결속을 확인한다.
실제 운영 자료 확인·로컬 복원 증거는 개발 시험 receipt와 구분한다.
