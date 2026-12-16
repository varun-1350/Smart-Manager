# Measures the packaged app.   scripts\measure.ps1
# Use the NORMAL build (not -DebugConsole): a console build would skew the startup time.
param([string]$Exe = "dist\SmartManager\SmartManager.exe",
      [string]$Sandbox = "", [int]$IdleSeconds = 20)
$ErrorActionPreference = "Stop"
if (-not $Sandbox) {
    $Sandbox = Join-Path $HOME ("SmartManagerProfile-" + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $Sandbox | Out-Null
    Write-Host "Test folder: $Sandbox"
}
$Sandbox = (Resolve-Path -LiteralPath $Sandbox).Path
$env:SMART_MANAGER_HOME = (New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("SmartManagerData-" + [guid]::NewGuid()))).FullName
$exePath = (Resolve-Path $Exe).Path
if (Get-Process SmartManager -ErrorAction SilentlyContinue) { throw "Close Smart Manager first." }

function Get-Tree($rootId) {
    $all = Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId
    $ids = @($rootId); $queue = @($rootId)
    while ($queue.Count -gt 0) {
        $next = @()
        foreach ($id in $queue) {
            $next += $all | Where-Object { $_.ParentProcessId -eq $id } | ForEach-Object { $_.ProcessId }
        }
        $next = @($next | Where-Object { $ids -notcontains $_ })
        $ids += $next
        $queue = $next
    }
    return $ids
}

function Show-Snapshot($label, $rootId) {
    $procs = @(Get-Process -Id (Get-Tree $rootId) -ErrorAction SilentlyContinue)
    $ram = ($procs | Measure-Object WorkingSet64 -Sum).Sum
    $commit = ($procs | Measure-Object PrivateMemorySize64 -Sum).Sum
    $peak = ($procs | Measure-Object PeakWorkingSet64 -Sum).Sum
    Write-Host "`n--- $label ---" -ForegroundColor Cyan
    "{0} processes | RAM in use {1} MB | committed {2} MB | peak RAM {3} MB" -f `
        $procs.Count, [math]::Round($ram / 1MB), [math]::Round($commit / 1MB), [math]::Round($peak / 1MB)
    $procs | Sort-Object WorkingSet64 -Descending |
        Select-Object Name, Id, @{n = "RAM MB"; e = { [math]::Round($_.WorkingSet64 / 1MB) } } | Format-Table | Out-String | Write-Host
}

$size = (Get-ChildItem (Split-Path $exePath) -Recurse -File | Measure-Object Length -Sum).Sum
"App folder size: {0} MB" -f [math]::Round($size / 1MB)

$sw = [Diagnostics.Stopwatch]::StartNew()
$p = Start-Process $exePath -ArgumentList "--sandbox", ('"' + $Sandbox + '"') -PassThru
do { Start-Sleep -Milliseconds 100; $p.Refresh() } until ($p.MainWindowHandle -ne 0 -or $p.HasExited -or $sw.Elapsed.TotalSeconds -gt 60)
if ($p.HasExited) { throw "The app exited during start (exit code $($p.ExitCode))." }
"Window appeared after {0:N1} s (the page may need a moment more)" -f $sw.Elapsed.TotalSeconds

Start-Sleep -Seconds $IdleSeconds
Show-Snapshot "idle" $p.Id

$ids = Get-Tree $p.Id
$outside = @(Get-NetTCPConnection -OwningProcess $ids -ErrorAction SilentlyContinue |
    Where-Object { $_.RemoteAddress -notin "127.0.0.1", "::1", "0.0.0.0", "::" })
if ($outside.Count -eq 0) { "Network: only loopback connections." }
else {
    "Network: connections beyond this PC (the browser engine may make its own):"
    $outside | Select-Object OwningProcess, RemoteAddress, RemotePort, State | Format-Table | Out-String | Write-Host
}

Read-Host "`nIn the window run 4-5 requests (list, find, create, edit, delete), then press Enter here"
Show-Snapshot "after use" $p.Id

$null = $p.CloseMainWindow()
Start-Sleep -Seconds 10
$left = @(Get-Process -Id $ids -ErrorAction SilentlyContinue)
if ($left.Count -eq 0) { "Closed cleanly: no processes left." }
else {
    "STILL RUNNING after closing the window:"
    $left | Select-Object Name, Id | Format-Table | Out-String | Write-Host
}