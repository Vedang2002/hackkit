@echo off
rem Windows replacement for the Makefile.  Usage:  kit setup | kit dev | kit check | kit live | kit timeline <args>
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set PY=.venv\Scripts\python.exe

if "%1"=="setup" goto setup
if "%1"=="dev" goto dev
if "%1"=="check" goto check
if "%1"=="live" goto live
if "%1"=="timeline" goto timeline
echo Usage: kit setup ^| dev ^| check ^| live ^| timeline --start "YYYY-MM-DD HH:MM" --end "YYYY-MM-DD HH:MM" --pitch 3
exit /b 1

:setup
if not exist %PY% (
  py -3 -m venv .venv 2>nul || python -m venv .venv
)
%PY% -m pip install --upgrade pip -q
%PY% -m pip install -r requirements.txt || exit /b 1
if not exist .env copy .env.example .env >nul && echo Created .env - put your API key in it.
echo Setup done.
exit /b 0

:dev
%PY% -m uvicorn app.main:app --reload --port 8000
exit /b %errorlevel%

:check
%PY% -m compileall -q app || exit /b 1
%PY% scripts\smoke.py || exit /b 1
%PY% scripts\test_pipeline.py
exit /b %errorlevel%

:live
%PY% scripts\live_test.py %2
exit /b %errorlevel%

:timeline
shift
%PY% scripts\timeline.py %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %errorlevel%
