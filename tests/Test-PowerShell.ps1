<#
.SYNOPSIS
  Offline PowerShell checks (no game, no OBS): every script and module parses, and the render-resume decision
  (Render-Movie.ps1) reuses only valid, unchanged shots. Exit code 0 = all passed. Runs on Windows and in CI (pwsh).
#>
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$fail = 0
function Check([string]$Name, [bool]$Ok, [string]$Detail = '') {
    if ($Ok) { Write-Host "ok   $Name" } else { Write-Host "FAIL $Name $Detail"; $script:fail++ }
}

# 1. every .ps1 / .psm1 parses
foreach ($f in Get-ChildItem $repo -Recurse -File -Include *.ps1, *.psm1 | Where-Object { $_.FullName -notmatch '[\\/](\.git|output|runtime|assets|music|recordings|backups|logs)[\\/]' }) {
    $err = $null
    [void][Management.Automation.Language.Parser]::ParseFile($f.FullName, [ref]$null, [ref]$err)
    Check "parse $($f.FullName.Substring($repo.Length + 1))" (-not $err) ($err | Select-Object -First 1)
}

# 2. render resume: load only the helper functions of Render-Movie.ps1 (the script itself needs the game)
$ast = [Management.Automation.Language.Parser]::ParseFile((Join-Path $repo 'tools/Render-Movie.ps1'), [ref]$null, [ref]$null)
$ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] }, $false) |
    ForEach-Object { . ([scriptblock]::Create($_.Extent.Text)) }
