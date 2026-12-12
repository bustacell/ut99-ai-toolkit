<#
.SYNOPSIS
  Build the bot-mind logger package ut\DDMind (DDMind.u) with UT's compiler. DemoDirector.u is not touched.
.NOTES
  Thin wrapper around Build-UTPackage.ps1 (UT is stopped if running; the previous DDMind.u is restored when the build
  fails). The package stays in System so a bot match can load the mutator with ?Mutator=DDMind.DDMind (see
  docs/INSIDE-THE-MIND.md).
#>
& (Join-Path $PSScriptRoot 'Build-UTPackage.ps1') -Package DDMind
