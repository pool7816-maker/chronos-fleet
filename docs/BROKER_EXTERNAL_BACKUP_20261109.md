# 증권사 외부 백업·알림 운영 준비

## 별도 Drive 백업

1. 관리자 권한에서 `broker_backup_setup.py storage`로 전용 저장소 계획을 확인한다. `--apply`는
   없는 `D:\chronos-data\broker-backup`에 보호된 작업·인증 경로를 만든다. 기존 저장소에 합류하지 않는다.
2. 검증한 rclone과 전용 Google desktop OAuth 파일을 사용한다. `setup_drive_credentials.py`의
   `--purpose broker-recovery` 및 전용 `drive-credentials` 경로에서 `prepare`, `login`, `finalize`를
   순서대로 검토한다. 로그인과 새 Drive 폴더 생성은 명시 실행이다. 기존 DB 백업의 폴더와 자격 증명
   경로가 겹치면 거부한다.
3. `broker_backup_setup.py config`에서 독립 seed·대조 설정·도구·공개키·Drive 설정 해시를 입력한다.
   계획 해시를 확인한 뒤 `--apply --expected-plan-sha256`으로 읽기 전용 작업 설정을 만든다.
   `broker_backup_worker.py --config <설정> --expected-config-sha256 <SHA>`는 로컬 사전 점검이다.
4. 승인된 운영 커밋의 `setup_broker_backup_task.ps1`은 설치 SHA와 설정 SHA로 등록 계획을 만든다.
   검토한 계획 SHA를 추가해 적용하면 기존 예약과 별도로 매일 **11:10 KST**에 제한된 LOCAL SERVICE로
   실행한다. 기존 작업이 있으면 등록을 중단한다. 이 계획을 적용하는 것과 기존 GitHub·Drive 인계 미러를
   동기화하는 것은 다른 범위다.

매번 보호된 현 수집·대조 포인터와 원본을 검증한다. 이전에 확인한 인벤토리와 같으면 건너뛰고,
바뀌면 전체 스냅샷을 암호화한다. 현재 방식의 전송 단위는 새 전체 스냅샷이다. 평문 임시 사본은 암호문
검증 후 정리하고, 이전 암호문과 확인서는 보존한다. 암호문과 최소 envelope 두 파일만 전송한다.
응답 유실 시 이전 Drive 확인서를 보존하며 다음 실행은 같은 암호문의 원격 ID·크기·MD5부터 확인한다.
`broker_recovery.py upload` 및 `download`는 독립 envelope·대상 설정 해시를 요구하고 기본은 로컬 검토다.
USB 복호화, 여러 회차의 파일 단위 증분 및 새 PC 권한 인계는 별도 실측 대상이다.

## 증권사 알림

`server_notifications.py --broker --config <기존 보호 알림 설정>`은 로컬 상태와 설정 결속 해시를
확인한다. 기존 보호 파일과 같은 디렉터리의 `broker-notifications.json`을 승인한 경우에만 사용한다.
형식은 `schema_version` 1, `enabled` true, `base_config_sha256`에 검토한 결속 해시다.
기존 개인 Telegram 연결을 활용하며 새 키를 발급하지 않는다. 운영 자료나 계좌 값 없이 고정 장애·복구
문구와 시각만 보낸다. 전송 대기·불명 상태는 별도 로컬 큐에 남기며 기존 Healthchecks 판정과 분리한다.
실제 첫 발송과 Drive 왕복 여부는 운영 확인서로 판단한다.