$w = Join-Path ([IO.Path]::GetTempPath()) ("ut99kit-ps-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force $w | Out-Null
try {
    $out = Join-Path $w 's01.mp4'; $kf = Join-Path $w 's01.inputs.txt'
    $a = @{ Demo = 'd.dem'; Start = '10'; End = '12'; Speed = 1.0; Output = $out; KeepGameOpen = $true; NoGore = $true
            HudMode = 1; Camera = 'cam'; Cam = 'mode=orbit r=300'; Tags = @('YourNick') }
    $k = Get-ShotKey $a
    Check 'key ignores Output/KeepGameOpen/Reuse' ($k -eq (Get-ShotKey ($a.Clone() + @{ Reuse = $true })))
    Set-Content $out 'x'; Set-Content ([IO.Path]::ChangeExtension($out, '.json')) '{"valid":true}'
    Check 'legacy valid clip is reused and adopted' ($null -eq (Test-ShotReusable $out $kf $k) -and (Test-Path $kf))
    Check 'unchanged shot is reused' ($null -eq (Test-ShotReusable $out $kf $k))
    $b = $a.Clone(); $b.Cam = 'mode=orbit r=500'
    Check 'edited shot is re-rendered' ((Test-ShotReusable $out $kf (Get-ShotKey $b)) -eq 'shot changed in the plan')
    Set-Content ([IO.Path]::ChangeExtension($out, '.json')) '{"valid":false}'
    Check 'invalid clip is re-rendered' ((Test-ShotReusable $out $kf $k) -eq 'report says invalid')
    Move-ShotAside $out 'stale'
    Check 'moved aside, not deleted' ((Test-Path (Join-Path $w 's01.stale.mp4')) -and -not (Test-Path $out))

    # pre-assembly gate: checks EVERY shot (also with -AssembleOnly / after -Only), moves stale ones aside
    function F([double]$x) { $x.ToString('0.###', [Globalization.CultureInfo]::InvariantCulture) }
    $plan = @(
        [pscustomobject]@{ id = 'g1'; kind = 'cam'; demo = 'd.dem'; start = 10; end = 12; speed = 1; hud = 1; cam = 'mode=orbit' },
        [pscustomobject]@{ id = 'g2'; kind = 'cam'; demo = 'd.dem'; start = 20; end = 22; speed = 1; hud = 1; cam = 'mode=orbit' })
    foreach ($s in $plan) {
        $o = Join-Path $w "$($s.id).mp4"; Set-Content $o 'x'; Set-Content ([IO.Path]::ChangeExtension($o, '.json')) '{"valid":true}'
        Set-Content (Join-Path $w "$($s.id).inputs.txt") (Get-ShotKey (New-ShotArgs $s $o))
    }
    $plan[1].start = 21                                       # edit shot g2 after it was rendered
    $log = $null
    $moved = Invoke-AssemblyGate $plan $w
    Check 'gate moves only the edited shot aside' ($moved -eq 1 -and (Test-Path (Join-Path $w 'g1.mp4')) -and (Test-Path (Join-Path $w 'g2.stale.mp4')) -and -not (Test-Path (Join-Path $w 'g2.mp4')))
} finally { Remove-Item -LiteralPath $w -Recurse -Force }

# 3. demo IDs (DDConfig.ps1): plain file name, or "<name>~<size>" for different recordings with the same name
$w = Join-Path ([IO.Path]::GetTempPath()) ("ut99kit-ids-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$A = Join-Path $w 'ArchiveA'; $B = Join-Path $w 'ArchiveB'; $ut = Join-Path $w 'UT'
New-Item -ItemType Directory -Force $A, $B, (Join-Path $ut 'Demos') | Out-Null
try {
    [IO.File]::WriteAllBytes((Join-Path $A 'shared.dem'), [byte[]]::new(10))
    [IO.File]::WriteAllBytes((Join-Path $B 'shared.dem'), [byte[]]::new(20))
    [IO.File]::WriteAllBytes((Join-Path $A 'copy.dem'), [byte[]]::new(7))
    [IO.File]::WriteAllBytes((Join-Path $B 'copy.dem'), [byte[]]::new(7))
    [IO.File]::WriteAllBytes((Join-Path $A 'plain.dem'), [byte[]]::new(3))
    [IO.File]::WriteAllBytes((Join-Path $A 'twin.dem'), [byte[]](@(97) * 12))     # same name, same size,
    [IO.File]::WriteAllBytes((Join-Path $B 'twin.dem'), [byte[]](@(98) * 12))     # different content
    @{ player = 'YourNick'; utRoot = $ut; demoDirs = @($A, $B); binDirs = @(); obsDir = ''; obsPortable = $false } |
        ConvertTo-Json | Set-Content (Join-Path $w 'config.json')
    $env:DD_CONFIG = Join-Path $w 'config.json'
    . (Join-Path $repo 'tools/DDConfig.ps1')
    Check 'ID: shared name gets size suffix' ((Get-DDDemoId (Join-Path $A 'shared.dem')) -eq 'shared~10' -and (Get-DDDemoId (Join-Path $B 'shared.dem')) -eq 'shared~20')
    Check 'ID: identical copies keep the plain ID' ((Get-DDDemoId (Join-Path $B 'copy.dem')) -eq 'copy')
    Check 'ID: unique name stays plain' ((Get-DDDemoId (Join-Path $A 'plain.dem')) -eq 'plain')
    Check 'resolve ID with suffix' ((Resolve-DDDemo 'shared~20.dem') -eq (Join-Path $B 'shared.dem') -and (Resolve-DDDemo 'shared~10') -eq (Join-Path $A 'shared.dem'))
    Check 'resolve plain name' ((Resolve-DDDemo 'plain.dem') -eq (Join-Path $A 'plain.dem'))
    $err = try { Resolve-DDDemo 'shared.dem'; '' } catch { $_.Exception.Message }
    Check 'bare shared name is refused with the IDs' ($err -like 'AMBIGUOUS DEMO NAME*' -and $err -like '*shared~10*' -and $err -like '*shared~20*')
    $ta = Get-DDDemoId (Join-Path $A 'twin.dem'); $tb = Get-DDDemoId (Join-Path $B 'twin.dem')
    Check 'same size, different content: hash suffix' ($ta -match '^twin~12-[0-9a-f]{8}$' -and $tb -match '^twin~12-[0-9a-f]{8}$' -and $ta -ne $tb)
    Check 'hash IDs resolve to the right file' ((Resolve-DDDemo "$ta.dem") -eq (Join-Path $A 'twin.dem') -and (Resolve-DDDemo $tb) -eq (Join-Path $B 'twin.dem'))
    $err = try { Resolve-DDDemo 'twin~12.dem'; '' } catch { $_.Exception.Message }
    Check 'size-only ID of same-size twins is refused' ($err -like 'AMBIGUOUS DEMO ID*')
    Check 'identical same-size copies stay one plain ID' ((Get-DDDemoId (Join-Path $A 'copy.dem')) -eq 'copy')
} finally { Remove-Item Env:DD_CONFIG -ErrorAction SilentlyContinue; Remove-Item -LiteralPath $w -Recurse -Force }

# 4. frame gate (FrameGate.psm1): the game is closed and the video made only from a complete, uniform frame set
Import-Module (Join-Path $repo 'tools/FrameGate.psm1') -Force
$w = Join-Path ([IO.Path]::GetTempPath()) ("ut99kit-frames-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force $w | Out-Null
try {
    $png42 = [Convert]::FromBase64String('iVBORw0KGgoAAAANSUhEUgAAAAQAAAACCAIAAADwyuo0AAAAFElEQVR4nGPkEpFjgAEmOIuBgQEABdoAQHzB3uAAAAAASUVORK5CYII=')
    $png24 = [Convert]::FromBase64String('iVBORw0KGgoAAAANSUhEUgAAAAIAAAAECAIAAAArjXluAAAAFElEQVR4nGPkEpFjYGBgYgADVAoABpAARP+TZxYAAAAASUVORK5CYII=')
    function Shot([int]$n, [byte[]]$b) { $p = Join-Path $w ('Shot{0:D5}.png' -f $n); [IO.File]::WriteAllBytes($p, $b); $p }
    [void](Shot 3 $png42)                                     # an old screenshot from before the run
    $before = @{ 'Shot00003.png' = 1 }
    $s4 = Shot 4 $png42; [void](Shot 5 $png42)
    $cut = Shot 6 ($png42[0..($png42.Length - 5)])            # still being written: no end chunk yet
    Check 'PNG with its end chunk is complete' (Test-PngComplete $s4)
    Check 'PNG without the last bytes is not complete' (-not (Test-PngComplete $cut))
    $sz = Get-PngSize $s4
    Check 'size read from the PNG header' ($sz.Width -eq 4 -and $sz.Height -eq 2)
    $big = [byte[]]$png42.Clone(); $big[18] = 0x07; $big[19] = 0x80; $big[22] = 0x04; $big[23] = 0x38   # 1920 x 1080
    $bp = Join-Path $w 'big.png'; [IO.File]::WriteAllBytes($bp, $big)
    $sz = Get-PngSize $bp
    Check 'sizes over 255 are read whole (1920x1080)' ($sz.Width -eq 1920 -and $sz.Height -eq 1080) "$($sz.Width)x$($sz.Height)"
    Remove-Item -LiteralPath $bp
    $err = try { [void](Wait-FrameSet -Dir $w -Expected 3 -Before $before -TimeoutSec 1 -PollMs 100); '' } catch { $_.Exception.Message }
    Check 'an unfinished last frame times out with its name' ($err -like '*3 of 3*unfinished: Shot00006.png*') $err
    [IO.File]::WriteAllBytes($cut, $png42)                    # the last bytes arrive
    $set = Wait-FrameSet -Dir $w -Expected 3 -Before $before -TimeoutSec 2 -PollMs 100
    Check 'complete set comes back in order, old shots left out' (($set.Name -join ',') -eq 'Shot00004.png,Shot00005.png,Shot00006.png') ($set.Name -join ',')
    Check 'good set has no problems' (-not (Test-FrameSet $set 3 4 2))
    Check 'a missing frame is reported' ((Test-FrameSet $set 4) -contains 'expected 4 frames, found 3')
    [void](Shot 7 $png24)
    $set = Get-NewFrames $w $before
    $p = Test-FrameSet $set 4
    Check 'a frame of another size is named' ($p.Count -eq 1 -and $p[0] -like 'frame 3 (Shot00007.png): 2x4, the first frame is 4x2') ($p -join ' | ')
    Check 'the expected size is enforced' ((Test-FrameSet $set 4 4 2).Count -eq 1)
    $err = try { [void](Wait-FrameSet -Dir $w -Expected 3 -Before $before -TimeoutSec 1); '' } catch { $_.Exception.Message }
    Check 'more frames than expected stop the wait' ($err -like 'FRAMES: 4 new screenshots, expected 3*') $err

    # kept frames are reused only for the same inputs and only when still complete
    $fd = Join-Path $w 'shot_frames'; New-Item -ItemType Directory $fd | Out-Null
    0..2 | ForEach-Object { [IO.File]::WriteAllBytes((Join-Path $fd ('f_{0:D5}.png' -f $_)), $png42) }
    $k1 = Get-RenderKey @{ keys = "a`nb"; seconds = 1.5; fps = 24 }
    Check 'render key ignores the order of the inputs' ($k1 -eq (Get-RenderKey @{ fps = 24; seconds = 1.5; keys = "a`nb" }))
    Check 'no key file: no reuse' ((Test-FrameReuse $fd $k1 3) -eq 'no kept frames')
    [IO.File]::WriteAllText((Join-Path $fd 'render.key.txt'), $k1)
    Check 'same inputs, complete frames: reused' ($null -eq (Test-FrameReuse $fd $k1 3 4 2))
    Check 'changed inputs: rendered again' ((Test-FrameReuse $fd (Get-RenderKey @{ keys = "a`nc"; seconds = 1.5; fps = 24 }) 3) -eq 'inputs changed')
    [IO.File]::WriteAllBytes((Join-Path $fd 'f_00001.png'), $png42[0..20])
    Check 'a damaged kept frame: rendered again' ((Test-FrameReuse $fd $k1 3) -like 'kept frames: frame 1*')
} finally { Remove-Item -LiteralPath $w -Recurse -Force }

# 5. muted sounds (UTDirector.psm1): the silenced copies come first in a copy of the ini, the user's ini stays as it is
$ast = [Management.Automation.Language.Parser]::ParseFile((Join-Path $repo 'tools/UTDirector.psm1'), [ref]$null, [ref]$null)
$ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] -and $args[0].Name -eq 'New-UTMutedIni' }, $false) |
    ForEach-Object { . ([scriptblock]::Create($_.Extent.Text)) }
