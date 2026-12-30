# UTDirector.psm1 - control UT99 (OldUnreal 469f + uDemo + DemoDirector helper package)
# Channel in:  ScrollLock is bound in User.ini to "exec <toolkit>\runtime\cmd.txt" (done by Setup.ps1);
#              we write commands into that file and post a ScrollLock key to the UT window
#              (PostMessage, so the window does not need focus).
# Channel out: DemoDirector.DDConsole writes "DemoDirector: DD|TAG|t=<demo s>|k=v|..." lines
#              into System\UnrealTournament.log (game is started with -FORCELOGFLUSH).

. (Join-Path $PSScriptRoot 'DDConfig.ps1')
$script:UTRoot   = $DDUT
$script:UTSystem = Join-Path $UTRoot 'System'
$script:UTLog    = Join-Path $UTSystem 'UnrealTournament.log'
$script:Runtime  = $DDRuntime
$script:CmdFile  = Join-Path $Runtime 'cmd.txt'
$script:LogPos   = 0
$script:MutedIni = 'DDMuted.ini'   # in System\, written again for every start with muted sounds

if (-not ('UTWin' -as [type])) {
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class UTWin {
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] public static extern uint MapVirtualKey(uint c, uint t);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    public static void Key(IntPtr h, uint vk) {
        uint sc = MapVirtualKey(vk, 0);
        PostMessage(h, 0x0100, (IntPtr)vk, (IntPtr)(1 | (sc << 16)));
        System.Threading.Thread.Sleep(40);
        PostMessage(h, 0x0101, (IntPtr)vk, (IntPtr)(1 | (sc << 16) | (1u << 30) | (1u << 31)));
    }
}
'@
}
Add-Type -AssemblyName UIAutomationClient

if (-not ('UTPower' -as [type])) {
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class UTPower {
    [DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);
}
'@
}
# Ask Windows to keep the display on and not sleep while we record (temporary request, like a
# video player; no power settings are changed). Display-off made OBS record black frames.
function Set-UTKeepAwake {
    # ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED (also resets the idle timers)
    [void][UTPower]::SetThreadExecutionState([uint32]2147483651)
}

# --- process ownership -------------------------------------------------------------------------------
# The toolkit only ever touches the UT of the configured install (config utRoot), and only closes or kills a UT it
# started itself (PID recorded in runtime\ut.pid). A UT the user opened is left alone: the tools stop with a clear
# message instead. Scripts that launch UT with Start-Process themselves call Register-UTProcess.
$script:UTExe = Join-Path $script:UTSystem 'UnrealTournament.exe'
$script:UTPidFile = Join-Path $script:Runtime 'ut.pid'

function Get-UTProcess {
    $want = [IO.Path]::GetFullPath($script:UTExe)
    $own = Get-UTOwnedId
    Get-Process UnrealTournament -ErrorAction SilentlyContinue | Where-Object {
        $_.Id -eq $own -or $(try { $_.Path -and [IO.Path]::GetFullPath($_.Path) -eq $want } catch { $false })
    } | Select-Object -First 1
}

function Get-UTOwnedId {
    # PID + start time, so a recycled PID after a reboot never counts as ours
    if (-not (Test-Path -LiteralPath $script:UTPidFile)) { return -1 }
    $id, $start = (Get-Content -LiteralPath $script:UTPidFile -Raw).Trim() -split '\s+', 2
    $p = Get-Process -Id ([int]$id) -ErrorAction SilentlyContinue
    if ($p -and $p.StartTime.ToString('o') -eq $start) { return [int]$id }
    return -1
}

function Register-UTProcess([Parameter(Mandatory)][Diagnostics.Process]$Process) {
    Enter-DDJob                  # whoever starts the game owns it for this job
    Set-Content -LiteralPath $script:UTPidFile "$($Process.Id) $($Process.StartTime.ToString('o'))" -Encoding Ascii
}

function Test-UTOwned([Diagnostics.Process]$Process) { $Process -and $Process.Id -eq (Get-UTOwnedId) }

