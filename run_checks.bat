@echo off
rem Day 8-9 checks. Runs no Git commands. Does not include the F8 kill test.
setlocal
set EVAL_NO_GIT=1

echo === Python unit tests
cd /d "%~dp0client" || goto :fail
venv\Scripts\python -m pytest tests\unit -q || goto :fail

echo === Backend tests
cd /d "%~dp0backend" || goto :fail
call npm test || goto :fail

echo.
echo Next step WIPES and re-ingests the eval namespace only (eval-c13-baseline).
echo It makes paid OpenAI embedding calls. Press Ctrl+C to stop here.
pause
cd /d "%~dp0client" || goto :fail
venv\Scripts\python -m eval.ingest_corpus --reset || goto :fail

echo === Retrieval eval
venv\Scripts\python -m eval.run_retrieval --runs 1 --tag day9-layout || goto :fail

echo === ALL STEPS FINISHED
exit /b 0

:fail
echo === FAILED, see the output above
exit /b 1
