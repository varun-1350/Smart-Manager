# Builds the packaged app.   scripts\build.ps1            (tests, then package, then self-check)
#                            scripts\build.ps1 -DebugConsole   (a console build, to see errors)
#                            scripts\build.ps1 -SkipTests
param([switch]$SkipTests, [switch]$DebugConsole, [switch]$Portable,
      [string]$SigningThumbprint, [string]$TimestampServer, [switch]$PublicRelease)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)" } }

$version = (Get-Content VERSION -Raw).Trim()
if ($version -notmatch '^\d+\.\d+\.\d+(-[a-zA-Z0-9.-]+)?$') { throw "Invalid VERSION" }
if ($PublicRelease -and ($SkipTests -or $DebugConsole -or !$SigningThumbprint)) {
    throw "Public builds require tests, release mode and a signing certificate."
}
if ($SigningThumbprint) {
    $cert = Get-ChildItem Cert:\CurrentUser\My,Cert:\LocalMachine\My -CodeSigningCert |
        Where-Object { $_.Thumbprint -eq $SigningThumbprint -and $_.HasPrivateKey } | Select-Object -First 1
    if (!$cert -or $TimestampServer -notmatch '^https?://') { throw "Supply a code signing certificate and timestamp server." }
}

Step "Checking tools"
python --version; Check "python"
node --version; Check "node"
python -m PyInstaller --version; Check "PyInstaller (pip install pyinstaller)"

Step "Frontend dependencies"
Push-Location frontend
try { npm ci; Check "frontend dependencies" } finally { Pop-Location }

if (-not $SkipTests) {
    Step "Backend and packaging tests"
    python -m pytest -q; Check "backend and packaging tests"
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
npm run build
$code = $LASTEXITCODE
Pop-Location
if ($code -ne 0) { throw "interface build failed" }

Step "Packaging"
if ($DebugConsole) { $env:SM_DEBUG = "1" } else { Remove-Item Env:SM_DEBUG -ErrorAction SilentlyContinue }
$env:SM_PORTABLE = if ($Portable) { "1" } else { "0" }
python -m PyInstaller smart_manager.spec --noconfirm --clean; Check "PyInstaller"
Copy-Item LICENSE,THIRD_PARTY_NOTICES.txt -Destination dist\SmartManager
$executables = @("dist\SmartManager\SmartManager.exe")
if ($Portable) { $executables += "dist\SmartManager-Portable.exe" }
foreach ($exe in $executables) {
    if ($SigningThumbprint) {
        $signed = Set-AuthenticodeSignature -FilePath $exe -Certificate $cert -HashAlgorithm SHA256 -TimestampServer $TimestampServer
        $check = Get-AuthenticodeSignature -FilePath $exe
        if ($signed.Status -ne 'Valid' -or $check.Status -ne 'Valid' -or !$check.TimeStamperCertificate) {
            throw "Signature or timestamp verification failed for $exe"
        }
    }
}
if (!$SigningThumbprint) { Write-Warning "Unsigned local test build." }

Step "Self-check of the packaged app"
python scripts\smoke_test.py dist\SmartManager\SmartManager.exe; Check "self-check"

if ($Portable) {
    python scripts\smoke_test.py dist\SmartManager-Portable.exe; Check "portable self-check"
}
Step "Zip and checksum"
$suffix = if ($DebugConsole) { "-debug" } else { "" }
$zip = "dist\SmartManager-$version$suffix.zip"
python scripts\make_zip.py dist\SmartManager $zip; Check "zip"
if ($Portable) {
    $name = "SmartManager-$version$suffix-Portable.exe"
    Copy-Item dist\SmartManager-Portable.exe "dist\$name"
    (Get-FileHash "dist\$name").Hash.ToLower() + "  $name" | Set-Content "dist\$name.sha256" -Encoding ascii
    Copy-Item LICENSE,THIRD_PARTY_NOTICES.txt,'Run Smart Manager.bat' -Destination dist
}
Write-Host "`nDone: $zip"
Write-Host ("SHA-256: " + (Get-Content "$zip.sha256"))
if ($DebugConsole) { Write-Host "This is a console build for diagnosing problems. Don't share it." -ForegroundColor Yellow }
