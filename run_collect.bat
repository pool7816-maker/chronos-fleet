@echo off
setlocal
rem ── 배치 파일이 있는 폴더로 이동 (노트북 C:\ / 데스크탑 D:\ 어디서나 동작) ──
cd /d "%~dp0"

if not exist logs mkdir logs

if exist venv\Scripts\activate.bat (
    call venv\Scripts\activate.bat
)

rem ── stdout/stderr 를 로그에 함께 기록 (실패 원인 추적용) ──
python -X utf8 collect_all.py >> logs\collect_log.txt 2>&1
echo %date% %time% 수집 완료 (exit=%errorlevel%) >> logs\collect_log.txt
