<#
.SYNOPSIS
  Film a bot match on any UT99 map: a director follows the bots and cuts to whoever is fighting, ffmpeg records the
  game window at 60 fps. No demo, no OBS and no camera actors in the map needed (skill bot-film).
.EXAMPLE
  .\tools\mapgen\Film-Map.ps1 -Map DM-Morpheus -Seconds 200
  .\tools\mapgen\Film-Map.ps1 -Map CTF-Face -Bots 8 -Skill 7 -Mutators Botpack.InstaGibDM
  python tools\mapgen\film_pick.py reel.mp4 take1.mp4 take2.mp4        # the best moments as one reel
.DESCRIPTION
  Needs DDFilm.u (tools\Build-DDFilm.ps1, once), ffmpeg 8 or newer (gfxcapture) on PATH and an unlocked screen. The
  game window takes the screen for the whole take and quits by itself; Esc ends the take early.
  UnrealTournament.ini and User.ini stay untouched: the game runs with copies (System\DDFilm.ini, DDFilmUser.ini, log
  DDFilm.log). gfxcapture records the game window alone, so other windows stay out of the picture.
  Output: output\mapgen\film\<Map>\take-<time>.mp4 and .cuts.txt (the cuts and the kills, seconds since rolling).
.PARAMETER Skill
  0 (novice) to 7 (Godlike).
.PARAMETER Pov
  Share of first-person shots, 0 to 1. The rest is a chase camera, a gliding camera and fixed TV cameras.
.PARAMETER Game
  Game class; by default from the map's prefix (DM, CTF, DOM).
.PARAMETER Mutators
  Further mutators, comma separated, e.g. Botpack.InstaGibDM.
.PARAMETER Speed
  0.25: the game runs at a quarter of its speed while it is recorded, so a slow PC misses no picture. The take is slow
  motion; for normal speed: ffmpeg -i take.mp4 -vf "setpts=0.25*PTS,fps=60" -an smooth.mp4
.PARAMETER Sound
  Record the game's sound too. The game writes it into a file itself (OpenAL Soft, part of OldUnreal's 469 patch), so it
  works with muted speakers and no other program gets into the take; you hear nothing meanwhile. The map's music stays
  off (it would jump at every cut of a reel) unless -Music is given. -Volume is the game's sound volume for the take (0 to 255).
.PARAMETER Speakers
  With -Sound: record what the speakers play instead (loop_rec.py; needs pip install soundcard). Every sound the computer
  plays lands in the take, and muted speakers give silence. Used by itself when the game does not use ALAudio.
.PARAMETER Announcer
  An Announcer.uax to use for this take only, e.g. the original of 1999 when the installed one is modded. The file stays
  where it is and the game's own is not touched: only the copied ini names its folder. See docs\GAME-SOUND.md.
.PARAMETER Stage
  Record the staged scene in System\DDStagePath.ini instead of a bot match. Set by stage.py, see docs\STAGE.md.
.PARAMETER LowDetail
  With -Stage: the game's low detail setting (some maps have a second sky for it).
.PARAMETER KeepRaw
  Keep the raw recording too. It is always kept when something went wrong with the take.
#>
param([Parameter(Mandatory)][string]$Map, [int]$Seconds = 120, [ValidateRange(2, 16)][int]$Bots = 6,
      [ValidateRange(0, 7)][int]$Skill = 6, [ValidateRange(0, 1)][double]$Pov = 0.45, [string]$Game, [string]$Mutators,
      [int]$Width = 1600, [int]$Height = 900, [int]$Fps = 60, [ValidateRange(0.1, 1)][double]$Speed = 1,
      [switch]$Sound, [switch]$Music, [ValidateRange(0, 255)][int]$Volume = 128, [switch]$KeepRaw,
      [switch]$Stage, [switch]$LowDetail, [switch]$Speakers, [string]$Announcer)
