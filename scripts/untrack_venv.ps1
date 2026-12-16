# Preview by default. -Apply stages only the removal of .venv from the Git index.
param([switch]$Apply)
$ErrorActionPreference = "Stop"
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $root = git rev-parse --show-toplevel
    if ($LASTEXITCODE -ne 0 -or (Resolve-Path -LiteralPath $root).Path -ne (Get-Location).Path) {
        throw "Expected the Smart Manager repository root."
    }
    git check-ignore --no-index --quiet -- .venv/Scripts/python.exe
    if ($LASTEXITCODE -ne 0) { throw "Add .venv/ to .gitignore before continuing." }
    $count = (git ls-files -- .venv/ | Measure-Object).Count
    Write-Host "$count tracked environment files. Local files will remain on disk."
    if ($Apply -and $count) {
        git diff --cached --quiet -- .venv/
        if ($LASTEXITCODE -ne 0) { throw "Review existing staged .venv changes first." }
        git rm --quiet --cached -r -- .venv/
        if ($LASTEXITCODE -ne 0) { throw "Git could not untrack .venv." }
    }
} finally {
    Pop-Location
}
