@echo off
setlocal
cd /d "%~dp0"
set PYTHONPATH=%~dp0app;%~dp0engine
set V3_APP_PORT=8771
set V3_APP_HOST=0.0.0.0
rem Public deployment: landing page only, no online workbench/API.
set V3_PUBLIC_SITE=1
set V3_PAYWALL=1
set V3_COMMERCIAL_URL=
set V3_PURCHASE_URL=
set V3_WORKER_CONCURRENCY=2
set V3_WORKER_TIMEOUT=600
set V3_WORKER_DAEMON=1
set ZY_V3_OCR_PROFILE=v6
set ZY_V3_VISUAL_MODELS=1
set ZY_V3_PDF_FAST_VERIFY=1
set ZY_V3_VERIFY_OCR_MAX_PAGES=12
set ZY_V3_VISUAL_MAX_PAGES_LONG=2
set ZY_V3_LEGAL_STRICT=0
python app\server.py