$ErrorActionPreference = 'Stop'
$inv = [Globalization.CultureInfo]::InvariantCulture
Import-Module (Join-Path $PSScriptRoot '..\UTDirector.psm1') -Force
. (Join-Path $PSScriptRoot '..\DDConfig.ps1')
$sys = Join-Path $DDUT 'System'
$Map = $Map -replace '\.unr$', ''
if (-not (Test-Path -LiteralPath (Join-Path $DDUT "Maps\$Map.unr"))) { throw "no such map: $(Join-Path $DDUT "Maps\$Map.unr")" }
$pkg = if ($Stage) { 'DDStage' } else { 'DDFilm' }
if (-not (Test-Path -LiteralPath (Join-Path $sys "$pkg.u"))) { throw "$pkg.u missing: run tools\Build-$pkg.ps1 (UT closed)" }
if (-not $Game) {
    $Game = switch -Regex ($Map) {
        '^CTF-' { 'Botpack.CTFGame' } '^DOM-' { 'Botpack.Domination' } '^DM-' { 'Botpack.DeathMatchPlus' }
        default { throw "game type unknown for ${Map}: name it with -Game (e.g. Botpack.DeathMatchPlus)" }
    }
}
foreach ($c in 'ffmpeg', 'ffprobe') { if (-not (Get-Command $c -ErrorAction SilentlyContinue)) { throw "$c not found on PATH" } }
if (-not (& ffmpeg -hide_banner -filters 2>$null | Select-String 'gfxcapture' -Quiet)) { throw 'this ffmpeg has no gfxcapture: version 8 or newer is needed' }
if ($Announcer) {
    if (-not (Test-Path -LiteralPath $Announcer -PathType Leaf)) { throw "no such file: $Announcer" }
    $Announcer = (Resolve-Path -LiteralPath $Announcer).ProviderPath
    if ((Split-Path -Leaf $Announcer) -ne 'Announcer.uax') { throw 'the announcer file must be called Announcer.uax: the game finds it by its name' }
}
if (Get-UTProcess) { throw 'UT is already running: close it first.' }

# the game's own settings, changed in copies only
function Copy-Ini([string]$From, [string]$To, [hashtable]$Set) {
    $sec = ''; $hit = @{}; $out = [Collections.Generic.List[string]]::new()
    $flush = { if ($Set.ContainsKey($sec)) { foreach ($k in $Set[$sec].Keys) { if (-not $hit["$sec$k"]) { $out.Add("$k=$($Set[$sec][$k])"); $hit["$sec$k"] = 1 } } } }
    foreach ($l in Get-Content -LiteralPath $From) {
        if ($l -match '^\[') { . $flush; $sec = $l.Trim() }
        elseif ($Set.ContainsKey($sec) -and $l -match '^([^=;]+)=' -and $Set[$sec].ContainsKey($Matches[1])) {
            $k = $Matches[1]
            if (-not $hit["$sec$k"]) { $out.Add("$k=$($Set[$sec][$k])"); $hit["$sec$k"] = 1 }
            continue
        }
        $out.Add($l)
    }
    . $flush
    [IO.File]::WriteAllLines($To, $out, [Text.Encoding]::Latin1)
}
$vol = @{ SoundVolume = "$Volume"; MusicVolume = $(if ($Music) { "$Volume" } else { '0' }) }
$d3d = @{ FPSLimit = "$(2 * $Fps)"; UseVSync = 'False' }   # twice the recorder's rate: even motion
if ($Stage) { $d3d.HighDetailActors = "$(-not $LowDetail)" }
$win = @{ WindowedViewportX = "$Width"; WindowedViewportY = "$Height"; StartupFullscreen = 'False' }
Copy-Ini (Join-Path $sys 'UnrealTournament.ini') (Join-Path $sys 'DDFilm.ini') @{
    '[Engine.Engine]' = @{ Console = "$pkg.${pkg}Console" }
    '[WinDrv.WindowsClient]' = $win; '[SDLDrv.SDLClient]' = $win
    '[ALAudio.ALAudioSubsystem]' = $vol; '[Galaxy.GalaxyAudioSubsystem]' = $vol
    # no bots and no limits from the ini: the mutator adds the bots; GameSpeed may hold a demo scan's saved fast-forward
    '[Botpack.DeathMatchPlus]' = @{ MinPlayers = '0'; InitialBots = '0'; FragLimit = '0'; TimeLimit = '0'; GameSpeed = '1.000000'; bTournament = 'False' }
    '[Botpack.TeamGamePlus]' = @{ GoalTeamScore = '0.000000' }
    '[D3D11Drv.D3D11RenderDevice]' = $d3d
}
$film = Join-Path $sys 'DDFilm.ini'
if ($Announcer) {
    # the game takes a package from the first folder that has it
    $done = $false
    $lines = foreach ($l in Get-Content -LiteralPath $film -Encoding Latin1) {
        if (-not $done -and $l -match '^Paths=') { "Paths=$((Split-Path -Parent $Announcer) -replace '\\', '/')/*.uax"; $done = $true }
        $l
    }
    if (-not $done) { throw 'no Paths= line in the ini: the announcer cannot be set' }
    [IO.File]::WriteAllLines($film, [string[]]$lines, [Text.Encoding]::Latin1)
}
# the game can write its sound itself when it plays through ALAudio (OpenAL Soft)
$own = $Sound -and -not $Speakers -and [bool](Select-String -LiteralPath $film -Pattern '^AudioDevice=ALAudio\.' -Quiet)
if ($Sound -and -not $own -and -not $Speakers) { Write-Warning 'the game does not use ALAudio: recording what the speakers play instead' }
Copy-Item -Force -LiteralPath (Join-Path $sys 'User.ini') (Join-Path $sys 'DDFilmUser.ini')
$log = Join-Path $sys 'DDFilm.log'
Remove-Item -LiteralPath $log -ErrorAction SilentlyContinue

