# Run on each clean Windows test machine with the extracted ZIP or portable EXE.
param([Parameter(Mandatory)][string]$Exe, [switch]$RequireSignature)
$ErrorActionPreference = 'Stop'
$path = (Resolve-Path -LiteralPath $Exe).Path
$os = Get-CimInstance Win32_OperatingSystem
$signature = Get-AuthenticodeSignature -FilePath $path
if ($RequireSignature -and ($signature.Status -ne 'Valid' -or !$signature.TimeStamperCertificate)) {
    throw 'A trusted, timestamped signature is required.'
}
$work = New-Item -ItemType Directory -Path (Join-Path $HOME "Smart Manager QA $([guid]::NewGuid())")
$state = New-Item -ItemType Directory -Path (Join-Path $env:TEMP "SM-QA-$([guid]::NewGuid())")
$old = $env:SMART_MANAGER_HOME
try {
    $env:SMART_MANAGER_HOME = $state.FullName
    'hello' | Set-Content (Join-Path $work.FullName 'hello.txt') -Encoding ascii
    $p = Start-Process -FilePath $path -ArgumentList ('--self-check --sandbox "' + $work.FullName + '"') -PassThru -WindowStyle Hidden
    if (!$p.WaitForExit(180000)) { throw 'Self-check timed out.' }
    $log = Get-Content (Join-Path $state.FullName 'smartmanager.log') -Raw
    if ($p.ExitCode -ne 0 -or $log -notmatch 'SELF-CHECK PASSED') { throw 'Self-check failed.' }
    [pscustomobject]@{OS=$os.Caption; Build=$os.BuildNumber; SHA256=(Get-FileHash $path).Hash; Signature=$signature.Status.ToString(); SelfCheck='Passed'} | ConvertTo-Json
} finally {
    $env:SMART_MANAGER_HOME = $old
    foreach ($folder in @($state,$work)) {
        if ($folder.Name -match '^(Smart Manager QA |SM-QA-)[a-f0-9-]{36}$' -and
            $folder.Parent.FullName -in @($HOME, (Resolve-Path $env:TEMP).Path)) {
            Remove-Item -LiteralPath $folder.FullName -Recurse -Force
        }
    }
}
