<#
.SYNOPSIS
  Build the staged-scene package ut\DDStage (DDStage.u) with UT's compiler. DemoDirector.u is not touched.
.NOTES
  Thin wrapper around Build-UTPackage.ps1 (UT is stopped if running; the previous DDStage.u is restored when the build
  fails). Needed once, and after every update of the toolkit that changes ut\DDStage. Used by tools\mapgen\stage.py.
#>
& (Join-Path $PSScriptRoot 'Build-UTPackage.ps1') -Package DDStage
