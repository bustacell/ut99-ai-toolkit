<#
.SYNOPSIS
  Build one UnrealScript package of this repo (ut\<Package>) with UT's own compiler, plus optional plugin packages
  that are compiled against it.
.DESCRIPTION
  1. Stops UT if it runs (a running game holds the .u files; ucc then fails or keeps the old package).
  2. Copies <Source>\{Classes,Models,Textures,Sounds} into <UT>\<Package>\ (old files there are removed first, so a
     deleted class does not linger), and the same for every plugin folder.
  3. Writes System\<Package>Make.ini: UnrealTournament.ini with the [Editor.EditorEngine] EditPackages list cut down to
     the stock packages, then -Requires, the package and the plugins added after UTBrowser. Toolkit packages and their
     helpers (DemoDirector, DDFly, ...) are taken out of the list so one build never rebuilds another.
  4. Keeps the old <Package>.u as <Package>.u.prev, deletes the old plugin .u files (a plugin must be rebuilt after
     every build of the package it extends) and runs "ucc make ini=<Package>Make.ini".
  5. On failure the previous package is restored and the script throws. On success <Package>.u is copied back next
     to the source folder (ut\), and <Package>.int from there (if there is one) goes into System: the .int is what
     puts a game type or mutator into UT's menus. A plugin from ut\ is copied back to ut\ too; a plugin from outside the repo (a private pack) stays in
     System only. A plugin's .int is taken from next to its folder (<dir>\..\<Plugin>.int).
  Prints the compiler's Error/Warning/Success lines. Full log: System\ucc.log.
.PARAMETER Package
  Package name = folder under ut\ (DemoDirector, DDFly, UTSoccer, a new mod from New-UTMod.ps1, ...).
.PARAMETER Source
  Source folder when it is not ut\<Package>.
.PARAMETER Requires
  Non-stock packages the package depends on, already built in System (e.g. udemo). They are listed before it.
.PARAMETER Plugins
  Package folders (<dir>\<Name>\Classes\*.uc) compiled after the package, against it.
.EXAMPLE
  pwsh -File tools\Build-UTPackage.ps1 -Package MyMutator
.EXAMPLE
  pwsh -File tools\Build-UTPackage.ps1 -Package UTSoccer -Plugins D:\private\MyClubs