# --- one job at a time -----------------------------------------------------------------------------------
# All tools share runtime\cmd.txt and the game window, so two jobs at once would steer each other's game. The
# first command a job sends takes runtime\job.lock (an open file handle: Windows releases it when the process
# ends, even after a crash). A second job fails fast and names the holder. Exit-DDJob releases it early.
function Enter-DDJob {
    if ($global:DDJobLock -and $global:DDJobLock.CanWrite) { return }
    New-Item -ItemType Directory -Force $script:Runtime | Out-Null
    $f = Join-Path $script:Runtime 'job.lock'
    try { $s = [IO.File]::Open($f, 'OpenOrCreate', 'ReadWrite', 'Read') }
    catch {
        $who = try { (Get-Content -LiteralPath $f -Raw).Trim() } catch { 'unknown' }
        throw "Another toolkit job is using the game right now ($who). Wait for it to finish, or stop it first."
    }
    $s.SetLength(0)
    $top = (Get-PSCallStack | Where-Object ScriptName | Select-Object -Last 1).ScriptName
    $b = [Text.Encoding]::UTF8.GetBytes("pid $PID since $(Get-Date -Format s), $(if ($top) { [IO.Path]::GetFileName($top) } else { 'interactive' })")
    $s.Write($b, 0, $b.Length); $s.Flush()
    $global:DDJobLock = $s
}

function Exit-DDJob {
    if ($global:DDJobLock) { $global:DDJobLock.Dispose(); $global:DDJobLock = $null }
}

function Read-UTLogNew {
    # Returns log lines appended since the last call (shared read, game keeps file open).
    if (-not (Test-Path $UTLog)) { return @() }
    $fs = [IO.File]::Open($UTLog, 'Open', 'Read', 'ReadWrite')
    try {
        if ($fs.Length -lt $script:LogPos) { $script:LogPos = 0 }
        $fs.Position = $script:LogPos
        $sr = New-Object IO.StreamReader($fs, [Text.Encoding]::Default)
        $txt = $sr.ReadToEnd()
        $script:LogPos = $fs.Position
    } finally { $fs.Dispose() }
    if (-not $txt) { return @() }
    return $txt -split "`r?`n" | Where-Object { $_ -ne '' }
}

function Reset-UTLogCursor {
    if (Test-Path $UTLog) { $script:LogPos = (Get-Item $UTLog).Length } else { $script:LogPos = 0 }
}

function ConvertFrom-DDLine([string]$Line) {
    # "DemoDirector: DD|STATE|t=1.2|total=536|view=x" -> object
    if ($Line -notmatch '^DemoDirector: DD\|([A-Z_]+)\|(.*)$') { return $null }
    $o = [ordered]@{ Tag = $Matches[1]; Raw = $Line }
    $rest = $Matches[2]
    $parts = $rest -split '\|'
    $free = @()
    # Player names may contain "|" and "key=" ("x|t=b" broke a scan): the first value of a key wins, t is parsed safely
    foreach ($p in $parts) {
        if ($p -match '^([a-z]+)=(.*)$' -and -not $o.Contains($Matches[1])) { $o[$Matches[1]] = $Matches[2] } else { $free += $p }
    }
    $o['Text'] = ($free -join '|')
    if ($o.Contains('t')) {
        $tv = 0.0
        $o['t'] = if ([double]::TryParse([string]$o['t'], [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$tv)) { $tv } else { $null }
    }
    return [pscustomobject]$o
}

function Wait-UTLog {
    # Wait until a new log line matches $Pattern. Returns the line (or $null on timeout).
    param([Parameter(Mandatory)][string]$Pattern, [double]$TimeoutSec = 30, [switch]$All)
    $sw = Get-UTClock
    $acc = @()
    while ((Get-UTClock) - $sw -lt $TimeoutSec) {
        foreach ($l in (Read-UTLogNew)) {
            $acc += $l
            if ($l -match '^Critical:') { throw "UT crashed: $l" }
            if ($l -match $Pattern) { if ($All) { return $acc } else { return $l } }
        }
        if (-not (Get-UTProcess)) { throw 'UT process exited' }
        Start-Sleep -Milliseconds 100
    }
    return $null
}

function Send-UTCommand {
    # Execute one or more console commands inside UT.
    param([Parameter(Mandatory)][string[]]$Commands, [int]$SettleMs = 150)
    foreach ($c in $Commands) { if ($c -match '[\r\n]') { throw "Invalid command: $c" } }
    Enter-DDJob
    $p = Get-UTProcess
    if (-not $p -or $p.MainWindowHandle -eq 0) { throw 'UnrealTournament window not found' }
    Set-Content $CmdFile ($Commands -join "`r`n") -Encoding Ascii
    [UTWin]::Key($p.MainWindowHandle, 0x91)   # VK_SCROLL -> exec cmd.txt
    Start-Sleep -Milliseconds $SettleMs
}

function Get-UTStatus {
    param([double]$TimeoutSec = 5)
    Send-UTCommand 'ddstatus' -SettleMs 0
    $l = Wait-UTLog -Pattern '^DemoDirector: DD\|STATUS\|' -TimeoutSec $TimeoutSec
    if ($l) { return ConvertFrom-DDLine $l }
    return $null
}

function Get-UTPlayers {
    Send-UTCommand 'ddplayers' -SettleMs 0
    $lines = Wait-UTLog -Pattern 'DD\|PLAYERS_END' -TimeoutSec 5 -All
    $lines | ForEach-Object { ConvertFrom-DDLine $_ } | Where-Object { $_ -and $_.Tag -eq 'PLAYER' }
}

function Invoke-UTRecoveryDialog {
    # 469 shows a "Recovery Mode" wizard after an unclean shutdown; click "Run Unreal Tournament".
    param($Process)
    $cond = New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ProcessIdProperty, $Process.Id)
    $w = [Windows.Automation.AutomationElement]::RootElement.FindFirst('Children', $cond)
    if (-not $w) { return $false }
    $nc = New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::NameProperty, 'Run Unreal Tournament')
    $b = $w.FindFirst('Descendants', $nc)
    if (-not $b) { return $false }
    $b.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    return $true
}

