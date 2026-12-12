<#
.SYNOPSIS
  Rebuild the helper packages from the sources in this repo: ut\DemoDirector (classes + bullet models/textures) and,
  if the Ultra Gore SSE mod is installed, ut\DDUltraGore (compiled against DemoDirector). Thin wrapper around
  Build-UTPackage.ps1 (copies the sources into the UT folder, runs ucc make, copies the .u files back into ut\).
.NOTES
  UT must be closed (it is stopped if running). The previous DemoDirector.u is restored if the build fails.
  Regenerate the bullet meshes/textures first with "python tools\make_bullet_mesh.py ut\DemoDirector" if you changed them.
#>
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'DDConfig.ps1')
$withGore = Test-Path -LiteralPath (Join-Path $DDUT 'System\NWUltraGoreSSEd.u')
$req = @('udemo'); $plug = @()
if ($withGore) { $req += 'NWUltraGoreSSEd'; $plug += (Join-Path $DDRoot 'ut\DDUltraGore') }
& (Join-Path $PSScriptRoot 'Build-UTPackage.ps1') -Package DemoDirector -Requires $req -Plugins $plug
