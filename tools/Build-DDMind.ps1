<#
.SYNOPSIS
  Build the bot-mind logger package ut\DDMind (DDMind.u) with UT's compiler. DemoDirector.u is not touched.
.NOTES
  UT must be closed (it is stopped if running). Copies ut\DDMind\Classes into the UT folder, writes System\DDMindMake.ini
  (UnrealTournament.ini with EditPackages up to UTBrowser plus DDMind) and runs "ucc make ini=DDMindMake.ini". The
  previous DDMind.u is kept as DDMind.u.prev and restored when the build fails. The package stays in System so a bot
  match can load the mutator with ?Mutator=DDMind.DDMind (see docs/INSIDE-THE-MIND.md).
#>
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'DDConfig.ps1')
Import-Module (Join-Path $PSScriptRoot 'UTDirector.psm1') -Force
if (Get-UTProcess) { Stop-UT; Start-Sleep 1 }
$sys = Join-Path $DDUT 'System'
$dst = Join-Path $DDUT 'DDMind\Classes'
New-Item -ItemType Directory -Force $dst | Out-Null
Get-ChildItem $dst -Filter *.uc -ErrorAction SilentlyContinue | Remove-Item -Force
Copy-Item (Join-Path $DDRoot 'ut\DDMind\Classes\*.uc') $dst -Force
$ini = Get-Content -LiteralPath (Join-Path $sys 'UnrealTournament.ini')
$out = [Collections.Generic.List[string]]::new()
$inEditor = $false; $added = $false
foreach ($l in $ini) {
    if ($l -match '^\[') {
        if ($inEditor -and -not $added) { $out.Add('EditPackages=DDMind'); $added = $true }
        $inEditor = $l -eq '[Editor.EditorEngine]'
    }
    if ($inEditor -and $l -match '^EditPackages=') {
        if ($l -match '^EditPackages=(udemo|DemoDirector|NWUltraGoreSSEd|DDUltraGore|DDFly|DDMind)$') { continue }
        $out.Add($l)
        if ($l -eq 'EditPackages=UTBrowser') { $out.Add('EditPackages=DDMind'); $added = $true }
        continue
    }
    $out.Add($l)
}
if (-not $added) { throw 'no [Editor.EditorEngine] EditPackages in UnrealTournament.ini' }
$mk = Join-Path $sys 'DDMindMake.ini'
[IO.File]::WriteAllLines($mk, $out, [Text.Encoding]::ASCII)
Push-Location $sys
try {
    if (Test-Path -LiteralPath .\DDMind.u) { Move-Item -LiteralPath .\DDMind.u .\DDMind.u.prev -Force }
    $log = & .\ucc.exe make ini=DDMindMake.ini 2>&1
    $log | Select-String -Pattern 'Error|Warning|Success|Failure|DDMind' | ForEach-Object { $_.Line }
    if (-not (Test-Path -LiteralPath .\DDMind.u)) {
        if (Test-Path -LiteralPath .\DDMind.u.prev) { Move-Item -LiteralPath .\DDMind.u.prev .\DDMind.u -Force }
        throw 'DDMind build failed (previous package restored)'
    }
    Copy-Item -LiteralPath .\DDMind.u (Join-Path $DDRoot 'ut\DDMind.u') -Force
} finally { Pop-Location }
'DDMind.u built'
