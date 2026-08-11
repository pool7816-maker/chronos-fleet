@echo off
setlocal
rem ── 배치 파일이 있는 폴더로 이동 (노트북 C:\ / 데스크탑 D:\ 어디서나 동작) ──
cd /d "%~dp0"

if not exist logs mkdir logs

set "CHRONOS_PYTHON=%~dp0venv\Scripts\python.exe"

if not exist "%CHRONOS_PYTHON%" (
    "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0write_collect_runtime_failure.ps1" -Source scheduler -Message "지정 Python 실행 파일 없음: %CHRONOS_PYTHON%"
    echo %date% %time% 수집 시작 실패: 지정 Python 없음 >> logs\collect_log.txt
    exit /b 9009
)

rem ── activate.bat/PATH를 신뢰하지 않고 검증된 venv 인터프리터를 직접 사용 ──
rem ── stdlib 런처가 collect_all import 전부터 최신 시도 상태를 원자 기록 ──
"%CHRONOS_PYTHON%" -X utf8 collect_runtime.py --source scheduler >> logs\collect_log.txt 2>&1
rem ── G: Python exit code 보존 → 작업 스케줄러가 critical 실패를 '실패'로 기록 ──
set RC=%errorlevel%
echo %date% %time% 수집 종료 (exit=%RC%) >> logs\collect_log.txt
exit /b %RC%
