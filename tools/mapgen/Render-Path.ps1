<#
.SYNOPSIS
  Frame-stepped render of a camera path (DDCam mode=path) inside a paused demo: every output frame is rendered at
  its exact path time and saved with "shot", then assembled into a 60 fps video. Motion is exactly even whatever
  the game's frame rate, and nothing depends on the demo clock (an empty-map demo advances its clock in jumps, so a
  live capture of a path moved in bursts: ~20 frames of motion, ~20 frozen).
.EXAMPLE
  .\Render-Path.ps1 -Demo C:\x\CTF-DDLumenFilm-shoot.dem -Keys reveal.ddpath.txt -Seconds 18.6 -Output reveal.mp4
.NOTES
  For static scenes only (empty maps, flythroughs): the demo is paused, so players, flags and animated meshes do
  not move. The game window size is the frame size (Set-UTVideoMode.ps1). The game owns the screen while it runs.
  The game is closed only when every expected screenshot is completely on disk (FrameGate.psm1). A missing, cut or
  wrong-size frame stops the script with the frame named, and the screenshots stay where they are. The video is
  written to <name>.partial.mp4 and replaces the output only after its frame count and a full decode check out.
  -Width/-Height: the exact frame size to expect (default: every frame like the first). -KeepFrames keeps the frames
  with a key of the inputs; -Reuse then skips the game when demo, keys, timing and size are unchanged.
#>
param([Parameter(Mandatory)][string]$Demo, [Parameter(Mandatory)][string]$Keys,
      [Parameter(Mandatory)][double]$Seconds, [Parameter(Mandatory)][string]$Output,
      [int]$Fps = 60, [double]$Kdt = 0.1, [double]$DemoTime = 3, [int]$Crf = 12, [switch]$KeepFrames,
      [int]$TimeoutSec = 0, [int]$Width = 0, [int]$Height = 0, [switch]$Reuse, [int]$WriteTimeoutSec = 60)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..\UTDirector.psm1') -Force
Import-Module (Join-Path $PSScriptRoot '..\FrameGate.psm1') -Force
. (Join-Path $PSScriptRoot '..\DDConfig.ps1')
$inv = [Globalization.CultureInfo]::InvariantCulture
function F([double]$x) { $x.ToString('0.#####', $inv) }
$sys = Join-Path $DDUT 'System'
$shotDir = Join-Path $sys 'Screenshots'
$keyLines = @(Get-Content -LiteralPath $Keys | Where-Object { $_.Trim() })
$expected = [int][Math]::Floor($Seconds * $Fps + 0.5) + 1      # DDCam stops once StepT > to + dt/2
if (-not $TimeoutSec) { $TimeoutSec = [int](120 + $expected * 1.5) }
$frameDir = Join-Path ([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($Output))) (
    [IO.Path]::GetFileNameWithoutExtension($Output) + '_frames')
$key = Get-RenderKey @{ demo = (Get-Item -LiteralPath $Demo); keys = ($keyLines -join "`n"); seconds = $Seconds
                        fps = $Fps; kdt = $Kdt; width = $Width; height = $Height }
$why = if ($Reuse) { Test-FrameReuse $frameDir $key $expected $Width $Height } else { 'not asked to reuse' }
if ($Reuse -and -not $why) {
    Write-Host "reusing the kept frames in $frameDir (same inputs)"
} else {
    if ($Reuse) { Write-Host "rendering: $why" }
    $before = @{}
    Get-ChildItem $shotDir -Filter 'Shot*' -ErrorAction SilentlyContinue | ForEach-Object { $before[$_.Name] = 1 }

    [void](Start-UTDemo $Demo)
    try {
        Start-Sleep -Seconds $DemoTime
        Send-UTCommand 'pause' -SettleMs 300
        Send-UTCommand 'setpausetext hide', 'ddhud 0' -SettleMs 300
        Reset-UTLogCursor
        Send-UTCommand $keyLines -SettleMs 800
        Send-UTCommand ("ddcam mode=path kdt={0}" -f (F $Kdt)) -SettleMs 500
        Send-UTCommand ("ddpath render fps={0} from=0 to={1} wait=4" -f $Fps, (F $Seconds)) -SettleMs 0
        $done = Wait-UTLog -Pattern 'DD\|PATH\|.*render done' -TimeoutSec $TimeoutSec   # DD|PATH|t=..|render done|..
        if (-not $done) { throw "render did not finish within $TimeoutSec s" }
        # "render done" means the last shot was requested, not written: wait for every PNG to be complete
        $shots = Wait-FrameSet -Dir $shotDir -Expected $expected -Before $before -TimeoutSec $WriteTimeoutSec
    } catch {
        throw "$($_.Exception.Message). The new screenshots stay in $shotDir (not moved, not encoded)."
    } finally {
        try { Send-UTCommand 'ddcam mode=off' -SettleMs 200 } catch { }
        Stop-UT                   # a running UT holds the map file: a following Build-Map could not replace it
    }
    $problems = Test-FrameSet $shots $expected $Width $Height
    if ($problems) {
        throw "FRAMES: " + (($problems | Select-Object -First 5) -join '; ') + ". The screenshots stay in $shotDir."
    }
    New-Item -ItemType Directory -Force $frameDir | Out-Null
    Get-ChildItem $frameDir -Filter 'f_*.png' -ErrorAction SilentlyContinue | Remove-Item -Force
    Remove-Item -LiteralPath (Join-Path $frameDir 'render.key.txt') -ErrorAction SilentlyContinue
    $i = 0
    foreach ($s in $shots) { Move-Item -LiteralPath $s.FullName (Join-Path $frameDir ('f_{0:D5}.png' -f $i)); $i++ }
    $bad = Test-FramesDecode $frameDir
    if ($bad) { throw "FRAMES: $bad (kept in $frameDir)" }
    [IO.File]::WriteAllText((Join-Path $frameDir 'render.key.txt'), $key)
}
Invoke-VerifiedEncode -FrameDir $frameDir -Output $Output -Fps $Fps -Expected $expected -Crf $Crf
if (-not $KeepFrames) { Remove-Item -Recurse -Force $frameDir }
[pscustomobject]@{ output = $Output; frames = $expected; expected = $expected; fps = $Fps; keys = $keyLines.Count
                   reused = [bool]($Reuse -and -not $why) }
