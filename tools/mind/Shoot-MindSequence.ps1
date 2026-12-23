<#
.SYNOPSIS
  Capture a demo span frame by frame in DEMO time (ddshoot): every 1/Fps demo second one screenshot plus its DD|FRAME
  line (camera pose and every player's position in that frame), for overlays drawn afterwards (mind_film.py).
  The game owns the screen while this runs.
.DESCRIPTION
  Seeks to From - 1.5 s, sets the camera (-Cam, ddcam args) and belief ghosts (-Ghost, ddghost args, ';'-separated;
  use from=/until= for their demo times; the copied players must be alive at From - 1.5), crawls to From - 0.3 at
  0.3x, then runs at -Slomo while ddshoot saves the frames. Writes <Out>\frames\00000.png ... and <Out>\frames.txt.
  Time: (To - From) / Slomo real seconds plus setup.
.EXAMPLE
  .\Shoot-MindSequence.ps1 -Demo ..\..\recordings\mind\deck-duel.dem -From 31.6 -To 38.3 -Fps 120 `
     -Cam 'mode=static p=668,-330,-400 at=610,-63,-467 fov=90 lag=0' -Ghost 'id=2 p=1127,957,-669 yaw=233 from=32 until=36.45 shell=UnrealShare.Belt_fx.ShieldBelt.N_Shield' -Out ..\..\output\mind\film\belief
#>
param([Parameter(Mandatory)][string]$Demo, [Parameter(Mandatory)][double]$From, [Parameter(Mandatory)][double]$To,
      [int]$Fps = 60, [Parameter(Mandatory)][string]$Cam, [string]$Ghost = '', [double]$Slomo = 0.04,
      [string]$Timeline, [Parameter(Mandatory)][string]$Out,
      [string[]]$Exec,        # extra console commands sent with the camera setup, e.g. 'ddempty 1' or 'ddnogore 1'
      [switch]$CompressJpg)   # convert the PNG frames to JPEG (q95) when the shoot ends: ~8x less disk per frame
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..\UTDirector.psm1') -Force
. (Join-Path $PSScriptRoot '..\DDConfig.ps1')
$inv = [Globalization.CultureInfo]::InvariantCulture
$f = { param($v) $v.ToString($inv) }
$sys = Join-Path $DDUT 'System'
$shots = Join-Path $sys 'Screenshots'
$log = Join-Path $sys 'UnrealTournament.log'
$frames = Join-Path $Out 'frames'
New-Item -ItemType Directory -Force $frames | Out-Null
Get-ChildItem -LiteralPath $frames -File | Where-Object { $_.Extension -in '.png', '.jpg' } | Remove-Item
Start-UTDemo $Demo | Out-Null
[void](Invoke-UTSeek ([math]::Max(0, $From - 1.5)))
Send-UTCommand 'ddhud 0', 'ddghost off', 'slomo 0.3', "ddcam $Cam" -SettleMs 300
if ($Exec) { Send-UTCommand $Exec -SettleMs 300 }
foreach ($g in ($Ghost -split ';' | Where-Object { $_.Trim() })) { Send-UTCommand ("ddghost " + $g.Trim()) -SettleMs 200 }
# -Timeline: "demo_t<TAB>console command" lines (mind_timeline.py); each command is sent once the demo reaches its time.
# The demo crawls at -Slomo, so 0.1 demo s lasts seconds of real time: overlay changes land on the right frames.
$tl = @()
if ($Timeline) {
    $tl = @(Get-Content -LiteralPath $Timeline | Where-Object { $_ -match "`t" } | ForEach-Object {
        $p = $_ -split "`t", 2; [pscustomobject]@{ t = [double]::Parse($p[0], $inv); c = $p[1] } })
}
$script:next = 0
$script:now = -1e9
# Commands and the status request travel in ONE exec file: a separate write could replace a batch UT has not read yet
# (UT busy saving a screenshot), and the batch would be lost. A batch counts as delivered only when the status line
# of the same exec comes back; otherwise it is sent again.
function Sync-Status {
    $batch = @(); $k = $script:next
    while ($k -lt $tl.Count -and $tl[$k].t -le $script:now + 0.004) { $batch += $tl[$k].c; $k++ }
    Send-UTCommand (@($batch) + 'ddstatus') -SettleMs 0
    $l = Wait-UTLog -Pattern '^DemoDirector: DD\|STATUS\|' -TimeoutSec 5
    if (-not $l) { return $null }
    $script:next = $k
    $s = ConvertFrom-DDLine $l
    $script:now = [double]$s.t
    return $s
}
$sw = [Diagnostics.Stopwatch]::StartNew()
do { Start-Sleep -Milliseconds 100; $st = Sync-Status } while ((-not $st -or $st.t -lt $From - 0.3) -and $sw.Elapsed.TotalSeconds -lt 30)
$t0 = Get-Date
$n0 = @(Select-String -LiteralPath $log -Pattern 'DD\|FRAME\|').Count
Send-UTCommand ("slomo " + (& $f $Slomo)), ("ddshoot fps=$Fps from=" + (& $f $From) + " to=" + (& $f $To)) -SettleMs 300
$limit = ($To - $From) / $Slomo * 2 + 60
$sw.Restart()
$lastCheck = 0
while ($sw.Elapsed.TotalSeconds -lt $limit) {
    if ($tl.Count) { [void](Sync-Status); Start-Sleep -Milliseconds 80 } else { Start-Sleep 2 }
    if ($sw.Elapsed.TotalSeconds - $lastCheck -ge 2) {
        $lastCheck = $sw.Elapsed.TotalSeconds
        if (Select-String -LiteralPath $log -Pattern 'DD\|SHOOT\|t=[\d.]+\|done' -Quiet) { break }
    }
}
Start-Sleep 2
$lines = @(Select-String -LiteralPath $log -Pattern 'DD\|FRAME\|' | Select-Object -Skip $n0 | ForEach-Object { $_.Line -replace '^.*DD\|FRAME\|', '' })
Stop-UT
$files = @(Get-ChildItem -LiteralPath $shots -Filter 'Shot*.png' | Where-Object LastWriteTime -ge $t0 | Sort-Object Name)
if ($files.Count -ne $lines.Count) { Write-Warning "screenshots $($files.Count) != frame lines $($lines.Count)" }
$n = [math]::Min($files.Count, $lines.Count)
for ($i = 0; $i -lt $n; $i++) { Move-Item -LiteralPath $files[$i].FullName (Join-Path $frames ('{0:D5}.png' -f $i)) }
$lines[0..($n - 1)] | Set-Content -LiteralPath (Join-Path $Out 'frames.txt') -Encoding ASCII
if ($CompressJpg -and $n -gt 0) {
    # frames_to_jpg.py reads <Out>\frames\*.png, writes the .jpg next to each and deletes the PNG (needs Pillow)
    & python (Join-Path $PSScriptRoot 'frames_to_jpg.py') $Out
    if ($LASTEXITCODE -ne 0) { throw "frames_to_jpg.py failed for $Out" }
}
[pscustomobject]@{ out = $Out; frames = $n; seconds = [math]::Round(((Get-Date) - $t0).TotalSeconds) }
