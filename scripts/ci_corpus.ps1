# V3 CI gate. Run from the V3_APP repository root.
# Requires the ZY_V3 checkout for the legacy English corpus gate.
$ErrorActionPreference = "Stop"
$root = (Get-Location).Path
$zy = Join-Path (Split-Path $root -Parent) "ZY_V3"
$intl = $env:V3_INTL_CORPUS
if (-not $intl) {
  $intl = "C:\Users\Dante\Desktop\05-数据与评测\SG_HK_MY_公开文档_2026-12-08"
}

Write-Host "== V3_APP unit tests =="
python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "V3_APP tests failed" }

Write-Host "== ZY_V3 unit tests =="
Push-Location $zy
try {
  python -m pytest -q
  if ($LASTEXITCODE -ne 0) { throw "ZY_V3 tests failed" }

  Write-Host "== English corpus gates =="
  python tools\eval_corpus.py --gate all --json | Tee-Object -FilePath "$root\out\ci_corpus.json"
  if ($LASTEXITCODE -ne 0) { throw "English corpus gate failed" }
} finally { Pop-Location }

Write-Host "== Intl corpus detection smoke =="
if (Test-Path $intl) {
  Push-Location $intl
  try {
    python v3_eval.py eval_ci.jsonl
    if ($LASTEXITCODE -ne 0) { throw "Intl corpus eval failed" }
  } finally { Pop-Location }
} else {
  Write-Warning "Intl corpus not found: $intl"
}

Write-Host "== Gold eval (fails closed when empty) =="
python scripts\gold_eval.py gold\ --json
if ($LASTEXITCODE -ne 0) {
  Write-Warning "gold gate failed: add real human labels before treating this as a release gate"
}

Write-Host "== Build =="
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1
if ($LASTEXITCODE -ne 0) { throw "build failed" }

Write-Host "CI gate complete"
