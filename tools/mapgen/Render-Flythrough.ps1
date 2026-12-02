<#
.SYNOPSIS
  Capture a planned flythrough (flythrough.py) inside the real game, at the map's own speed: sky, water, lava,
  flags and animated meshes move as in play. Every output frame is a screenshot at its exact flight time.
.EXAMPLE
  python tools\mapgen\flythrough.py DM-HyperBlast out\hb
  .\tools\mapgen\Render-Flythrough.ps1 -Plan out\hb -Output out\hb\hyperblast.mp4
  .\tools\mapgen\Render-Flythrough.ps1 -Plan out\hb -Output out\hb\preview.mp4 -Fps 15 -Width 960 -Height 540
.NOTES
  Runs UT with its own ini files (System\DDFly.ini, DDFlyUser.ini, log DDFly.log): a copy of UnrealTournament.ini with
  Console=DDFly.DDFlyConsole, the window at -Width x -Height, no bots. Your normal settings and Demo Director are
  not changed. Build the package once with tools\Build-DDFly.ps1 (UT closed). The game owns the screen while it runs.
  The camera keys go to System\DDFlyPath.ini. The game is closed only when every frame is completely on disk
  (FrameGate.psm1); the video replaces the output only after its frame count and a full decode check out.
  Timing: each frame's game time is logged next to its target; <output>.timing.json reports the RMS and maximum
  error in output time and fails the run when the maximum exceeds one frame (-MaxErrorFrames).
  -From/-To: a part of the flight (output frames). The frame size must not exceed the desktop (D3D11 crashes).
#>
param([Parameter(Mandatory)][string]$Plan, [Parameter(Mandatory)][string]$Output, [int]$Fps = 60,
      [int]$Width = 1920, [int]$Height = 1080, [int]$From = 0, [int]$To = -1, [switch]$KeepFrames, [switch]$Reuse,
      [int]$TimeoutSec = 0, [double]$MaxErrorFrames = 1.0, [string]$Game = 'Botpack.DeathMatchPlus',
      [string]$Textures = '', [ValidateSet('game', 'max')][string]$Quality = 'game', [hashtable]$Render = @{},
      [int]$Shutter = 1, [double]$ShutterAngle = 180, [switch]$Grade, [switch]$Scope, [switch]$Realtime, [switch]$Record)
if ($Record) { $Realtime = [switch]$true }
# -Record: fly live (-Realtime) and record the screen with OBS (the Demo Director profile, 1080p60): everything
#   animates exactly as in play, including the textures the engine animates by the wall clock (glowing pickup bases,
#   star skies), which a frame-by-frame capture plays many times too fast. -Grade/-Scope apply; -Shutter does not.
# -Realtime: no screenshots; the camera flies the path live at the game's own speed (ghost mode) and the frame times
#   are reported (<output>.realtime.json): whether a screen recorder could capture it at 60 fps.
# -Shutter N: motion blur like a film camera. N frames are captured per output frame and the first ShutterAngle/360 of
#   them averaged (180 deg = half the frame time open, the film norm). N x the frames, N x the capture time.
# -Grade: a filmic colour grade (soft S-curve, a little more colour, vignette, fine grain). -Scope: 2.39:1 bars.
# -Textures DIR: texture packages (e.g. an HD pack) found BEFORE the game's own Textures folder, in this capture's ini
#   only; the game folder is not touched. -Quality max: the D3D11 renderer's best settings (16x anisotropic
#   filtering, 4x MSAA, ambient occlusion, bump and parallax mapping, full mesh detail, unlimited view distance).
#   -Render @{ Key = 'Value' }: further [D3D11Drv.D3D11RenderDevice] settings (they win over -Quality).
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..\UTDirector.psm1') -Force
Import-Module (Join-Path $PSScriptRoot '..\FrameGate.psm1') -Force
. (Join-Path $PSScriptRoot '..\DDConfig.ps1')
$inv = [Globalization.CultureInfo]::InvariantCulture
$sys = Join-Path $DDUT 'System'
$shotDir = Join-Path $sys 'Screenshots'
if (-not (Test-Path -LiteralPath (Join-Path $sys 'DDFly.u'))) { throw 'DDFly.u missing: run tools\Build-DDFly.ps1 (UT closed)' }
$route = Get-Content -LiteralPath (Join-Path $Plan 'route.json') -Raw | ConvertFrom-Json
$map = [IO.Path]::GetFileNameWithoutExtension([string]$route.map)
$kdt = [double]$route.kdt
$keys = @(Get-Content -LiteralPath (Join-Path $Plan 'flight.keys.txt') | Where-Object { $_.Trim() })
if ($keys.Count -lt 2) { throw 'flight.keys.txt has fewer than 2 keys' }
if ($keys.Count -gt 2048) { throw "$($keys.Count) keys: the capture holds 2048. Plan again with a larger --kdt." }
$seconds = ($keys.Count - 1) * $kdt
$last = [int][Math]::Floor($seconds * $Fps)
if ($To -lt 0 -or $To -gt $last) { $To = $last }
if ($From -lt 0 -or $From -gt $To) { throw "-From $From is outside 0..$To" }
$outFps = $Fps; $outFrames = $To - $From + 1
if ($Shutter -gt 1) {
    # motion blur: capture $Shutter frames per output frame, then average the first ShutterAngle/360 of each group
    $Fps = $Fps * $Shutter; $From = $From * $Shutter
    $To = [Math]::Min($To * $Shutter + $Shutter - 1, [int][Math]::Floor($seconds * $Fps))
    $outFrames = [int][Math]::Floor(($To - $From + 1) / $Shutter)
    $To = $From + $outFrames * $Shutter - 1                  # whole groups only (a part group would add a frame)
}
$expected = $To - $From + 1
if (-not $TimeoutSec) { $TimeoutSec = [int](180 + $expected * 2.5) }

