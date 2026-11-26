# Builds the packaged app.   scripts\build.ps1            (tests, then package, then self-check)
#                            scripts\build.ps1 -DebugConsole   (a console build, to see errors)
#                            scripts\build.ps1 -SkipTests
param([switch]$SkipTests, [switch]$DebugConsole)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)" } }

Step "Checking tools"
python --version; Check "python"
node --version; Check "node"
python -m PyInstaller --version; Check "PyInstaller (pip install pyinstaller)"

if (-not $SkipTests) {
    Step "Backend tests"
    python -m pytest backend\tests -q; Check "backend tests"
    Step "Frontend tests"
    Push-Location frontend
    npm test
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { throw "frontend tests failed" }
}

Step "Model"
if (-not (Test-Path backend\nlp\models\intent_model.joblib)) {
    python -m backend.nlp.training.generate_data; Check "generate_data"
    python -m backend.nlp.training.train; Check "train"
} else {
    Write-Host "using the existing trained model"
}

Step "Interface"
Push-Location frontend
npm ci
$code = $LASTEXITCODE
if ($code -eq 0) { npm run build; $code = $LASTEXITCODE }
Pop-Location
if ($code -ne 0) { throw "interface build failed" }

Step "Packaging"
if ($DebugConsole) { $env:SM_DEBUG = "1" } else { Remove-Item Env:SM_DEBUG -ErrorAction SilentlyContinue }
python -m PyInstaller smart_manager.spec --noconfirm --clean; Check "PyInstaller"

Step "Self-check of the packaged app"
python scripts\smoke_test.py dist\SmartManager\SmartManager.exe; Check "self-check"

Step "Zip and checksum"
$version = if (Test-Path VERSION) { (Get-Content VERSION -Raw).Trim() } else { "dev" }
$suffix = if ($DebugConsole) { "-debug" } else { "" }
$zip = "dist\SmartManager-$version$suffix.zip"
python scripts\make_zip.py dist\SmartManager $zip; Check "zip"
Write-Host "`nDone: $zip"
Write-Host ("SHA-256: " + (Get-Content "$zip.sha256"))
if ($DebugConsole) { Write-Host "This is a console build for diagnosing problems. Don't share it." -ForegroundColor Yellow }