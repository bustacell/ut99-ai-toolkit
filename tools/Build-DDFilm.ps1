<#
.SYNOPSIS
  Build the bot-film package ut\DDFilm (DDFilm.u) with UT's compiler. DemoDirector.u is not touched.
.NOTES
  Thin wrapper around Build-UTPackage.ps1 (UT is stopped if running; the previous DDFilm.u is restored when the build
  fails). Needed once, and after every update of the toolkit that changes ut\DDFilm. Used by tools\mapgen\Film-Map.ps1.
#>
& (Join-Path $PSScriptRoot 'Build-UTPackage.ps1') -Package DDFilm
