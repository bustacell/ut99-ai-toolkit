<#
.SYNOPSIS
  Build the flythrough capture package ut\DDFly (DDFly.u) with UT's compiler. DemoDirector.u is not touched.
.NOTES
  Thin wrapper around Build-UTPackage.ps1 (UT is stopped if running; the previous DDFly.u is restored when the build
  fails). The package is only loaded through the flythrough's own ini (Render-Flythrough.ps1), never by the normal game.
#>
& (Join-Path $PSScriptRoot 'Build-UTPackage.ps1') -Package DDFly
