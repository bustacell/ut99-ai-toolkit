<#
.SYNOPSIS
  Pack a UT99 mod (and its maps) into a player-ready zip in the layout UnrealArchive and most mod sites expect:
  System\ (the .u and .int), Maps\, Textures\ / Sounds\ / Music\ (extra packages), Help\ (readme), Screenshots\.
.DESCRIPTION
  Takes the package as built and tested in UT's System folder (run Build-UTPackage.ps1 first), its .int from ut\
  (or System), the maps from UT's Maps folder, and checks everything with tools\release_check.py before zipping:
   - every package file's imports: a package that is neither stock UT99 nor in the zip is a WARNING (a player
     without it gets "Failed to load"); ship it with -Extra or name it in the readme.
   - every file, binaries included, for the private terms of tools\check_private.py (nickname, names, profile
     paths, e-mail addresses). A hit stops the packing: rename it in the source, rebuild, pack again.
  The zip goes to output\release\<Package>.zip (or -Out); the staging folder next to it shows what is inside.
  Nothing is uploaded.
.PARAMETER Package
  The package name (System\<Package>.u must exist).
.PARAMETER Maps
  Map names (SOC-Arena) or .unr paths. Names are looked up in UT's Maps folder.
.PARAMETER Readme
  Readme text file for Help\ (what it is, how to start it, requirements, credits, version).
.PARAMETER Screenshots
  Image files for Screenshots\.
.PARAMETER Extra
  More files, placed by extension: .u .int .ini -> System, .utx -> Textures, .uax -> Sounds, .umx -> Music,
  .unr -> Maps.
.PARAMETER Out
  Zip path (default output\release\<Package>.zip).
.EXAMPLE
  pwsh -File tools\Pack-UTRelease.ps1 -Package UTSoccer -Maps SOC-Arena,SOC-Stadium -Readme ut\UTSoccer\README.txt -Screenshots shot1.png
#>
param(
    [Parameter(Mandatory)][string]$Package,
    [string[]]$Maps = @(),
    [Parameter(Mandatory)][string]$Readme,
    [string[]]$Screenshots = @(),
    [string[]]$Extra = @(),
    [string]$Out
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'DDConfig.ps1')
$sys = Join-Path $DDUT 'System'
if (-not $Out) { $Out = Join-Path $DDOut "release\$Package.zip" }
$Out = [IO.Path]::GetFullPath($Out)
$stage = Join-Path (Split-Path $Out -Parent) ([IO.Path]::GetFileNameWithoutExtension($Out))
if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Force $stage | Out-Null

function Add-ReleaseFile([string]$path, [string]$folder) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "file not found: $path" }
    $d = Join-Path $stage $folder
    New-Item -ItemType Directory -Force $d | Out-Null
    Copy-Item -LiteralPath $path -Destination $d -Force
}

$u = Join-Path $sys "$Package.u"
if (-not (Test-Path -LiteralPath $u)) { throw "$u not found: build it first (tools\Build-UTPackage.ps1 -Package $Package)" }
Add-ReleaseFile $u 'System'
$int = @((Join-Path $DDRoot "ut\$Package.int"), (Join-Path $sys "$Package.int")) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if ($int) { Add-ReleaseFile $int 'System' } else { Write-Warning "no $Package.int: the mod will not show up in UT's menus" }
foreach ($m in $Maps) {
    $p = if (Test-Path -LiteralPath $m -PathType Leaf) { $m } else { Join-Path $DDUT ("Maps\" + ($m -replace '\.unr$', '') + '.unr') }
    Add-ReleaseFile $p 'Maps'
}
Add-ReleaseFile $Readme 'Help'
foreach ($s in $Screenshots) { Add-ReleaseFile $s 'Screenshots' }
$byExt = @{ '.u' = 'System'; '.int' = 'System'; '.ini' = 'System'; '.utx' = 'Textures'; '.uax' = 'Sounds'; '.umx' = 'Music'; '.unr' = 'Maps' }
foreach ($e in $Extra) {
    $f = $byExt[[IO.Path]::GetExtension($e).ToLower()]
    if (-not $f) { throw "do not know where $e goes (extensions: $($byExt.Keys -join ' '))" }
    Add-ReleaseFile $e $f
}

$files = @(Get-ChildItem -LiteralPath $stage -Recurse -File | ForEach-Object FullName)
& python (Join-Path $PSScriptRoot 'release_check.py') @files
switch ($LASTEXITCODE) {
    0 { }
    3 { Write-Warning 'non-stock dependencies (WARNING lines above): ship them with -Extra or name them in the readme' }
    1 { throw 'private data found (PRIVATE lines above): nothing was zipped' }
    default { throw "release_check.py could not run (exit $LASTEXITCODE): nothing was zipped" }
}
if (Test-Path -LiteralPath $Out) { Remove-Item -LiteralPath $Out -Force }
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $Out
Get-ChildItem -LiteralPath $stage -Recurse -File | ForEach-Object {
    '{0,-40} {1,10:N0} bytes' -f $_.FullName.Substring($stage.Length + 1), $_.Length
}
"zip: $Out ($('{0:N0}' -f (Get-Item -LiteralPath $Out).Length) bytes)"
