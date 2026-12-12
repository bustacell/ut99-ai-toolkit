<#
.SYNOPSIS
  Launch a live 11v11 UTSoccer match (default SOC-Deck16Stadium), capture broadcast screenshots,
  and report match telemetry (goals, shots, saves, possession) from UnrealTournament.log.
.NOTES
  UT owns the screen briefly while this runs. Forces slomo 1 to avoid saved scan speeds.
#>
param(
    [string]$Map = 'SOC-Deck16Stadium',
    [int]$HalfSeconds = 25,
    [string]$HomeClub = '',
    [string]$AwayClub = '',
    [switch]$Penalties,
    [switch]$TestShootout,
    [switch]$NoGore,
    [switch]$Record
)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..\UTDirector.psm1') -Force
. (Join-Path $PSScriptRoot '..\DDConfig.ps1')
$sys = Join-Path $DDUT 'System'
if (Get-UTProcess) { Stop-UT; Start-Sleep 1 }
Remove-Item -LiteralPath (Join-Path $sys 'Running.ini') -Force -ErrorAction SilentlyContinue
Sync-UTBinding

$log = Join-Path $sys 'UnrealTournament.log'
$shotBefore = Get-Date
$url = "${Map}?Game=UTSoccer.SoccerGame?HalfSeconds=${HalfSeconds}"
if ($HomeClub) { $url += "?Home=$HomeClub" }
if ($AwayClub) { $url += "?Away=$AwayClub" }
if ($Penalties) { $url += "?Penalties=1" }
if ($TestShootout) { $url += "?TestShootout=1" }
if ($NoGore) { $url += "?Gore=0" }
$p = Start-Process (Join-Path $sys 'UnrealTournament.exe') -ArgumentList $url, '-FORCELOGFLUSH' -WorkingDirectory $sys -PassThru
Register-UTProcess $p

$sw = [Diagnostics.Stopwatch]::StartNew()
while ($sw.Elapsed.TotalSeconds -lt 60) {
    $p.Refresh()
    if ($p.HasExited) { throw 'UT exited during startup' }
    if ($p.MainWindowTitle -like '*Recovery Mode*') { [void](Invoke-UTRecoveryDialog $p); Start-Sleep 2; continue }
    if ((Test-Path $log) -and (Select-String -LiteralPath $log -Pattern "UTSOCCER\|START" -Quiet)) { break }
    Start-Sleep 1
}
Start-Sleep 2
Send-UTCommand 'slomo 1' -SettleMs 300

if ($Record) {
    $recDir = Join-Path $DDRoot 'recordings\soccer'
    New-Item -ItemType Directory -Force $recDir | Out-Null
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $demo = Join-Path (Resolve-Path $recDir).Path "$Map-$stamp.dem"
    Send-UTCommand ("demorec " + ((Get-UTRelativePath $sys $demo) -replace '\.dem$', '')) -SettleMs 500
}

# Shot 1: Pre-Match Stadium Flyover & Starting XI Lineups!
Start-Sleep 2
Send-UTCommand 'shot' -SettleMs 800

# Shot 2: Live TV Broadcast action (after flyover & kickoff)
Start-Sleep 9
Send-UTCommand 'shot' -SettleMs 800

$deadline = [Diagnostics.Stopwatch]::StartNew()
$maxWait = $HalfSeconds * 2 + 95
$capturedReplay = $false
$capturedShootout = $false
while ($deadline.Elapsed.TotalSeconds -lt $maxWait) {
    $p.Refresh()
    if ($p.HasExited) { break }
    if (-not $capturedReplay -and (Select-String -LiteralPath $log -Pattern 'UTSOCCER\|REPLAY_START' -Quiet)) {
        Start-Sleep 2
        Send-UTCommand 'shot' -SettleMs 800
        $capturedReplay = $true
    }
    if (-not $capturedShootout -and (Select-String -LiteralPath $log -Pattern 'UTSOCCER\|SHOOTOUT_KICK' -Quiet)) {
        Start-Sleep 2
        Send-UTCommand 'shot' -SettleMs 800
        $capturedShootout = $true
    }
    if (Select-String -LiteralPath $log -Pattern 'UTSOCCER\|FULLTIME' -Quiet) {
        Start-Sleep 1
        Send-UTCommand 'shot' -SettleMs 1200
        break
    }
    Start-Sleep 1
}

if ($Record) { Send-UTCommand 'stopdemo' -SettleMs 1200; "Demo: $demo" }
Stop-UT

'--- UTSOCCER TELEMETRY ---'
Select-String -LiteralPath $log -Pattern 'UTSOCCER\|' | ForEach-Object Line
'--- ERRORS / WARNINGS ---'
$errs = Select-String -LiteralPath $log -Pattern 'Critical|Accessed None|ScriptWarning|Error:' | Select-Object -Last 25
if ($errs) { $errs | ForEach-Object Line } else { '(none)' }
'--- SCREENSHOTS ---'
Get-ChildItem (Join-Path $sys 'Screenshots') -Filter 'Shot*' |
    Where-Object LastWriteTime -gt $shotBefore |
    Sort-Object LastWriteTime |
    ForEach-Object FullName