$dest = Join-Path $DDRoot "output\mapgen\film\$Map"
[void][IO.Directory]::CreateDirectory($dest)
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$mp4 = Join-Path $dest "take-$stamp.mp4"
$mkv = Join-Path $dest "take-$stamp.mkv"   # recorded as MKV (survives a hard stop), finished as MP4 at the end
# braces: "?" is a legal character in PowerShell variable names ("$Map?Game" is one variable)
$url = "${Map}?Game=${Game}?OverrideClass=DDFilm.DDFilmSpectator?Mutator=DDFilm.DDFilmMut$(if ($Mutators) { ",$Mutators" })" +
       "?FilmTime=${Seconds}?FilmBots=${Bots}?FilmSkill=${Skill}?FilmPov=$($Pov.ToString($inv))" +
       "?FilmSpeed=$($Speed.ToString($inv))?FilmSettle=$((8 * $Speed).ToString($inv))?FragLimit=0?TimeLimit=0?GoalTeamScore=0"
if ($Stage) { $url = "${Map}?Game=${Game}?SpectatorOnly=1?MinPlayers=0"; $Speed = 1 }
Write-Host "Starting UT99: $(if ($Stage) { 'staged scene' } else { "$Bots bots" }) on $Map, about $([int]($Seconds / $Speed) + 20) s (its window takes the screen, it quits by itself)..."
Enter-DDJob
Clear-UTRunningMarker   # a leftover System\Running.ini opens the "Recovery Mode" wizard instead of the match
$gameArgs = @("`"$url`"", 'ini=DDFilm.ini', 'userini=DDFilmUser.ini', 'log=DDFilm.log', '-FORCELOGFLUSH')
if (-not $Sound) { $gameArgs += '-nosound' }
$alWav = Join-Path $dest "take-$stamp.al.wav"; $alConf = Join-Path $dest "take-$stamp.alsoft.ini"
$alOld = $env:ALSOFT_DRIVERS, $env:ALSOFT_CONF
try {
    if ($own) {
        Set-Content -LiteralPath $alConf -Encoding utf8NoBOM -Value '[general]', 'drivers = wave', 'channels = stereo', 'sample-type = float32',
            '[wave]', "file = $($alWav -replace '\\', '/')"
        $env:ALSOFT_DRIVERS = 'wave'; $env:ALSOFT_CONF = $alConf   # only the game started here sees them
    }
    $p = Start-Process -FilePath (Join-Path $sys 'UnrealTournament.exe') -ArgumentList $gameArgs -WorkingDirectory $sys -PassThru
} finally { $env:ALSOFT_DRIVERS, $env:ALSOFT_CONF = $alOld }
Register-UTProcess $p
Add-Type -Namespace DDFilm -Name Win -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool GetClientRect(System.IntPtr h, out RECT r);
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool GetWindowRect(System.IntPtr h, out RECT r);
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool MoveWindow(System.IntPtr h, int x, int y, int w, int hh, bool repaint);
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool SetForegroundWindow(System.IntPtr h);
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool IsWindowVisible(System.IntPtr h);
public struct RECT { public int L, T, R, B; }
'@
function Read-FilmLog {
    if (-not (Test-Path -LiteralPath $log)) { return '' }
    $fs = [IO.File]::Open($log, 'Open', 'Read', 'ReadWrite')
    try { (New-Object IO.StreamReader($fs)).ReadToEnd() } finally { $fs.Dispose() }
}
$ff = $null; $rec = $null; $trouble = @()   # trouble: the take is still finished if it can be, but its raw files stay
$wav = Join-Path $dest "take-$stamp.wav"
$stop = Join-Path $dest "take-$stamp.stop"
try {
    # the game's window, in its final size, once the map is running
    $deadline = (Get-Date).AddSeconds(60); $h = [IntPtr]::Zero
    while ($true) {
        $p.Refresh()
        if ($p.HasExited) { throw 'UT closed during startup (see System\DDFilm.log)' }
        if ((Get-Date) -gt $deadline) { throw 'the match did not start within a minute (see System\DDFilm.log)' }
        if ($p.MainWindowTitle -like '*Recovery Mode*') { [void](Invoke-UTRecoveryDialog $p) }
        elseif ($p.MainWindowHandle -ne 0 -and (Read-FilmLog) -match 'ForgeFilm: \d+ bots|ForgeStage ready') { $h = $p.MainWindowHandle; break }
        Start-Sleep -Milliseconds 200
    }
    $wr = New-Object DDFilm.Win+RECT
    [void][DDFilm.Win]::GetWindowRect($h, [ref]$wr)
    [void][DDFilm.Win]::MoveWindow($h, 40, 0, $wr.R - $wr.L, $wr.B - $wr.T, $true)   # wholly on the screen
    [void][DDFilm.Win]::SetForegroundWindow($h)
    Start-Sleep -Milliseconds 600
    $r = New-Object DDFilm.Win+RECT
    [void][DDFilm.Win]::GetClientRect($h, [ref]$r)
    $w = $r.R - $r.R % 2; $hh = $r.B - $r.B % 2
    if ($w -lt 320 -or $hh -lt 200) { throw "the game window is only ${w}x${hh}" }
    Write-Host "recording ${w}x${hh}, $Fps fps"
    $src = "gfxcapture=hwnd=$([int64]$h):capture_cursor=0:capture_border=0:max_framerate=${Fps}:width=${w}:height=${hh}"
    $psi = New-Object Diagnostics.ProcessStartInfo 'ffmpeg'
    # wall-clock timestamps: a take runs at the game's speed even when the capture drops pictures under load
    $psi.Arguments = "-hide_banner -loglevel error -y -use_wallclock_as_timestamps 1 -f lavfi -i `"$src`" " +
                     "-vf hwdownload,format=bgra $(if ($Sound) { '-fps_mode passthrough -copyts' } else { "-fps_mode cfr -r $Fps" }) " +
                     "-c:v libx264 -preset superfast -crf 16 -pix_fmt yuv420p `"$mkv`""
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    if ($Sound -and -not $own) {
        $rec = Start-Process -FilePath python -ArgumentList "`"$(Join-Path $PSScriptRoot 'loop_rec.py')`"", "`"$wav`"", "`"$stop`"" -PassThru -WindowStyle Hidden
    }
    $ff = [Diagnostics.Process]::Start($psi)
    $recStart = Get-Date
    # the take ends with the game's WINDOW (the process can live on for a while), so the desktop is never filmed
    $limit = (Get-Date).AddSeconds($Seconds / $Speed + 90)
    while ([DDFilm.Win]::IsWindowVisible($h) -and -not $p.HasExited -and -not $ff.HasExited -and (Get-Date) -lt $limit) { Start-Sleep -Milliseconds 50 }
    if ((Get-Date) -ge $limit) { $trouble += 'UT did not quit in time (stopped)' }
    $recWall = ((Get-Date) - $recStart).TotalSeconds
    if ($ff.HasExited) { $trouble += 'the screen capture stopped before the game did, the take is short' }
} finally {
    if ($ff -and -not $ff.HasExited) {
        try { $ff.StandardInput.Write('q'); $ff.StandardInput.Flush() } catch { $trouble += 'ffmpeg did not take the stop signal' }
        if (-not $ff.WaitForExit(90000)) { Stop-Process -Id $ff.Id -Force; $trouble += 'ffmpeg did not finish (stopped)' }
    }
    if ($rec) {
        Set-Content -LiteralPath $stop -Value 'stop'
        if ($rec.WaitForExit(60000)) { Remove-Item -LiteralPath $stop } else { Stop-Process -Id $rec.Id -Force; $trouble += 'the sound recorder did not stop' }
    }
    if (-not $p.WaitForExit(10000)) { Stop-Process -Id $p.Id -Force; [void]$p.WaitForExit(5000) }
    if ($own) {
        if (Test-Path -LiteralPath $alWav) {
            & python (Join-Path $PSScriptRoot 'al_sound.py') $alWav $wav | Write-Host
            if ($LASTEXITCODE) { $trouble += "the game's sound file could not be read (kept: $alWav); try -Speakers" }
            elseif (-not $KeepRaw) { Remove-Item -LiteralPath $alWav }
        } else { $trouble += 'the game wrote no sound file; try -Speakers' }
        Remove-Item -LiteralPath $alConf -ErrorAction SilentlyContinue
    }
    # the log belongs to the take even when the video needs work
    $text = Read-FilmLog
    $cuts = @($text -split "`r?`n" | Where-Object { $_ -match 'Forge(Film|Stage)' })
    $cuts | Set-Content -Encoding UTF8 -LiteralPath ([IO.Path]::ChangeExtension($mp4, '.cuts.txt'))
    Exit-DDJob
}
if ($text -match 'Critical: ') { $trouble += 'UT crashed (see System\DDFilm.log)' }
if (-not (Test-Path -LiteralPath $mkv) -or (Get-Item -LiteralPath $mkv).Length -eq 0) {
    throw "ffmpeg wrote no video (is the screen locked?); exit code $($ff.ExitCode)"
}
foreach ($t in $trouble) { Write-Warning $t }
$finish = @{ Video = $mkv; OutputPath = $mp4; Fps = $Fps; KeepRaw = ($KeepRaw -or $trouble.Count -gt 0) }
if ($Sound) { $finish.Sound = $true; $finish.Wav = $wav }
try { & (Join-Path $PSScriptRoot 'Complete-Take.ps1') @finish }
catch { throw "take not finished: $_. The raw recording is kept: $mkv" }
$dur = [double]::Parse((ffprobe -v error -show_entries format=duration -of csv=p=0 $mp4), $inv)
if ($trouble.Count) { Write-Warning "check this take; its raw recording is kept: $mkv" }
elseif ($recWall - $dur -gt 4) { Write-Warning ('the video is {0:N1} s shorter than the recording time: check this take' -f ($recWall - $dur)) }
if ($Sound) {
    $vd = & ffmpeg -hide_banner -nostdin -i $mp4 -vn -af volumedetect -f null - 2>&1 | Out-String
    if ($vd -match 'max_volume: (-?[\d.]+|-inf) dB' -and ($Matches[1] -eq '-inf' -or [double]::Parse($Matches[1], $inv) -lt -60)) {
        Write-Warning $(if ($own) { 'the take is SILENT. Normal for a staged scene in which nothing makes a sound; otherwise try -Speakers' } else { 'the take is SILENT: only the default output device is recorded. Is the game playing on another device, or is the sound muted?' })
    }
}
if (-not $Stage) {
    # now and then the screen capture delivers only a few pictures a second or hangs, and nothing reports it (stage.py checks its own)
    # only from the first shot on: before it the camera stands still. The take ends with the last shot (1 s was dropped)
    $rate = if ($text -match 'ForgeFilm rate ([\d.]+)') { [double]::Parse($Matches[1], $inv) } else { 1.0 }
    $first = [Math]::Max(0.0, $dur + 1 - $Seconds / $rate)
    $md = & python (Join-Path $PSScriptRoot '..\take_smooth.py') $mp4 --from $first.ToString('F2', $inv) 2>&1 | Out-String
    if ($LASTEXITCODE -eq 1 -and $md -match 'NOT SMOOTH.*') {
        Write-Warning "$($Matches[0].Trim()). Look there; if it stutters, record again. If that does not help, the PC is too slow: try -Speed 0.5"
    } elseif ($LASTEXITCODE) { Write-Warning "smoothness not checked: $($md.Trim())" }
}
if ($Stage) { "video {0:N1} s, staged scene -> {1}" -f $dur, $mp4; return }
$n = @($cuts | Where-Object { $_ -match 'ForgeFilm cut ' }).Count
$kills = @($cuts | Where-Object { $_ -match 'ForgeFilm kill ' }).Count
$seen = @($cuts | Where-Object { $_ -match 'ForgeFilm kill \S+ (killer|victim) ' }).Count
"video {0:N1} s, {1} shots, {2} kills ({3} on camera) -> {4}" -f $dur, $n, $kills, $seen, $mp4