function Get-UTRelativePath {
    # Path of $To relative to the folder $From. [IO.Path]::GetRelativePath exists only in PowerShell 7 (.NET Core);
    # Windows PowerShell 5.1 (powershell.exe) lacks it. Uri does the same job on both; UnescapeDataString undoes its
    # %20 / %5B escapes, so names with spaces and brackets (DM-Deck16][) come back as plain text.
    param([Parameter(Mandatory)][string]$From, [Parameter(Mandatory)][string]$To)
    $base = [IO.Path]::GetFullPath($From).TrimEnd('\') + '\'
    $target = [IO.Path]::GetFullPath($To)
    $rel = (New-Object Uri $base).MakeRelativeUri((New-Object Uri $target)).ToString()
    return ([Uri]::UnescapeDataString($rel)).Replace('/', '\')
}

function Clear-UTRunningMarker {
    # UT writes System\Running.ini while it runs and deletes it on a clean exit. A leftover file (UT killed, crashed,
    # PC lost power) makes the next start open the "Recovery Mode" wizard instead of the game. Deleting it before a
    # launch avoids the wizard altogether; Invoke-UTRecoveryDialog stays as the fallback. Only while no UT runs.
    if (Get-UTProcess) { return }
    Remove-Item -LiteralPath (Join-Path $UTSystem 'Running.ini') -Force -ErrorAction SilentlyContinue
}

function Save-UTMissingPackages {
    # Records which packages a demo needs but this install lacks, in runtime\missing_packages.json
    # ({demo id: [{pkg, guid, size, fname}]}, one entry per demo, kept across runs). tools\install_packages.py reads it.
    param([string]$Demo, [string[]]$Missing, [hashtable]$Uses)
    $file = Join-Path $Runtime 'missing_packages.json'
    $all = [ordered]@{}
    if (Test-Path -LiteralPath $file) {
        try { (Get-Content -LiteralPath $file -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $all[$_.Name] = $_.Value } } catch {}
    }
    $all[$Demo] = @($Missing | ForEach-Object {
        if ($Uses.ContainsKey($_)) { $Uses[$_] } else { [ordered]@{ pkg = $_; guid = ''; size = 0; fname = '' } }
    })
    $all | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $file -Encoding UTF8
    return $file
}

function Sync-UTBinding {
    # The ScrollLock binding holds an absolute path to runtime\cmd.txt. On a portable drive the letter can
    # change, so re-point it (only that one line, only when it differs; Setup.ps1 made the backup).
    $userIni = Join-Path $UTSystem 'User.ini'
    if (-not (Test-Path $userIni)) { return }
    $want = "ScrollLock=exec $CmdFile"
    $lines = Get-Content -LiteralPath $userIni
    $i = [array]::FindIndex([string[]]$lines, [Predicate[string]] { param($l) $l -like 'ScrollLock=*' })
    if ($i -ge 0 -and $lines[$i] -ne $want) { $lines[$i] = $want; Set-Content -LiteralPath $userIni $lines -Encoding Ascii }
}

function New-UTMutedIni {
    # A copy of the game's ini whose first search path is a folder with silenced sound packages (tools\mute_sounds.py):
    # the game takes a package from the first folder that has it. The user's own ini is only read.
    param([Parameter(Mandatory)][string]$SoundDir, [string]$Source = (Join-Path $UTSystem 'UnrealTournament.ini'),
          [string]$Target = (Join-Path $UTSystem $script:MutedIni))
    $latin = [Text.Encoding]::GetEncoding(28591)
    $done = $false
    $lines = foreach ($l in [IO.File]::ReadAllLines($Source, $latin)) {
        if (-not $done -and $l -match '^Paths=') { "Paths=$($SoundDir.Replace('\', '/').TrimEnd('/'))/*.uax"; "Paths=$($SoundDir.Replace('\', '/').TrimEnd('/'))/*.u"; $done = $true }
        $l
    }
    if (-not $done) { throw "no Paths= line in ${Source}: sounds cannot be muted" }
    [IO.File]::WriteAllLines($Target, [string[]]$lines, $latin)
}

function Test-UTMuted([Parameter(Mandatory)][Diagnostics.Process]$Process) {
    # was this game started with muted sound packages?
    [bool]((Get-CimInstance Win32_Process -Filter "ProcessId=$($Process.Id)").CommandLine -match "ini=$([regex]::Escape($script:MutedIni))")
}

function Start-UTDemo {
    # Launch UT and play a demo. Returns when the DemoDirector watcher reports the demo level.
    # -MutedSounds: folder with silenced sound packages the demo should use instead of the real ones.
    param([Parameter(Mandatory)][string]$DemoPath, [double]$TimeoutSec = 90, [string]$MutedSounds)
    # Demos from NPLoader/ACE servers can freeze UT for 1-2 minutes at startup (not responding, idle CPU: the loader
    # waits on something, then goes on). DD_START_TIMEOUT gives such demos more time (Scan-All retries with 300 s).
    if ($env:DD_START_TIMEOUT) { $TimeoutSec = [double]$env:DD_START_TIMEOUT }
    $full = Resolve-DDDemo $DemoPath   # moved archives are found by file name; clear error if a demo drive is unplugged
    if ($full -notmatch '\.dem$') { throw "Not a .dem file: $full" }
    Enter-DDJob
    if (Get-UTProcess) { Stop-UT }
    Clear-UTRunningMarker
    Sync-UTBinding
    # demoplay path relative to System so UT finds it regardless of DemoPaths
    $rel = Get-UTRelativePath $UTSystem $full
    if ($rel -match '\s') { throw "Demo path must not contain spaces: $rel" }
    # ddautoclose: some demos open a window by themselves (server rules browser) that swallows the command key
    Set-Content (Join-Path $Runtime 'start.txt') "ddautoclose 1`r`ndemoplay $rel" -Encoding Ascii
    $script:LogPos = 0
    # $env:UT_MINIMIZED = '1': start minimized and keep it minimized without focus (scans only, nothing is recorded;
    # the user can keep working). Rendering needs the visible window (OBS captures it).
    $min = $env:UT_MINIMIZED -eq '1'
    $sp = @{ FilePath = (Join-Path $UTSystem 'UnrealTournament.exe'); ArgumentList = "-exec=$(Join-Path $Runtime 'start.txt')", '-FORCELOGFLUSH'
             WorkingDirectory = $UTSystem; PassThru = $true }
    if ($MutedSounds) { New-UTMutedIni $MutedSounds; $sp.ArgumentList += "ini=$script:MutedIni" }
    if ($min) { $sp.WindowStyle = 'Minimized' }
    $prevFg = [UTWin]::GetForegroundWindow()   # the user's window, handed back after UT grabs focus
    $p = Start-Process @sp
    Register-UTProcess $p
    $sw = [Diagnostics.Stopwatch]::StartNew()
    Start-Sleep 2
    $script:LogPos = 0
    $uses = @{}   # package name -> what the demo expects (from "USES GUID=... PKG=... SIZE=... FNAME=..." lines)
    while ($sw.Elapsed.TotalSeconds -lt $TimeoutSec) {
        $p.Refresh()
        if ($p.HasExited) { throw 'UT exited during startup' }
        if ($p.MainWindowTitle -like '*Recovery Mode*') { [void](Invoke-UTRecoveryDialog $p); Start-Sleep 2; continue }
        if ($min -and $p.MainWindowHandle -ne 0) {
            [void][UTWin]::ShowWindow($p.MainWindowHandle, 7)   # SW_SHOWMINNOACTIVE
            if ($prevFg -ne [IntPtr]::Zero -and [UTWin]::GetForegroundWindow() -eq $p.MainWindowHandle) { [void][UTWin]::SetForegroundWindow($prevFg) }
        }
        foreach ($l in (Read-UTLogNew)) {
            if ($l -match '^Critical:') { throw "UT crashed: $l" }
            if ($l -match 'USES GUID=([0-9A-Fa-f]{32}) PKG=(\S+) FLAGS=\d+ SIZE=(\d+) GEN=\d+ FNAME=(\S+)') {
                $uses[$Matches[2]] = [ordered]@{ pkg = $Matches[2]; guid = $Matches[1].ToUpper(); size = [long]$Matches[3]; fname = $Matches[4] }
            }
            # Demos from servers with custom packages (mods, BunnyTrack, anti-cheat versions) stop here at once; without
            # this check the wait ran into the timeout. Fail fast and say exactly what is missing.
            if ($l -match 'Cannot play demo due to missing packages: (.+)$') {
                $miss = @($Matches[1] -split ',\s*' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
                $file = Save-UTMissingPackages -Demo ([IO.Path]::GetFileNameWithoutExtension($full)) -Missing $miss -Uses $uses
                Stop-UT -Force
                throw "MISSING PACKAGES: $($miss -join ', ') (details in $file; tools\install_packages.py installs them)"
            }
            if ($l -match 'DD\|WATCHER\|') {
                # time-based playback: demo time advances 1:1 with real time (x slomo).
                # (frame-based mode plays one demo frame per rendered frame = wrong speed)
                Start-Sleep -Milliseconds 500
                Send-UTCommand 'ddautoclose 1', 'playback 0' -SettleMs 200
                return (ConvertFrom-DDLine $l)
            }
        }
        Start-Sleep -Milliseconds 250
    }
    throw "Demo did not start within $TimeoutSec s"
}

# --- commands the game must not miss ---------------------------------------------------------------------------
# Every command goes through the one file runtime\cmd.txt. When the game stutters longer than the settle time, the next
# command overwrites the file before the game has read it, and the first one is lost: a lost "slomo 1" let a demo race to
# its end at 32x. So send "ddstatus" in the same file and go on only when its answer shows the new state.
function Get-UTClock { [Diagnostics.Stopwatch]::GetTimestamp() / [Diagnostics.Stopwatch]::Frequency }   # seconds; tests replace it

function Set-UTSpeed([Parameter(Mandatory)][double]$Speed) {
    # Set the playback speed (slomo); returns the status that confirms it.
    $txt = $Speed.ToString([Globalization.CultureInfo]::InvariantCulture)
    for ($try = 1; $try -le 6; $try++) {
        Send-UTCommand "slomo $txt", 'ddstatus' -SettleMs 0
        $l = Wait-UTLog -Pattern '^DemoDirector: DD\|STATUS\|' -TimeoutSec 3
        if ($l) {
            $st = ConvertFrom-DDLine $l
            if ([math]::Abs([double]::Parse($st.speed, [Globalization.CultureInfo]::InvariantCulture) - $Speed) -lt 0.01) { return $st }
        }
    }
    throw "The game did not take the speed $txt"
}

function Set-UTPaused([Parameter(Mandatory)][bool]$Paused) {
    # "pause" only toggles: look first, toggle when needed, look again. Returns the status that confirms it.
    for ($try = 1; $try -le 6; $try++) {
        $st = Get-UTStatus -TimeoutSec 3
        if (-not $st) { continue }
        if (($st.paused -ne '0') -eq $Paused) { return $st }
        Send-UTCommand 'pause', 'ddstatus' -SettleMs 0
        [void](Wait-UTLog -Pattern '^DemoDirector: DD\|STATUS\|' -TimeoutSec 3)
    }
    throw "The game did not $(if ($Paused) { 'pause' } else { 'resume' })"
}

function Invoke-UTSeek {
    # Seek to demo time (seconds since demo start, uDemo SeekTo). Returns the reported time after the seek.
    param([Parameter(Mandatory)][double]$Seconds, [double]$TimeoutSec = 240)
    if ($env:DD_SEEK_TIMEOUT) { $TimeoutSec = [double]$env:DD_SEEK_TIMEOUT }   # heavy late seeks (20+ min demos)
    $inv = [Globalization.CultureInfo]::InvariantCulture
    $st = Get-UTStatus
    # Long forward jumps: uDemo's SeekTo can be very slow on heavy demos, so fast-forward to 30 s before the target and
    # let SeekTo do the rest. On a crowded demo a status can come seconds late, so slow down on the way: at least 4 s are
    # left to the target at any speed. Past the target only a slow backward seek helps.
    if ($st -and ($Seconds - $st.t) -gt 45) {
        if ($st.paused -ne '0') { [void](Set-UTPaused $false) }
        $speed = 0; $done = $false
        try {
            $ff = Get-UTClock
            while ((Get-UTClock) - $ff -lt $TimeoutSec) {
                if ($st) {
                    $left = $Seconds - $st.t
                    if ($left -le 30) { break }
                    $want = $(if ($left -ge 128) { 32 } elseif ($left -ge 64) { 16 } else { 8 })
                    if ($want -ne $speed) { $st = Set-UTSpeed $want; $speed = $want; continue }
                }
                Start-Sleep -Milliseconds 250
                $st = Get-UTStatus -TimeoutSec 2
            }
            [void](Set-UTSpeed 1); $done = $true
        } finally {
            # slomo is saved to the ini (GameSpeed); never leave it fast, also when the caller is interrupted
            if (-not $done) { try { [void](Set-UTSpeed 1) } catch { Write-Warning "$_" } }   # keep the first error
        }
    }
    $sw = Get-UTClock
    $cmd = 'seekto {0}' -f $Seconds.ToString($inv)
    Send-UTCommand $cmd -SettleMs 0
    # uDemo logs "<lts> EndSeek at <t>" when it is done. No answer: ask, and send it again only if the game says that it is
    # not seeking. During a seek the game answers late or not at all.
    $l = $null; $asked = Get-UTClock; $asks = 0; $sent = 1
    while (-not $l) {
        if ((Get-UTClock) - $sw -gt $TimeoutSec) { throw "Seek to $Seconds did not finish within $TimeoutSec s" }
        if (-not (Get-UTProcess)) { throw 'UT process exited' }
        $idle = $false
        foreach ($n in (Read-UTLogNew)) {
            if ($n -match '^Critical:') { throw "UT crashed: $n" }
            if ($n -match 'EndSeek at') { $l = $n }
            elseif ($n -match 'DD\|LEVELCHANGE\|') { throw "The demo ended during the seek to $Seconds" }
            elseif ($n -match '^DemoDirector: DD\|STATUS\|') { $idle = $asks -gt 0 -and $n -match '\|seeking=False\|' }
        }
        if ($l) { break }
        if ($idle) {
            if ($sent -ge 5) { throw "The game did not take the seek to $Seconds" }
            Send-UTCommand $cmd -SettleMs 0; $sent++; $asks = 0; $asked = Get-UTClock
        } elseif ((Get-UTClock) - $asked -gt 4) { Send-UTCommand 'ddstatus' -SettleMs 0; $asks++; $asked = Get-UTClock }
        Start-Sleep -Milliseconds 100
    }
    $wall = (Get-UTClock) - $sw
    Start-Sleep -Milliseconds 300
    $after = Get-UTStatus
    [pscustomobject]@{ Requested = $Seconds; Reported = $after.t; WallSec = [math]::Round($wall, 2); EndSeekLine = $l }
}

function Stop-UT {
    # Close the toolkit's UT: politely ('exit'), then kill. -Force kills at once (recovery after a hang).
    # A UT the toolkit did not start is never touched: that throws, so the user can close their own game.
    param([switch]$Force)
    $p = Get-UTProcess
    if (-not $p) { return }
    if (-not (Test-UTOwned $p)) {
        throw "UnrealTournament (PID $($p.Id)) is running but was not started by the toolkit. Close it yourself, then run again."
    }
    # The toolkit's UT may belong to ANOTHER job that is still running: only the holder of the job lock may close it.
    # Enter-DDJob throws (naming the holder) before anything is touched; for the job itself it is a no-op.
    Enter-DDJob
    if (-not $Force) { try { Send-UTCommand 'exit' -SettleMs 0 } catch {} }   # window gone etc.: kill below
    if ($Force -or -not $p.WaitForExit(10000)) { $p.Kill(); $p.WaitForExit(5000) | Out-Null }
    Remove-Item -LiteralPath $script:UTPidFile -ErrorAction SilentlyContinue
}

Export-ModuleMember -Function *-UT*, Read-UTLogNew, Reset-UTLogCursor, ConvertFrom-DDLine, Register-UTProcess, Test-UTOwned,
    Enter-DDJob, Exit-DDJob