# --- inputs and reuse --------------------------------------------------------------------------------------------
$frameDir = Join-Path ([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($Output))) (
    [IO.Path]::GetFileNameWithoutExtension($Output) + '_frames')
$key = Get-RenderKey @{ map = $map; keys = ($keys -join "`n"); kdt = $kdt; fps = $Fps; width = $Width; height = $Height
                        from = $From; to = $To; game = $Game; textures = $Textures; quality = $Quality
                       render = (($Render.Keys | Sort-Object | ForEach-Object { "$_=$($Render[$_])" }) -join ';'); pkg =(Get-Item -LiteralPath (Join-Path $sys 'DDFly.u')) }
$why = if ($Reuse) { Test-FrameReuse $frameDir $key $expected $Width $Height } else { 'not asked to reuse' }
if ($Reuse -and -not $why) {
    Write-Host "reusing the kept frames in $frameDir (same inputs)"
} else {
    if ($Reuse) { Write-Host "rendering: $why" }
    # camera keys
    $L = [Collections.Generic.List[string]]::new()
    $L.Add('[DDFly.DDFlyConsole]'); $L.Add("Map=$map"); $L.Add("N=$($keys.Count)")
    $L.Add('KDT=' + $kdt.ToString('R', $inv)); $L.Add("FPS=$Fps"); $L.Add("FirstFrame=$From"); $L.Add("LastFrame=$To")
    $L.Add("Realtime=$(if ($Realtime) { 'True' } else { 'False' })")
    $L.Add("PreviewSeconds=$(if ($Record) { 30 } else { 1 })"); $L.Add('BlackSeconds=5')
    for ($i = 0; $i -lt $keys.Count; $i++) {
        $m = [regex]::Match($keys[$i], 'p=([-\d.]+),([-\d.]+),([-\d.]+) at=([-\d.]+),([-\d.]+),([-\d.]+) fov=([-\d.]+)(?: roll=([-\d.]+))?')
        if (-not $m.Success) { throw "flight.keys.txt line $($i + 1) not understood: $($keys[$i])" }
        $g = $m.Groups
        $L.Add("P[$i]=(X=$($g[1].Value),Y=$($g[2].Value),Z=$($g[3].Value))")
        $L.Add("A[$i]=(X=$($g[4].Value),Y=$($g[5].Value),Z=$($g[6].Value))")
        $L.Add("F[$i]=$($g[7].Value)")
        $L.Add("R[$i]=$(if ($g[8].Success) { $g[8].Value } else { '0' })")
    }
    [IO.File]::WriteAllLines((Join-Path $sys 'DDFlyPath.ini'), $L, [Text.Encoding]::ASCII)
    # the game's own ini, changed in a copy only
    $src = Get-Content -LiteralPath (Join-Path $sys 'UnrealTournament.ini')
    $set = @{ '[Engine.Engine]' = @{ Console = 'DDFly.DDFlyConsole' }
              '[WinDrv.WindowsClient]' = @{ WindowedViewportX = "$Width"; WindowedViewportY = "$Height"; StartupFullscreen = 'False' }
              '[Botpack.DeathMatchPlus]' = @{ MinPlayers = '0'; InitialBots = '0' } }
    $d3d = @{}
    if ($Quality -eq 'max') {
        $d3d = @{ Anisotropy = '16'; Antialiasing = '4'; AntialiasMode = 'MSAA_4x'; ASSAO = 'True'; ASSAOScale = '0.750000'
                  ASSAOContrast = '0.600000'; BumpMapping = 'True'; BumpMappingContrast = '0.550000'
                  ParallaxOcclusionMapping = 'True'; ParallaxRange = '0.120000'; FullMeshLOD = 'True'; HighDetailActors = 'True'
                  DetailTextures = 'True'; Coronas = 'True'; ShinySurfaces = 'True'; VolumetricLighting = 'True'
                  UnlimitedViewDistance = 'True'; LODBias = '0.000000'; UsePrecache = 'True' }
    }
    # live: the game at exactly 120 fps, so a 60 fps recorder takes every second frame (uncapped, ~130 fps, the
    # recorder picks frames at uneven game times: a judder in slow pans)
    if ($Realtime) { $d3d['FPSLimit'] = '120'; $d3d['UseVSync'] = 'False' }
    foreach ($k in $Render.Keys) { $d3d[$k] = [string]$Render[$k] }
    if ($d3d.Count) { $set['[D3D11Drv.D3D11RenderDevice]'] = $d3d }
    $texPath = if ($Textures) { (Resolve-Path -LiteralPath $Textures).Path.TrimEnd('\') + '\*.utx' } else { $null }
    $sec = ''; $out = [Collections.Generic.List[string]]::new(); $hit = @{}; $texDone = $false
    foreach ($l in $src) {
        if ($l -match '^\[') {
            # settings the section did not have yet go at its end
            if ($set.ContainsKey($sec)) { foreach ($k in $set[$sec].Keys) { if (-not $hit.ContainsKey("$sec$k")) { $out.Add("$k=$($set[$sec][$k])"); $hit["$sec$k"] = 1 } } }
            $sec = $l
        }
        if ($texPath -and -not $texDone -and $sec -eq '[Core.System]' -and $l -match '^Paths=\.\./Textures/') {
            $out.Add("Paths=$texPath"); $texDone = $true          # first match wins: the HD packages before the originals
        }
        if ($set.ContainsKey($sec) -and $l -match '^([^=;]+)=') {
            $k = $Matches[1]
            if ($set[$sec].ContainsKey($k)) { $out.Add("$k=$($set[$sec][$k])"); $hit["$sec$k"] = 1; continue }
        }
        $out.Add($l)
    }
    if ($texPath -and -not $texDone) { throw 'UnrealTournament.ini has no Paths=../Textures/*.utx in [Core.System]' }
    if (-not $hit.ContainsKey('[Engine.Engine]Console')) { throw 'UnrealTournament.ini has no Console= in [Engine.Engine]' }
    [IO.File]::WriteAllLines((Join-Path $sys 'DDFly.ini'), $out, [Text.Encoding]::ASCII)
    Copy-Item -LiteralPath (Join-Path $sys 'User.ini') (Join-Path $sys 'DDFlyUser.ini') -Force
    $log = Join-Path $sys 'DDFly.log'
    Remove-Item -LiteralPath $log -ErrorAction SilentlyContinue

    $before = @{}
    Get-ChildItem $shotDir -Filter 'Shot*' -ErrorAction SilentlyContinue | ForEach-Object { $before[$_.Name] = 1 }
    Enter-DDJob
    if (Get-UTProcess) { Stop-UT }
    if ($Record) {
        Import-Module (Join-Path $PSScriptRoot '..\OBSWebSocket.psm1') -Force
        Start-OBSApp
        Confirm-OBSCrashDialog
        Connect-OBS -TimeoutSec 60 | Out-Null
        for ($i = 0; $i -lt 30; $i++) { try { $rs = Invoke-OBS GetRecordStatus; break } catch { Start-Sleep 1 } }
        if ($rs.outputActive) { Invoke-OBS StopRecord | Out-Null; Start-Sleep 2 }
        $rawDir = Join-Path ([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($Output))) 'raw'
        New-Item -ItemType Directory -Force $rawDir | Out-Null      # OBS silently refuses to record into a missing folder
        Invoke-OBS SetRecordDirectory @{ recordDirectory = $rawDir.Replace('\', '/') } | Out-Null
        $recording = $false
    }
    $url ="${map}?Game=${Game}?SpectatorOnly=1?MinPlayers=0"      # braces: PowerShell reads "$map?..." as a name
    $p = Start-Process (Join-Path $sys 'UnrealTournament.exe') -WorkingDirectory $sys -PassThru -ArgumentList @(
        $url, 'ini=DDFly.ini', 'userini=DDFlyUser.ini', 'log=DDFly.log', '-FORCELOGFLUSH', '-nosound')
    Register-UTProcess $p
    $sw = [Diagnostics.Stopwatch]::StartNew()
    try {
        $done = $false; $started = $false; $lastN = -1; $lastChange = $sw.Elapsed.TotalSeconds
        while (-not $done) {
            Start-Sleep -Milliseconds 1000
            $p.Refresh()
            if ($p.HasExited) { throw 'UT closed during the capture (see System\DDFly.log)' }
            if ($p.MainWindowTitle -like '*Recovery Mode*') { [void](Invoke-UTRecoveryDialog $p); continue }
            $text = if (Test-Path -LiteralPath $log) {
                $fs = [IO.File]::Open($log, 'Open', 'Read', 'ReadWrite'); try { (New-Object IO.StreamReader($fs)).ReadToEnd() } finally { $fs.Dispose() }
            } else { '' }
            if ($text -match 'Critical: ') { throw 'UT crashed (see System\DDFly.log)' }
            if (-not $started -and $text -match 'FLY\|start\|') { $started = $true; Write-Host 'capture started' }
            if ($Record -and -not $recording -and $text -match 'FLY\|rt\|preview') {
                # the first view is on screen: check the capture shows it, then record (black screen, flight)
                # OBS hooks a freshly started game only after a few seconds: retry, restart OBS once
                $luma = 0
                for ($i = 0; $i -lt 10 -and $luma -lt 6; $i++) { $luma = Get-OBSSourceLuma; if ($luma -lt 6) { Start-Sleep 1 } }
                if ($luma -lt 6) {
                    Write-Warning 'OBS capture is black: restarting OBS'
                    Restart-OBSApp
                    Connect-OBS -TimeoutSec 60 | Out-Null
                    Invoke-OBS SetRecordDirectory @{ recordDirectory = $rawDir.Replace('\', '/') } | Out-Null
                    for ($i = 0; $i -lt 8 -and $luma -lt 6; $i++) { Start-Sleep 1; try { $luma = Get-OBSSourceLuma } catch {} }
                }
                if ($luma -lt 6) { throw "OBS capture is black (luma $([Math]::Round($luma, 1)))" }
                Clear-OBSEvents
                Invoke-OBS StartRecord | Out-Null
                [void](Wait-OBSEvent RecordStateChanged { param($d) $d.outputState -eq 'OBS_WEBSOCKET_OUTPUT_STARTED' } 20)
                $recording = $true
                $fs = [IO.File]::Open($log, 'Open', 'Read', 'ReadWrite'); try { $text = (New-Object IO.StreamReader($fs)).ReadToEnd() } finally { $fs.Dispose() }
                if ($text -match 'FLY\|rt\|start') { throw 'the recording started after the flight (OBS slow): try again' }
                Write-Host 'recording'
            }
            if ($text -match 'FLY\|done\|') { $done = $true; break }
            $n = ([regex]::Matches($text, 'FLY\|(frame=|rt\|)')).Count
            if ($n -ne $lastN) { $lastN = $n; $lastChange = $sw.Elapsed.TotalSeconds }
            if ($sw.Elapsed.TotalSeconds - $lastChange -gt 120) { throw "no new frame for 2 minutes at frame $n" }
            if ($sw.Elapsed.TotalSeconds -gt $TimeoutSec) { throw "capture did not finish within $TimeoutSec s ($n frames)" }
        }
        if ($Realtime) { $rt = [regex]::Match($text, 'FLY\|done\|([^\r\n]*)').Groups[1].Value }
        else { $shots = Wait-FrameSet -Dir $shotDir -Expected $expected -Before $before -TimeoutSec 120 }
    } catch {
        throw "$($_.Exception.Message). The new screenshots stay in $shotDir (not moved, not encoded)."
    } finally {
        if ($Record -and $recording) {
            $stop = Invoke-OBS StopRecord
            [void](Wait-OBSEvent RecordStateChanged { param($d) $d.outputState -eq 'OBS_WEBSOCKET_OUTPUT_STOPPED' } 30)
        }
        Stop-UT -Force
    }
    if ($Realtime) {
        # live flight: report how evenly the game drew (a recorder needs every frame within 1/60 s)
        $o = [ordered]@{ realtime = $true; seconds = [Math]::Round($sw.Elapsed.TotalSeconds) }
        foreach ($kv in $rt -split '\|') { if ($kv -match '^(\w+)=(.*)$') { $o[$Matches[1]] = $Matches[2] } }
        if ($Record) {
            # cut the recording at the first picture after the black screen, for exactly the flight's length
            $raw = $stop.outputPath
            $o['raw'] = $raw
            $bd = & ffmpeg -hide_banner -i $raw -vf 'blackdetect=d=1:pix_th=0.06' -an -f null - 2>&1 | Out-String
            $ends = [regex]::Matches($bd, 'black_end:([\d.]+)') | ForEach-Object { [double]::Parse($_.Groups[1].Value, $inv) }
            if (-not $ends) { throw "no black lead-in found in $raw (kept)" }
            $t0 = @($ends)[0]
            $len = [Math]::Round(($To - $From) / $Fps, 3)
            $o['cut_at'] = $t0
            $vf = [Collections.Generic.List[string]]::new()
            if ($Grade) {
                $vf.Add("curves=master='0/0 0.18/0.14 0.5/0.52 0.82/0.88 1/0.97'"); $vf.Add('eq=saturation=1.1')
                $vf.Add('vignette=angle=PI/5.5'); $vf.Add('noise=alls=3:allf=t')
            }
            if ($Scope) {
                $bar = [int][Math]::Round($Height * (1 - (16.0 / 9.0) / 2.39) / 2)
                $vf.Add("drawbox=x=0:y=0:w=iw:h=${bar}:color=black:t=fill"); $vf.Add("drawbox=x=0:y=ih-${bar}:w=iw:h=${bar}:color=black:t=fill")
            }
            $vfa = if ($vf.Count) { @('-vf', ($vf -join ',')) } else { @() }
            $tmp = [IO.Path]::ChangeExtension($Output, '.partial.mp4')
            & ffmpeg -v error -y -i $raw -ss $t0.ToString($inv) -t $len.ToString($inv) @vfa -r 60 -c:v libx264 -preset slow -crf 14 `
                -pix_fmt yuv420p -an -movflags +faststart $tmp
            if ($LASTEXITCODE -ne 0) { throw "ENCODE: ffmpeg failed ($raw kept)" }
            Move-Item -LiteralPath $tmp $Output -Force
            $o['output'] = $Output
        }
        $o | ConvertTo-Json | Set-Content -LiteralPath ([IO.Path]::ChangeExtension($Output, '.realtime.json')) -Encoding UTF8
        return [pscustomobject]$o
    }
    $problems = Test-FrameSet $shots $expected $Width $Height
    if ($problems) { throw 'FRAMES: ' + (($problems | Select-Object -First 5) -join '; ') + ". The screenshots stay in $shotDir." }
    New-Item -ItemType Directory -Force $frameDir | Out-Null
    Get-ChildItem $frameDir -Filter 'f_*.png' -ErrorAction SilentlyContinue | Remove-Item -Force
    Remove-Item -LiteralPath (Join-Path $frameDir 'render.key.txt') -ErrorAction SilentlyContinue
    $i = 0
    foreach ($s in $shots) { Move-Item -LiteralPath $s.FullName (Join-Path $frameDir ('f_{0:D5}.png' -f $i)); $i++ }
    $bad = Test-FramesDecode $frameDir
    if ($bad) { throw "FRAMES: $bad (kept in $frameDir)" }
    # timing: the game time of every frame against its target, in output time (divided by the normal game speed)
    $text = Get-Content -LiteralPath $log -Raw
    $normal = [double]::Parse([regex]::Match($text, 'FLY\|start\|.*normal=([\d.]+)').Groups[1].Value, $inv)
    $err = foreach ($m in [regex]::Matches($text, 'FLY\|frame=(\d+)\|time=([-\d.]+)\|target=([-\d.]+)')) {
        ([double]::Parse($m.Groups[2].Value, $inv) - [double]::Parse($m.Groups[3].Value, $inv)) / $normal
    }
    $err = @($err)
    $rms = [Math]::Sqrt((($err | ForEach-Object { $_ * $_ }) | Measure-Object -Sum).Sum / [Math]::Max($err.Count, 1))
    $max = ($err | ForEach-Object { [Math]::Abs($_) } | Measure-Object -Maximum).Maximum
    $doors = @([regex]::Matches($text, 'FLY\|door\|([^|\r\n]+)') | ForEach-Object { $_.Groups[1].Value })
    $timing = [ordered]@{ frames = $err.Count; normal_speed = $normal; rms_ms = [Math]::Round($rms * 1000, 2)
                          max_ms = [Math]::Round($max * 1000, 2); limit_ms = [Math]::Round($MaxErrorFrames * 1000 / $Fps, 2)
                          doors_opened = $doors; seconds = [Math]::Round($sw.Elapsed.TotalSeconds) }
    $timing | ConvertTo-Json | Set-Content -LiteralPath ([IO.Path]::ChangeExtension($Output, '.timing.json')) -Encoding UTF8
    if ($err.Count -ne $expected) { throw "TIMING: $($err.Count) frame lines in the log, expected $expected" }
    if ($max -gt $MaxErrorFrames / $Fps) {
        throw ("TIMING: a frame is {0:N1} ms off its time (limit {1:N1} ms = {2} frame). Frames kept in $frameDir." -f ($max * 1000), ($MaxErrorFrames * 1000 / $Fps), $MaxErrorFrames)
    }
    [IO.File]::WriteAllText((Join-Path $frameDir 'render.key.txt'), $key)
}
$vf = [Collections.Generic.List[string]]::new()
if ($Shutter -gt 1) {
    $k = [Math]::Max(1, [int][Math]::Round($Shutter * $ShutterAngle / 360.0))
    $vf.Add("tmix=frames=${k}"); $vf.Add("select='eq(mod(n\,$Shutter)\,$($k - 1))'"); $vf.Add("setpts=N/($outFps*TB)")
}
if ($Grade) {
    # filmic look: a soft S-curve (deeper shadows, rolled-off highlights), a touch more colour, a gentle vignette and
    # fine moving grain
    $vf.Add("curves=master='0/0 0.18/0.14 0.5/0.52 0.82/0.88 1/0.97'"); $vf.Add('eq=saturation=1.1')
    $vf.Add('vignette=angle=PI/5.5'); $vf.Add('noise=alls=3:allf=t')
}
if ($Scope) {
    # 2.39:1 frame: black bars over the top and bottom of the 16:9 picture (the camera keeps its full view)
    $bar = [int][Math]::Round($Height * (1 - (16.0 / 9.0) / 2.39) / 2)
    $vf.Add("drawbox=x=0:y=0:w=iw:h=${bar}:color=black:t=fill"); $vf.Add("drawbox=x=0:y=ih-${bar}:w=iw:h=${bar}:color=black:t=fill")
}
Invoke-VerifiedEncode -FrameDir $frameDir -Output $Output -Fps $outFps -InFps $Fps -Expected $outFrames -Crf 14 -Filter ($vf -join ',')
if (-not $KeepFrames) { Remove-Item -Recurse -Force $frameDir }
[pscustomobject]@{ output = $Output; map = $map; frames = $outFrames; fps = $outFps; seconds = [Math]::Round($outFrames / $outFps, 1)
                   reused = [bool]($Reuse -and -not $why) }
