<#
.SYNOPSIS
  Build the UT99 Soccer Show mod package ut\UTSoccer (UTSoccer.u) with UT's compiler.
.NOTES
  Thin wrapper around Build-UTPackage.ps1 (UT is stopped if running; the previous UTSoccer.u is restored when the
  build fails; ut\UTSoccer.int goes into System so the game type shows up in Start Practice Session / Host Game).
  -Plugins: package folders kept outside this repo (e.g. a private club pack: <dir>\MyClubs\Classes\*.uc). Each is
  copied next to UTSoccer and rebuilt with it (a plugin must be rebuilt after every UTSoccer.u build). Their .u stays
  in the UT System folder only.
#>
param([string[]]$Plugins = @())
& (Join-Path $PSScriptRoot 'Build-UTPackage.ps1') -Package UTSoccer -Plugins $Plugins
