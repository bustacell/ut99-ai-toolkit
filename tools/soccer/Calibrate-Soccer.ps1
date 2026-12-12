<#
.SYNOPSIS
  Run a batch of fast-forwarded full 2x 2:00 UT99 Soccer matches to calibrate
  50/50 coin-flip symmetry and scoreline realism (goals, shots, saves, corners,
  fouls, yellows, offsides, throw-ins, penalties).
.NOTES
  Always resets slomo 1 before exiting so UnrealTournament.ini GameSpeed stays 1.0.
#>
param(
    [int]$Count = 6,
    [int]$HalfSeconds = 120,
    [int]$Slomo = 6,
    [string]$Map = 'SOC-PitchArena'
)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..\UTDirector.psm1') -Force
. (Join-Path $PSScriptRoot '..\DDConfig.ps1')
$sys = Join-Path $DDUT 'System'
$log = Join-Path $sys 'UnrealTournament.log'
$results = @()

for ($m = 1; $m -le $Count; $m++) {
    if (Get-UTProcess) { Stop-UT; Start-Sleep 1 }
    Remove-Item -LiteralPath (Join-Path $sys 'Running.ini') -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $log -Force -ErrorAction SilentlyContinue
    Sync-UTBinding
    $seed = Get-Random -Minimum 100 -Maximum 999999
    $url = "${Map}?Game=UTSoccer.SoccerGame?HalfSeconds=${HalfSeconds}?SimSpeed=${Slomo}?Seed=${seed}"
    $p = Start-Process (Join-Path $sys 'UnrealTournament.exe') -ArgumentList $url, '-FORCELOGFLUSH' -WorkingDirectory $sys -PassThru
    Register-UTProcess $p

    try {
        $sw = [Diagnostics.Stopwatch]::StartNew()
        while ($sw.Elapsed.TotalSeconds -lt 45) {
            $p.Refresh()
            if ($p.HasExited) { throw "UT exited during startup on match $m" }
            if ($p.MainWindowTitle -like '*Recovery Mode*') { [void](Invoke-UTRecoveryDialog $p); Start-Sleep 2; continue }
            if ((Test-Path $log) -and (Select-String -LiteralPath $log -Pattern 'UTSOCCER\|START' -Quiet)) { break }
            Start-Sleep 1
        }

        $deadline = [Diagnostics.Stopwatch]::StartNew()
        $maxWait = [math]::Max(75, ($HalfSeconds * 2) / [math]::Max(1, $Slomo) + 75)
        $ftLine = $null
        while ($deadline.Elapsed.TotalSeconds -lt $maxWait) {
            $p.Refresh()
            if ($p.HasExited) { break }
            $hit = Select-String -LiteralPath $log -Pattern 'UTSOCCER\|FULLTIME\|' | Select-Object -Last 1
            if ($hit) { $ftLine = $hit.Line; break }
            Start-Sleep 1
        }
    } finally {
        if (Get-UTProcess) { Stop-UT }
    }

    if (-not $ftLine) {
        Write-Warning "Match $m did not reach FULLTIME within timeout"
        continue
    }

    $kv = @{}
    foreach ($part in ($ftLine -split '\|')) {
        if ($part -match '^([a-z]+)=(.+)$') { $kv[$Matches[1]] = $Matches[2] }
    }
    $sc = ($kv['score'] -split '-')
    $sh = ($kv['shots'] -split '-')
    $sv = ($kv['saves'] -split '-')
    $co = ($kv['corners'] -split '-')
    $fo = ($kv['fouls'] -split '-')
    $ye = ($kv['yellows'] -split '-')
    $of = ($kv['offsides'] -split '-')
    $po = ($kv['poss'] -split '-')

    $row = [PSCustomObject]@{
        Match    = $m
        Red      = [int]$sc[0]
        Blue     = [int]$sc[1]
        ShotsR   = [int]$sh[0]; ShotsB   = [int]$sh[1]
        SavesR   = [int]$sv[0]; SavesB   = [int]$sv[1]
        CornersR = [int]$co[0]; CornersB = [int]$co[1]
        FoulsR   = [int]$fo[0]; FoulsB   = [int]$fo[1]
        YelR     = [int]$ye[0]; YelB     = [int]$ye[1]
        OffR     = [int]$of[0]; OffB     = [int]$of[1]
        Throws   = [int]$kv['throws']
        Pens     = [int]$kv['pens']
        PossR    = [int]$po[0]; PossB    = [int]$po[1]
    }
    $results += $row
    Write-Host ("Match {0,2}: RED {1} - {2} BLU | Shots {3}-{4} | Saves {5}-{6} | Cor {7}-{8} | Fouls {9}-{10} | Off {11}-{12} | Thr {13} | Pen {14} | Poss {15}%-{16}%" -f `
        $row.Match, $row.Red, $row.Blue, $row.ShotsR, $row.ShotsB, $row.SavesR, $row.SavesB, `
        $row.CornersR, $row.CornersB, $row.FoulsR, $row.FoulsB, $row.OffR, $row.OffB, $row.Throws, $row.Pens, $row.PossR, $row.PossB)
}

if ($results.Count -gt 0) {
    $redWins  = ($results | Where-Object { $_.Red -gt $_.Blue }).Count
    $blueWins = ($results | Where-Object { $_.Blue -gt $_.Red }).Count
    $draws    = ($results | Where-Object { $_.Red -eq $_.Blue }).Count
    $avgRed   = ($results | Measure-Object Red -Average).Average
    $avgBlue  = ($results | Measure-Object Blue -Average).Average
    $avgGoals = $avgRed + $avgBlue
    $avgShots = (($results | Measure-Object ShotsR -Average).Average + ($results | Measure-Object ShotsB -Average).Average)
    $avgSaves = (($results | Measure-Object SavesR -Average).Average + ($results | Measure-Object SavesB -Average).Average)
    $avgCor   = (($results | Measure-Object CornersR -Average).Average + ($results | Measure-Object CornersB -Average).Average)
    $avgFouls = (($results | Measure-Object FoulsR -Average).Average + ($results | Measure-Object FoulsB -Average).Average)
    $avgOff   = (($results | Measure-Object OffR -Average).Average + ($results | Measure-Object OffB -Average).Average)
    $avgThr   = ($results | Measure-Object Throws -Average).Average
    $avgPossR = ($results | Measure-Object PossR -Average).Average

    Write-Host ''
    Write-Host '=== CALIBRATION SUMMARY ==='
    Write-Host ("Matches: {0} | Record (RED-DRAW-BLU): {1}-{2}-{3}" -f $results.Count, $redWins, $draws, $blueWins)
    Write-Host ("Avg Goals/Match: {0:N2} (RED {1:N2} vs BLU {2:N2})" -f $avgGoals, $avgRed, $avgBlue)
    Write-Host ("Avg Shots: {0:N1} | Saves: {1:N1} | Corners: {2:N1} | Fouls: {3:N1} | Offsides: {4:N1} | Throw-ins: {5:N1}" -f $avgShots, $avgSaves, $avgCor, $avgFouls, $avgOff, $avgThr)
    Write-Host ("Avg Possession: RED {0:N1}% - BLU {1:N1}%" -f $avgPossR, (100.0 - $avgPossR))
}
