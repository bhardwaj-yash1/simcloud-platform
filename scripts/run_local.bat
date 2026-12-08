@echo off
setlocal
cd /d "%~dp0\.."

echo [1/2] Building React Operator Console...
pushd frontend
if not exist node_modules call npm install
call npm run build
popd

echo [2/2] Starting SimCloud API + Worker Pool on http://127.0.0.1:8000 ...
pushd backend
if exist .venv\Scripts\python.exe (
    .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
) else (
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
)
popd