$w = Join-Path ([IO.Path]::GetTempPath()) ("ut99kit-mute-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force $w | Out-Null
try {
    $src = Join-Path $w 'a.ini'; $dst = Join-Path $w 'b.ini'
    [IO.File]::WriteAllLines($src, [string[]]('[Core.System]', 'Paths=../System/*.u', 'Paths=../Sounds/*.uax', "Name=J$([char]0xF6)rg"), [Text.Encoding]::GetEncoding(28591))
    $before = (Get-FileHash $src).Hash
    New-UTMutedIni -SoundDir 'C:\kit\muted' -Source $src -Target $dst
    $got = [IO.File]::ReadAllLines($dst, [Text.Encoding]::GetEncoding(28591))
    Check 'muted sounds come before every other path' (($got -join '|') -eq "[Core.System]|Paths=C:/kit/muted/*.uax|Paths=C:/kit/muted/*.u|Paths=../System/*.u|Paths=../Sounds/*.uax|Name=J$([char]0xF6)rg") ($got -join '|')
    Check 'the user''s ini is not changed' ((Get-FileHash $src).Hash -eq $before)
    Set-Content $src '[Core.System]'
    $err = try { New-UTMutedIni -SoundDir 'C:\x' -Source $src -Target $dst; '' } catch { $_.Exception.Message }
    Check 'an ini without paths is refused' ($err -like 'no Paths=*') $err
} finally { Remove-Item -LiteralPath $w -Recurse -Force }

# 6. seeking (UTDirector.psm1) in a made-up game that stutters: it reads cmd.txt only when a stutter is over, so a command
#    sent in the meantime overwrites the one before it, as in the real game
$ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] -and
        $args[0].Name -in 'Set-UTSpeed', 'Set-UTPaused', 'Invoke-UTSeek', 'Get-UTStatus', 'Wait-UTLog', 'ConvertFrom-DDLine' }, $false) |
    ForEach-Object { . ([scriptblock]::Create($_.Extent.Text)) }
