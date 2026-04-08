@echo off
cd /d D:\chronos-fleet
call venv\Scripts\activate.bat
python -X utf8 collect_all.py > nul 2>&1
echo %date% %time% 수집 완료 >> logs\collect_log.txt