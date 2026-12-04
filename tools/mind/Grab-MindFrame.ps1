<#
.SYNOPSIS
  Grab one still frame of a demo at an exact demo time with a DDCam view and optional belief ghosts, plus the camera
  pose of that frame (for tools\mind\mind_overlay.py). The game owns the screen while this runs.
.DESCRIPTION
  Seeks to T - Lead, crawls up to T at 0.25x, then nearly stops the demo (slomo 0.01) instead of pausing it (a paused
  demo prints uDemo's "PAUSED" over the picture), applies -Cam (ddcam args; pose=1 is added) and -Ghost
  (ddghost args, ';'-separated for several), waits for the view to settle and saves a screenshot.
  Writes <Out>.png and <Out>.pose.txt (the DD|POSE fields of the last applied view) and returns the demo time.
.EXAMPLE
  .\Grab-MindFrame.ps1 -Demo ..\..\recordings\mind\deck-duel.dem -T 36.2 -Cam 'mode=static p=64,-118,-540 at=151,374,-620 fov=100' -Ghost 'id=2 p=1127,957,-669 yaw=40' -Out ..\..\output\mind\stage1\B
#>
param([Parameter(Mandatory)][string]$Demo, [Parameter(Mandatory)][double]$T, [Parameter(Mandatory)][string]$Cam,
      [string]$Ghost = '', [string[]]$Exec = @(), [Parameter(Mandatory)][string]$Out, [double]$Lead = 1.5,
      [switch]$KeepGameOpen)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..\UTDirector.psm1') -Force
. (Join-Path $PSScriptRoot '..\DDConfig.ps1')
$inv = [Globalization.CultureInfo]::InvariantCulture
if (-not (Get-UTProcess)) { Start-UTDemo $Demo | Out-Null }
$st = Get-UTStatus
if ($st.t -gt $T - 0.3) { Start-UTDemo $Demo | Out-Null }          # backward seeks are slow: relaunch
[void](Invoke-UTSeek ([math]::Max(0, $T - $Lead)))
Send-UTCommand 'ddhud 0', 'ddghost off', 'slomo 0.25' -SettleMs 200
$sw = [Diagnostics.Stopwatch]::StartNew()
do {
    Start-Sleep -Milliseconds 120
    $st = Get-UTStatus
} while ($st.t -lt $T - 0.04 -and $sw.Elapsed.TotalSeconds -lt 30)
Send-UTCommand 'slomo 0.01' -SettleMs 200
Send-UTCommand ("ddcam $Cam pose=1") -SettleMs 300
foreach ($g in ($Ghost -split ';' | Where-Object { $_.Trim() })) { Send-UTCommand ("ddghost " + $g.Trim()) -SettleMs 200 }
foreach ($x in $Exec) { Send-UTCommand $x -SettleMs 200 }      # e.g. ddmv commands (in-engine mind view)
Start-Sleep -Milliseconds 1500
$sys = Join-Path $DDUT 'System'
$before = Get-Date
Send-UTCommand 'shot' -SettleMs 1500
$shot = Get-ChildItem (Join-Path $sys 'Screenshots') -Filter 'Shot*' | Where-Object LastWriteTime -ge $before.AddSeconds(-1) |
    Sort-Object LastWriteTime | Select-Object -Last 1
if (-not $shot) { throw 'no screenshot written' }
Copy-Item -LiteralPath $shot.FullName "$Out.png" -Force
$log = Join-Path $sys 'UnrealTournament.log'
$pose = Select-String -LiteralPath $log -Pattern 'DD\|POSE\|' | Select-Object -Last 1
$ghosts = Select-String -LiteralPath $log -Pattern 'DD\|GHOST\|' | Select-Object -Last 3 | ForEach-Object Line
$pt = if ($pose.Line -match '\|t=([\d.]+)') { [double]::Parse($Matches[1], $inv) } else { $null }
($pose.Line -replace '^.*DD\|POSE\|', '') | Set-Content -LiteralPath "$Out.pose.txt" -Encoding ASCII
if (-not $KeepGameOpen) { Stop-UT }
[pscustomobject]@{ out = "$Out.png"; demoT = $pt; pose = ($pose.Line -replace '^.*DD\|POSE\|', ''); ghosts = $ghosts -join ' / ' }
