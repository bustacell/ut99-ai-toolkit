<#
.SYNOPSIS
  Record one live UTSoccer match with OBS (the Demo Director profile), from the pre-match flyover to full time.
.DESCRIPTION
  Starts OBS and the match (held at the first flyover frame with ?WaitGo=1), checks that OBS really captures the game,
  starts recording, releases the flyover with 'socgo' and records until the full-time card has been on screen for -TailSec seconds, and prints the path of the raw recording. The game owns the screen while this runs.
  Extra URL options (e.g. "?Gore=0?Home=GRN") go in -Options. No ?Class= (UT would save it into User.ini).
#>
param([string]$Map = 'SOC-Deck16Stadium', [int]$HalfSeconds = 45, [string]$Options = '', [int]$TailSec = 6,
      [string]$OutDir)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..\UTDirector.psm1') -Force
Import-Module (Join-Path $PSScriptRoot '..\OBSWebSocket.psm1') -Force
. (Join-Path $PSScriptRoot '..\DDConfig.ps1')
$sys = Join-Path $DDUT 'System'
$log = Join-Path $sys 'UnrealTournament.log'
if (-not $OutDir) { $OutDir = Join-Path $DDRoot 'output\soccer\raw' }
New-Item -ItemType Directory -Force $OutDir | Out-Null      # OBS silently refuses to record into a missing folder
$OutDir = (Resolve-Path $OutDir).Path

Enter-DDJob
if (Get-UTProcess) { Stop-UT; Start-Sleep 1 }
Start-OBSApp
Confirm-OBSCrashDialog
Connect-OBS -TimeoutSec 60 | Out-Null
for ($i = 0; $i -lt 30; $i++) { try { $rs = Invoke-OBS GetRecordStatus; break } catch { Start-Sleep 1 } }
if ($rs.outputActive) { Invoke-OBS StopRecord | Out-Null; Start-Sleep 2 }
Invoke-OBS SetRecordDirectory @{ recordDirectory = $OutDir.Replace('\', '/') } | Out-Null

Sync-UTBinding
$start = Get-Date
$p = Start-Process (Join-Path $sys 'UnrealTournament.exe') -WorkingDirectory $sys -PassThru `
    -ArgumentList "${Map}?Game=UTSoccer.SoccerGame?HalfSeconds=${HalfSeconds}?WaitGo=1${Options}", '-FORCELOGFLUSH'
Register-UTProcess $p
function Test-Log($pattern) {
    (Test-Path $log) -and (Get-Item -LiteralPath $log).LastWriteTime -ge $start -and
        (Select-String -LiteralPath $log -Pattern $pattern -Quiet)
}
$sw = [Diagnostics.Stopwatch]::StartNew()
while (-not (Test-Log 'UTSOCCER\|START')) {
    if ($sw.Elapsed.TotalSeconds -gt 60) { throw 'match did not start' }
    $p.Refresh()
    if ($p.HasExited) { throw 'UT exited during startup' }
    if ($p.MainWindowTitle -like '*Recovery Mode*') { [void](Invoke-UTRecoveryDialog $p) }
    Start-Sleep -Milliseconds 300
}
Send-UTCommand 'slomo 1' -SettleMs 200
# OBS hooks a freshly started game only after a few seconds: wait for a real picture, restart OBS once if needed
$luma = 0
for ($i = 0; $i -lt 10 -and $luma -lt 6; $i++) { $luma = Get-OBSSourceLuma; if ($luma -lt 6) { Start-Sleep 1 } }
if ($luma -lt 6) {
    Write-Warning 'OBS capture is black: restarting OBS'
    Restart-OBSApp
    Connect-OBS -TimeoutSec 60 | Out-Null
    Invoke-OBS SetRecordDirectory @{ recordDirectory = $OutDir.Replace('\', '/') } | Out-Null
    for ($i = 0; $i -lt 8 -and $luma -lt 6; $i++) { Start-Sleep 1; try { $luma = Get-OBSSourceLuma } catch {} }
}
if ($luma -lt 6) { Stop-UT -Force; throw "OBS capture is black (luma $([Math]::Round($luma, 1)))" }
Clear-OBSEvents
Invoke-OBS StartRecord | Out-Null
[void](Wait-OBSEvent RecordStateChanged { param($d) $d.outputState -eq 'OBS_WEBSOCKET_OUTPUT_STARTED' } 20)
Send-UTCommand 'socgo' -SettleMs 100      # the flyover was held at its first frame until now
Write-Host 'recording'
try {
    $max = $HalfSeconds * 2 + 240
    while (-not (Test-Log 'UTSOCCER\|FULLTIME')) {
        if ($sw.Elapsed.TotalSeconds -gt $max) { throw "no full time after $max s" }
        $p.Refresh()
        if ($p.HasExited) { throw 'UT closed during the match' }
        Start-Sleep 1
    }
    Start-Sleep $TailSec
} finally {
    $stop = Invoke-OBS StopRecord
    [void](Wait-OBSEvent RecordStateChanged { param($d) $d.outputState -eq 'OBS_WEBSOCKET_OUTPUT_STOPPED' } 30)
    Stop-UT -Force
}
Select-String -LiteralPath $log -Pattern 'UTSOCCER\|(GOAL|FULLTIME)' | ForEach-Object Line
$stop.outputPath