function New-Game([double[][]]$Stutter, [double]$Total = 466, [double]$At = 2) {
    # Stutter: pairs of (from, to) in seconds of wall time in which the game reads no commands; the demo runs on
    $script:g = @{ now = 0.0; t = $At; speed = 1.0; paused = $false; file = $null; keys = 0; log = [Collections.Generic.List[string]]::new(); stutter = $Stutter; total = $Total; max = $At; back = 0; ended = $false }
}
function Step-Game([double]$s) {
    for ($left = $s; $left -gt 1e-6; $left -= 0.05) {
        $g.now += 0.05
        if (-not $g.paused -and -not $g.ended) { $g.t += 0.05 * $g.speed }
        $g.max = [math]::Max($g.max, $g.t)
        if ($g.t -ge $g.total -and -not $g.ended) { $g.ended = $true; $g.log.Add('DemoDirector: DD|LEVELCHANGE|t=466|') }
        if ($g.stutter | Where-Object { $g.now -ge $_[0] -and $g.now -lt $_[1] }) { continue }
        for (; $g.keys -gt 0; $g.keys--) {
            if ($g.ended) { continue }
            foreach ($c in $g.file) {
                switch -Regex ($c) {
                    '^slomo (.+)' { $g.speed = [double]$Matches[1] }
                    '^pause$' { $g.paused = -not $g.paused }
                    '^seekto (.+)' { if ([double]$Matches[1] -lt $g.t) { $g.back++ }; $g.t = [double]$Matches[1]; $g.log.Add("ScriptLog: 1 EndSeek at $($g.t)") }
                    '^ddstatus$' { $g.log.Add("DemoDirector: DD|STATUS|t=$($g.t.ToString('F3', $ic))|speed=$($g.speed.ToString('F6', $ic))|paused=$([int]$g.paused)|seeking=False|view=x") }
                }
            }
        }
    }
}
$ic = [Globalization.CultureInfo]::InvariantCulture
function Get-UTClock { $g.now }
function Start-Sleep { param([double]$Seconds, [double]$Milliseconds) Step-Game ($Seconds + $Milliseconds / 1000) }
function Get-UTProcess { $true }
function Send-UTCommand { param([string[]]$Commands, [int]$SettleMs = 150) $g.file = $Commands; $g.keys++; Step-Game ($SettleMs / 1000) }
function Read-UTLogNew { $r = @($g.log); $g.log.Clear(); Step-Game 0.001; $r }
try {
    $worst = 0; $backs = 0; $bad = @()
    foreach ($at in 0..60 | ForEach-Object { $_ / 4 }) {      # a 2.5 s stutter at every moment of the way
        New-Game (, @($at, ($at + 2.5)))
        try {
            $r = Invoke-UTSeek 117
            if ($r.Reported -lt 117 -or $r.Reported -gt 120 -or $g.speed -ne 1) { $bad += "$at`: t=$($r.Reported) speed=$($g.speed)" }
        } catch { $bad += "$at`: $($_.Exception.Message)" }
        $worst = [math]::Max($worst, $g.max); $backs += $g.back
    }
    Check 'seek: arrives at normal speed, whenever the game stutters' (-not $bad) ($bad -join '; ')
    Check 'seek: a stutter never makes it overshoot' ($backs -eq 0) "$backs backward seeks, furthest $worst"
    New-Game @() -At 100; $r = Invoke-UTSeek 117
    Check 'seek: a short way needs no fast-forward' ($r.Reported -ge 117 -and $g.now -lt 2) "$($g.now) s"
    New-Game (, @(0.1, 3)) -Total 100 -At 99                  # it ends before the game reads the seek
    $err = try { [void](Invoke-UTSeek 90); '' } catch { $_.Exception.Message }
    Check 'seek: a demo that has ended is reported' ($err -like 'The demo ended*') $err
    $bad = @()
    foreach ($at in 0..12 | ForEach-Object { $_ / 4 }) {
        New-Game (, @($at, ($at + 2.5))); Step-Game 1
        foreach ($p in $true, $false) { $s = Set-UTPaused $p; if ($g.paused -ne $p -or ($s.paused -ne '0') -ne $p) { $bad += "$at $p" } }
    }
    Check 'pause and resume are never lost or doubled' (-not $bad) ($bad -join '; ')
} finally { Remove-Item Function:Start-Sleep, Function:Get-UTProcess, Function:Send-UTCommand, Function:Read-UTLogNew, Function:Get-UTClock }

if ($fail) { Write-Host "$fail check(s) failed"; exit 1 }
Write-Host 'all PowerShell checks passed'
