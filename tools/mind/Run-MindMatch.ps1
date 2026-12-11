<#
.SYNOPSIS
  Play an offline bot match with the DDMind logger, record it as a demo and save the bot-mind log next to it
  (docs/INSIDE-THE-MIND.md). The game owns the screen while this runs.
.DESCRIPTION
  Joins as a real player (an offline match waits for Fire), adds the -Named bots first (addbotnamed: names from the
  [Botpack.ChallengeBotInfo] roster in User.ini), then -Bots more, starts the match, suicides and stays dead, records
  with demorec and stops after -Seconds. Writes <OutDir>\<Name>.dem and <OutDir>\<Name>.mind.log.
  Team games: each new bot joins the smaller team (ties go to red, where the dead player is), so the first two named
  bots end up on opposite teams.
.EXAMPLE
  .\Run-MindMatch.ps1 -Map CTF-Face -Named Loque,Xan -Bots 6 -Seconds 300 -Name face-4v4
  .\Run-MindMatch.ps1 -Map DM-Deck16][ -Game DM -Named Loque,Xan -Seconds 180 -Name deck-duel
#>
param([Parameter(Mandatory)][string]$Map, [ValidateSet('CTF', 'DM')][string]$Game = 'CTF',
      [string[]]$Named = @(), [int]$Bots = 0, [int]$Seconds = 120, [int]$Difficulty = 6,
      [string]$Mutators = 'DDMind.DDMind', [Parameter(Mandatory)][string]$Name, [string]$OutDir)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot '..\UTDirector.psm1') -Force
. (Join-Path $PSScriptRoot '..\DDConfig.ps1')
if (-not $OutDir) { $OutDir = Join-Path $PSScriptRoot '..\..\recordings\mind' }
New-Item -ItemType Directory -Force $OutDir | Out-Null
$OutDir = (Resolve-Path -LiteralPath $OutDir).Path
$sys = Join-Path $DDUT 'System'
if (Get-UTProcess) { Stop-UT }
Clear-UTRunningMarker   # a leftover System\Running.ini opens the "Recovery Mode" wizard instead of the match
Sync-UTBinding
$log = Join-Path $sys 'UnrealTournament.log'
$gameClass = @{ CTF = 'Botpack.CTFGame'; DM = 'Botpack.DeathMatchPlus' }[$Game]
# braces everywhere: "?" is a legal character in PowerShell variable names ("$x?Game" is one variable)
$url = "${Map}?Game=${gameClass}?GoalTeamScore=0?FragLimit=0?TimeLimit=0" +
       "?OverrideClass=Botpack.TMale1?Class=Botpack.TMale1?Team=0?Mutator=${Mutators}"
$p = Start-Process (Join-Path $sys 'UnrealTournament.exe') -ArgumentList $url, '-FORCELOGFLUSH' -WorkingDirectory $sys -PassThru
Register-UTProcess $p
$sw = [Diagnostics.Stopwatch]::StartNew()
while ($sw.Elapsed.TotalSeconds -lt 60) {
    $p.Refresh()
    if ($p.HasExited) { throw 'UT exited during startup' }
    if ($p.MainWindowTitle -like '*Recovery Mode*') { [void](Invoke-UTRecoveryDialog $p); Start-Sleep 2; continue }
    if ((Test-Path $log) -and (Select-String -LiteralPath $log -Pattern "Bringing Level $([regex]::Escape($Map))" -Quiet)) { break }
    Start-Sleep 1
}
Start-Sleep 4
Send-UTCommand 'slomo 1' -SettleMs 300       # a scan's saved game speed may still be in the ini
# bot skill comes from the roster's Difficulty (User.ini), NOT from ?Difficulty= in the URL; "set" changes it for this
# session only (nothing saves it unless bAdjustSkill is on). 0-3 novice, 4-7 = skill 0-3 (6 = Inhuman, 7 = Godlike)
Send-UTCommand "set Botpack.ChallengeBotInfo Difficulty $Difficulty" -SettleMs 300
foreach ($b in $Named) { Send-UTCommand "addbotnamed $b" -SettleMs 800 }
if ($Bots -gt 0) { Send-UTCommand "addbots $Bots" -SettleMs 1000 }
Send-UTCommand 'fire' -SettleMs 1500
Send-UTCommand 'suicide' -SettleMs 500
Start-Sleep 3
$demo = Join-Path $OutDir "$Name.dem"
Send-UTCommand ('demorec ' + ((Get-UTRelativePath $sys $demo) -replace '\.dem$', '')) -SettleMs 500
Send-UTCommand 'behindview 1', 'viewclass Bot' -SettleMs 300
Start-Sleep $Seconds
Send-UTCommand 'stopdemo' -SettleMs 1500
Stop-UT
$mind = Join-Path $OutDir "$Name.mind.log"
Select-String -LiteralPath $log -Pattern '^DDMind: MIND\|' | ForEach-Object { $_.Line.Substring(8) } |
    Set-Content -LiteralPath $mind -Encoding UTF8
$lines = @(Get-Content -LiteralPath $mind)
[pscustomobject]@{
    demo   = $demo
    mind   = $mind
    lines  = $lines.Count
    bots   = (($lines | Where-Object { $_ -like 'MIND|BOT|*' } | ForEach-Object { ($_ -split 'name=')[-1] }) | Sort-Object -Unique) -join ', '
    kills  = @($lines | Where-Object { $_ -like 'MIND|KILL|*' }).Count
    states = @($lines | Where-Object { $_ -like 'MIND|STATE|*' }).Count
}
