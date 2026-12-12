<#
.SYNOPSIS
  Screenshots of a soccer map from fixed cameras, taken in a live UTSoccer match (no demo needed).
.DESCRIPTION
  Starts the map with the soccer game type, waits for kick-off, hides the HUD and takes one screenshot per entry of
  the JSON list [{ "name": "...", "p": [x,y,z], "at": [x,y,z], "fov": 90 }, ...] through the spectator's photo
  mode ("soccam"). Prints "<name>`t<screenshot path>" per shot. The game owns the screen while this runs.
  -Hud keeps the broadcast HUD on; -WaitSec waits longer before the first shot (players spread out).
#>
param([Parameter(Mandatory)][string]$Map, [Parameter(Mandatory)][string]$Shots, [switch]$Hud, [int]$WaitSec = 6)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..\UTDirector.psm1') -Force
. (Join-Path $PSScriptRoot '..\DDConfig.ps1')
$sys = Join-Path $DDUT 'System'
$log = Join-Path $sys 'UnrealTournament.log'
$shotDir = Join-Path $sys 'Screenshots'
$list = Get-Content -LiteralPath $Shots -Raw | ConvertFrom-Json
if (Get-UTProcess) { Stop-UT; Start-Sleep 1 }
Sync-UTBinding
$start = Get-Date
# No ?Class= in the URL: UT would save it as the default player class in User.ini. SoccerGame.Login spawns the
# broadcast spectator anyway.
$p = Start-Process (Join-Path $sys 'UnrealTournament.exe') -WorkingDirectory $sys -PassThru `
    -ArgumentList "${Map}?Game=UTSoccer.SoccerGame?Intro=0?Replays=0?HalfSeconds=600", '-FORCELOGFLUSH'
Register-UTProcess $p
$sw = [Diagnostics.Stopwatch]::StartNew()
while ($true) {
    if ($sw.Elapsed.TotalSeconds -gt 60) { throw 'map did not load' }
    $p.Refresh()
    if ($p.HasExited) { throw 'UT exited during startup' }
    if ($p.MainWindowTitle -like '*Recovery Mode*') { [void](Invoke-UTRecoveryDialog $p); Start-Sleep 2; continue }
    if ((Test-Path $log) -and (Get-Item -LiteralPath $log).LastWriteTime -ge $start -and
        (Select-String -LiteralPath $log -Pattern 'UTSOCCER\|START' -Quiet)) { break }
    Start-Sleep 1
}
Start-Sleep 2
Send-UTCommand 'slomo 1' -SettleMs 300
if (-not $Hud) { Send-UTCommand 'togglehud' -SettleMs 300 }
Start-Sleep $WaitSec
$before = @(Get-ChildItem $shotDir -Filter 'Shot*' -ErrorAction SilentlyContinue | ForEach-Object Name)
$names = @()
foreach ($s in $list) {
    $fov = if ($s.fov) { $s.fov } else { 90 }
    $cmd = [string]::Format([Globalization.CultureInfo]::InvariantCulture, 'soccam {0} {1} {2} {3} {4} {5} {6}',
        [object[]]($s.p + $s.at + $fov))
    Send-UTCommand $cmd -SettleMs 900
    Send-UTCommand 'shot' -SettleMs 900
    $names += $s.name
}
Stop-UT
$new = @(Get-ChildItem $shotDir -Filter 'Shot*' | Where-Object { $before -notcontains $_.Name } | Sort-Object Name)
for ($i = 0; $i -lt $new.Count; $i++) { "{0}`t{1}" -f $names[$i], $new[$i].FullName }
