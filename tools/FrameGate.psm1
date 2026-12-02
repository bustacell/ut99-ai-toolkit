<#
.SYNOPSIS
  Frame gate for game captures: wait until every screenshot of a run is completely on disk, check the set, and encode
  it into a video that is verified before it replaces anything. No game needed (offline tests in Test-PowerShell.ps1).

  UT writes a screenshot after the console command returns, and the last ones can still be on their way when the
  render reports "done": a fixed wait closed the game too early on a slow disk, and a missing or cut frame only showed
  up as a warning (or a jump in the film). The gate waits for the PNG end chunk of every expected file instead.
#>

$script:IEND = [byte[]](0, 0, 0, 0, 0x49, 0x45, 0x4E, 0x44, 0xAE, 0x42, 0x60, 0x82)

function Test-PngComplete([Parameter(Mandatory)][string]$Path) {
    <# True when the file ends with the PNG end chunk (cheap: reads 12 bytes; a file still being written fails). #>
    try {
        $fs = [IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite')
        try {
            if ($fs.Length -lt 67) { return $false }
            [void]$fs.Seek(-12, 'End')
            $tail = [byte[]]::new(12)
            [void]$fs.Read($tail, 0, 12)
            for ($i = 0; $i -lt 12; $i++) { if ($tail[$i] -ne $script:IEND[$i]) { return $false } }
            return $true
        } finally { $fs.Dispose() }
    } catch { return $false }
}

function Get-PngSize([Parameter(Mandatory)][string]$Path) {
    <# Width and height from the PNG header, or $null when the file is not a PNG. #>
    try {
        $fs = [IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite')
        try {
            $h = [byte[]]::new(24)
            if ($fs.Read($h, 0, 24) -lt 24) { return $null }
        } finally { $fs.Dispose() }
    } catch { return $null }
    if ($h[0] -ne 0x89 -or $h[1] -ne 0x50 -or $h[12] -ne 0x49 -or $h[13] -ne 0x48) { return $null }   # PNG, IHDR
    # [int] first: shifting a [byte] keeps it a byte, and 1920x1080 came out as 128x56
    $w = ([int]$h[16] -shl 24) -bor ([int]$h[17] -shl 16) -bor ([int]$h[18] -shl 8) -bor [int]$h[19]
    $ht = ([int]$h[20] -shl 24) -bor ([int]$h[21] -shl 16) -bor ([int]$h[22] -shl 8) -bor [int]$h[23]
    [pscustomobject]@{ Width = $w; Height = $ht }
}

function Get-NewFrames([Parameter(Mandatory)][string]$Dir, [hashtable]$Before = @{}, [string]$Filter = 'Shot*.png') {
    <# Screenshots that were not there before the run, in the order UT wrote them (by the number in the name). #>
    @(Get-ChildItem -LiteralPath $Dir -Filter $Filter -File -ErrorAction SilentlyContinue |
        Where-Object { -not $Before.ContainsKey($_.Name) } |
        Sort-Object { [long]([regex]::Match($_.BaseName, '\d+$').Value + '0') / 10 }, Name)
}

function Test-FrameSet([Parameter(Mandatory)][AllowEmptyCollection()][IO.FileInfo[]]$Frames, [int]$Expected,
                       [int]$Width = 0, [int]$Height = 0) {
    <# The problems of a finished frame set, one line each (empty = good): count, unfinished PNGs, wrong size.
       Without -Width/-Height every frame must have the size of the first one. #>
    $p = [Collections.Generic.List[string]]::new()
    if ($Frames.Count -ne $Expected) { $p.Add("expected $Expected frames, found $($Frames.Count)") }
    $ref = $null
    for ($i = 0; $i -lt $Frames.Count; $i++) {
        $f = $Frames[$i]
        if (-not (Test-PngComplete $f.FullName)) { $p.Add("frame $i ($($f.Name)): not a complete PNG"); continue }
        $s = Get-PngSize $f.FullName
        if (-not $s) { $p.Add("frame $i ($($f.Name)): no PNG header"); continue }
        if ($Width -and $Height) {
            if ($s.Width -ne $Width -or $s.Height -ne $Height) {
                $p.Add("frame $i ($($f.Name)): $($s.Width)x$($s.Height) instead of ${Width}x$Height")
            }
        } elseif (-not $ref) { $ref = $s }
        elseif ($s.Width -ne $ref.Width -or $s.Height -ne $ref.Height) {
            $p.Add("frame $i ($($f.Name)): $($s.Width)x$($s.Height), the first frame is $($ref.Width)x$($ref.Height)")
        }
    }
    , $p.ToArray()
}

function Wait-FrameSet {
    <# Wait until exactly $Expected new screenshots are in $Dir and every one ends with the PNG end chunk; returns them
       in order. Throws on timeout or when more frames than expected appear (another writer, a stale run). #>
    param([Parameter(Mandatory)][string]$Dir, [Parameter(Mandatory)][int]$Expected, [hashtable]$Before = @{},
          [int]$TimeoutSec = 60, [int]$PollMs = 250, [string]$Filter = 'Shot*.png')
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSec)
    while ($true) {
        $frames = Get-NewFrames $Dir $Before $Filter
        if ($frames.Count -gt $Expected) { throw "FRAMES: $($frames.Count) new screenshots, expected $Expected" }
        $open = @($frames | Where-Object { -not (Test-PngComplete $_.FullName) })
        if ($frames.Count -eq $Expected -and -not $open) { return , $frames }
        if ([DateTime]::UtcNow -gt $deadline) {
            $msg = "FRAMES: after $TimeoutSec s $($frames.Count) of $Expected screenshots"
            if ($open) { $msg += ", unfinished: " + (($open | Select-Object -First 5).Name -join ', ') }
            throw $msg
        }
        Start-Sleep -Milliseconds $PollMs
    }
}

function Get-RenderKey([Parameter(Mandatory)][hashtable]$Inputs) {
    <# A stable text key of everything a render depends on (sorted name=value lines): a kept frame set is reused only
       while its key is the same. Files are keyed by full path, size and write time. #>
    $lines = foreach ($k in ($Inputs.Keys | Sort-Object)) {
        $v = $Inputs[$k]
        if ($v -is [IO.FileInfo]) { $v = '{0}|{1}|{2:o}' -f $v.FullName, $v.Length, $v.LastWriteTimeUtc }
        elseif ($v -is [double] -or $v -is [single]) { $v = $v.ToString('R', [Globalization.CultureInfo]::InvariantCulture) }
        "$k=$v"
    }
    $lines -join "`n"
}

function Test-FrameReuse([Parameter(Mandatory)][string]$FrameDir, [Parameter(Mandatory)][string]$Key, [int]$Expected,
                         [int]$Width = 0, [int]$Height = 0) {
    <# $null when the kept frames in $FrameDir (f_00000.png ...) were made from the same inputs and are complete;
       otherwise the reason why they can't be reused. #>
    $kf = Join-Path $FrameDir 'render.key.txt'
    if (-not (Test-Path -LiteralPath $kf)) { return 'no kept frames' }
    if (([IO.File]::ReadAllText($kf)).TrimEnd() -ne $Key.TrimEnd()) { return 'inputs changed' }
    $frames = @(Get-ChildItem -LiteralPath $FrameDir -Filter 'f_*.png' -File | Sort-Object Name)
    $p = Test-FrameSet $frames $Expected $Width $Height
    if ($p) { return 'kept frames: ' + $p[0] }
    $null
}

function Invoke-VerifiedEncode {
    <# Encode $FrameDir\f_%05d.png into $Output through a temporary file; probe its frame count and decode it before it
       replaces $Output. Throws (and leaves $Output untouched) when anything is off. #>
    param([Parameter(Mandatory)][string]$FrameDir, [Parameter(Mandatory)][string]$Output, [Parameter(Mandatory)][int]$Fps,
          [Parameter(Mandatory)][int]$Expected, [int]$Crf = 12, [int]$InFps = 0, [string]$Filter = '')
    # -InFps: the frames' own rate when it differs from the video's (-Filter then picks the output frames, e.g. a
    # motion-blur mix); -Filter: an ffmpeg -vf chain
    $tmp = [IO.Path]::Combine([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($Output)),
                              [IO.Path]::GetFileNameWithoutExtension($Output) + '.partial.mp4')
    if (-not $InFps) { $InFps = $Fps }
    $vf = if ($Filter) { @('-vf', $Filter) } else { @() }
    & ffmpeg -v error -y -framerate $InFps -i (Join-Path $FrameDir 'f_%05d.png') @vf -r $Fps -c:v libx264 -preset slow `
        -crf $Crf -pix_fmt yuv420p -movflags +faststart $tmp
    if ($LASTEXITCODE -ne 0) { throw 'ENCODE: ffmpeg failed' }
    $n = & ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of csv=p=0 $tmp
    if ([int]"$n".Trim() -ne $Expected) { throw "ENCODE: the video has $n frames, expected $Expected ($tmp kept)" }
    & ffmpeg -v error -i $tmp -f null - 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "ENCODE: $tmp does not decode" }
    Move-Item -LiteralPath $tmp $Output -Force
}

function Test-FramesDecode([Parameter(Mandatory)][string]$FrameDir) {
    <# Full check of every kept frame with Pillow (decodes each PNG, CRCs included); $null = good, else the first
       problem. Skipped (returns $null) when Python or Pillow is missing: the end-chunk and size checks still ran. #>
    $py = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py) { return $null }
    $code = 'import glob,os,sys' + "`n" + 'try:' + "`n" + ' from PIL import Image' + "`n" + 'except ImportError: sys.exit(0)' +
            "`n" + 'for p in sorted(glob.glob(os.path.join(sys.argv[1],"f_*.png"))):' + "`n" +
            ' try:' + "`n" + '  im=Image.open(p); im.load()' + "`n" +
            ' except Exception as e:' + "`n" + '  print(os.path.basename(p)+": "+str(e)); sys.exit(1)'
    $r = & $py.Source -c $code $FrameDir 2>&1
    if ($LASTEXITCODE -ne 0) { return "frame does not decode: $r" }
    $null
}

Export-ModuleMember -Function Test-PngComplete, Get-PngSize, Get-NewFrames, Test-FrameSet, Wait-FrameSet, Get-RenderKey,
    Test-FrameReuse, Invoke-VerifiedEncode, Test-FramesDecode
