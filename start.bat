@echo off
setlocal
cd /d "%~dp0"
set PYTHONPATH=%~dp0app;%~dp0engine
set V3_APP_PORT=8771
set V3_APP_HOST=127.0.0.1
set V3_WORKER_CONCURRENCY=2
set V3_WORKER_TIMEOUT=600
set V3_WORKER_DAEMON=1
rem Paid launch gate. Set to 0 only for internal testing.
set V3_PAYWALL=1
rem Leave empty until the overseas commercial service is ready.
rem Local mock: set V3_COMMERCIAL_URL=http://127.0.0.1:8787
set V3_COMMERCIAL_URL=
set V3_PURCHASE_URL=
set ZY_V3_OCR_PROFILE=v6
set ZY_V3_VISUAL_MODELS=1
set ZY_V3_PDF_FAST_VERIFY=1
set ZY_V3_PDF_FAST_BLACK_MIN=0.93
set ZY_V3_VERIFY_OCR_MAX_PAGES=12
set ZY_V3_VISUAL_MAX_PAGES_LONG=2
set ZY_V3_LEGAL_STRICT=0
python app\server.py
