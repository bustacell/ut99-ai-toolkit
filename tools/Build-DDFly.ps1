<#
.SYNOPSIS
  Build the flythrough capture package ut\DDFly (DDFly.u) with UT's compiler. DemoDirector.u is not touched.
.NOTES
  UT must be closed (it is stopped if running). Copies ut\DDFly\Classes into the UT folder, writes System\DDFlyMake.ini
  (UnrealTournament.ini with EditPackages up to UTBrowser plus DDFly) and runs "ucc make ini=DDFlyMake.ini". The
  previous DDFly.u is kept as DDFly.u.prev and restored when the build fails. The package is only loaded through the
  flythrough's own ini (Render-Flythrough.ps1), never by the normal game.
#>
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'DDConfig.ps1')
Import-Module (Join-Path $PSScriptRoot 'UTDirector.psm1') -Force
if (Get-UTProcess) { Stop-UT; Start-Sleep 1 }
$sys = Join-Path $DDUT 'System'
$dst = Join-Path $DDUT 'DDFly\Classes'
New-Item -ItemType Directory -Force $dst | Out-Null
Get-ChildItem $dst -Filter *.uc -ErrorAction SilentlyContinue | Remove-Item -Force
Copy-Item (Join-Path $DDRoot 'ut\DDFly\Classes\*.uc') $dst -Force
$ini = Get-Content -LiteralPath (Join-Path $sys 'UnrealTournament.ini')
$out = [Collections.Generic.List[string]]::new()
$inEditor = $false; $added = $false
foreach ($l in $ini) {
    if ($l -match '^\[') {
        if ($inEditor -and -not $added) { $out.Add('EditPackages=DDFly'); $added = $true }
        $inEditor = $l -eq '[Editor.EditorEngine]'
    }
    if ($inEditor -and $l -match '^EditPackages=') {
        if ($l -match '^EditPackages=(udemo|DemoDirector|NWUltraGoreSSEd|DDUltraGore|DDFly)$') { continue }
        $out.Add($l)
        if ($l -eq 'EditPackages=UTBrowser') { $out.Add('EditPackages=DDFly'); $added = $true }
        continue
    }
    $out.Add($l)
}
if (-not $added) { throw 'no [Editor.EditorEngine] EditPackages in UnrealTournament.ini' }
$mk = Join-Path $sys 'DDFlyMake.ini'
[IO.File]::WriteAllLines($mk, $out, [Text.Encoding]::ASCII)
Push-Location $sys
try {
    if (Test-Path -LiteralPath .\DDFly.u) { Move-Item -LiteralPath .\DDFly.u .\DDFly.u.prev -Force }
    $log = & .\ucc.exe make ini=DDFlyMake.ini 2>&1
    $log | Select-String -Pattern 'Error|Warning|Success|Failure|DDFly' | ForEach-Object { $_.Line }
    if (-not (Test-Path -LiteralPath .\DDFly.u)) {
        if (Test-Path -LiteralPath .\DDFly.u.prev) { Move-Item -LiteralPath .\DDFly.u.prev .\DDFly.u -Force }
        throw 'DDFly build failed (previous package restored)'
    }
    Copy-Item -LiteralPath .\DDFly.u (Join-Path $DDRoot 'ut\DDFly.u') -Force
} finally { Pop-Location }
'DDFly.u built'
