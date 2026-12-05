$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "==> 1. Running Python security & unit tests..."
$env:PYTHONPATH = "$Root\src"
& "$Root\.venv\Scripts\python.exe" -m pytest tests -m "not voice" -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> 2. Building frozen Python sidecar (jw-core)..."
& "$Root\.venv\Scripts\pyinstaller.exe" --noconfirm --clean --distpath "$Root\app\src-tauri\binaries" "$Root\packaging\jw-core.spec"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> 3. Smoke-checking frozen jw-core --self-check..."
& "$Root\app\src-tauri\binaries\jw-core-x86_64-pc-windows-msvc.exe" --self-check
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> 4. Running React Vitest & production build..."
Set-Location "$Root\app"
npm run test
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "==> 5. Building Tauri v2 NSIS installer..."
npm run tauri build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "BUILD_PIPELINE_OK"