#>
param(
    [Parameter(Mandatory)][string]$Package,
    [string]$Source,
    [string[]]$Requires = @(),
    [string[]]$Plugins = @()
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'DDConfig.ps1')
Import-Module (Join-Path $PSScriptRoot 'UTDirector.psm1') -Force
if ($Package -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') { throw "invalid package name '$Package' (letters, digits, _)" }
$utSrc = Join-Path $DDRoot 'ut'
if (-not $Source) { $Source = Join-Path $utSrc $Package }
$Source = (Resolve-Path -LiteralPath $Source).Path
if (-not (Test-Path -LiteralPath (Join-Path $Source 'Classes'))) { throw "no Classes folder in $Source" }
$sys = Join-Path $DDUT 'System'
if (-not (Test-Path -LiteralPath (Join-Path $sys 'ucc.exe'))) { throw "ucc.exe not found in $sys" }
if (Get-UTProcess) { Stop-UT; Start-Sleep 1 }

function Copy-PackageSource([string]$from, [string]$name) {
    foreach ($d in 'Classes', 'Models', 'Textures', 'Sounds') {
        $f = Join-Path $from $d
        if (Test-Path -LiteralPath $f) {
            $dst = Join-Path $DDUT "$name\$d"
            New-Item -ItemType Directory -Force $dst | Out-Null
            Get-ChildItem -LiteralPath $dst -File -ErrorAction SilentlyContinue | Remove-Item -Force
            Copy-Item (Join-Path $f '*') $dst -Force
        }
    }
}

Copy-PackageSource $Source $Package
$plug = @()
foreach ($pl in $Plugins) {
    $pdir = (Resolve-Path -LiteralPath $pl).Path
    $pname = Split-Path $pdir -Leaf
    if (-not (Test-Path -LiteralPath (Join-Path $pdir 'Classes'))) { throw "plugin $pdir has no Classes folder" }
    Copy-PackageSource $pdir $pname
    $plug += [pscustomobject]@{ Name = $pname; Dir = $pdir; InRepo = $pdir.StartsWith($utSrc + '\', [StringComparison]::OrdinalIgnoreCase) }
}

# EditPackages: stock list, then Requires + Package + plugins after UTBrowser
$ours = @(Get-ChildItem -LiteralPath $utSrc -Directory | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'Classes') } | ForEach-Object Name)
$plugNames = @($plug | ForEach-Object Name)
$drop = @(@($ours) + 'udemo' + 'NWUltraGoreSSEd' + $Requires + $Package + $plugNames | Where-Object { $_ } | ForEach-Object { $_.ToLower() })
$add = @(@($Requires) + $Package + $plugNames | Where-Object { $_ } | ForEach-Object { "EditPackages=$_" })
$ini = Get-Content -LiteralPath (Join-Path $sys 'UnrealTournament.ini')
$out = [Collections.Generic.List[string]]::new()
$inEditor = $false; $added = $false
foreach ($l in $ini) {
    if ($l -match '^\[') {
        if ($inEditor -and -not $added) { $out.AddRange([string[]]$add); $added = $true }
        $inEditor = $l -eq '[Editor.EditorEngine]'
    }
    if ($inEditor -and $l -match '^EditPackages=(.*)$') {
        if ($drop -contains $Matches[1].Trim().ToLower()) { continue }
        $out.Add($l)
        if ($l -eq 'EditPackages=UTBrowser') { $out.AddRange([string[]]$add); $added = $true }
        continue
    }
    $out.Add($l)
}
if ($inEditor -and -not $added) { $out.AddRange([string[]]$add); $added = $true }
if (-not $added) { throw 'no [Editor.EditorEngine] section in UnrealTournament.ini' }
$mk = "${Package}Make.ini"
[IO.File]::WriteAllLines((Join-Path $sys $mk), $out, [Text.Encoding]::ASCII)

Push-Location $sys
try {
    $u = ".\$Package.u"
    if (Test-Path -LiteralPath $u) { Move-Item -LiteralPath $u "$u.prev" -Force }
    foreach ($p in $plug) { if (Test-Path -LiteralPath ".\$($p.Name).u") { Remove-Item -LiteralPath ".\$($p.Name).u" -Force } }
    $log = & .\ucc.exe make "ini=$mk" 2>&1
    $log | Select-String -Pattern 'Error|Warning|Success|Failure|Analyzing|Compiling|Importing' | ForEach-Object { $_.Line }
    if (-not (Test-Path -LiteralPath $u)) {
        if (Test-Path -LiteralPath "$u.prev") { Move-Item -LiteralPath "$u.prev" $u -Force }
        throw "$Package build failed (previous package restored); see the lines above and System\ucc.log"
    }
    $srcParent = Split-Path $Source -Parent
    Copy-Item -LiteralPath $u (Join-Path $srcParent "$Package.u") -Force
    $int = Join-Path $srcParent "$Package.int"
    if (Test-Path -LiteralPath $int) { Copy-Item -LiteralPath $int ".\$Package.int" -Force }
    foreach ($p in $plug) {
        if (-not (Test-Path -LiteralPath ".\$($p.Name).u")) { throw "plugin $($p.Name) failed to build" }
        if ($p.InRepo) { Copy-Item -LiteralPath ".\$($p.Name).u" (Join-Path $utSrc "$($p.Name).u") -Force }
        $pint = Join-Path (Split-Path $p.Dir -Parent) "$($p.Name).int"
        if (Test-Path -LiteralPath $pint) { Copy-Item -LiteralPath $pint ".\$($p.Name).int" -Force }
        "$($p.Name).u built"
    }
} finally { Pop-Location }
"$Package.u built"
