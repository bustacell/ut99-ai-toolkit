<#
.SYNOPSIS
  Scaffold a new UnrealScript mod package: ut\<Name>\Classes\<Name>.uc and ut\<Name>.int, ready for
  Build-UTPackage.ps1 -Package <Name>.
.DESCRIPTION
  -Kind mutator  : class <Name> extends Mutator, with a log line in PostBeginPlay and a ModifyPlayer hook. The .int
                   line (MetaClass=Engine.Mutator, Description="Title,Help text") lists it under Mutators in
                   Start Practice Session / Host Game.
  -Kind gametype : class <Name> extends Botpack.DeathMatchPlus with GameName, MapPrefix and BeaconName. The .int line
                   (MetaClass=Botpack.TournamentGameInfo) lists it under Game Type; the map list then shows every map
                   whose name starts with "<MapPrefix>-".
  Refuses to overwrite an existing package folder or .int. Writes nothing into the UT folder: the build does that.
.PARAMETER Name
  Package and class name (letters, digits, _; must not clash with a package already in UT's System folder).
.PARAMETER Title
  Name shown in the menu (default: the package name).
.PARAMETER Description
  Mutator help text shown under the list (default: a placeholder to replace).
.PARAMETER MapPrefix
  Game type only: map name prefix without the dash (default DM, so all stock deathmatch maps can be picked).
.PARAMETER Dir
  Folder that gets <Name>\ and <Name>.int (default: ut\ of this repo).
.EXAMPLE
  pwsh -File tools\New-UTMod.ps1 -Name LowGrav -Kind mutator -Title "Low Gravity Plus" -Description "Moon jumps for everyone."
.EXAMPLE
  pwsh -File tools\New-UTMod.ps1 -Name KingOfHill -Kind gametype -Title "King of the Hill" -MapPrefix KOH
#>
param(
    [Parameter(Mandatory)][string]$Name,
    [Parameter(Mandatory)][ValidateSet('mutator', 'gametype')][string]$Kind,
    [string]$Title,
    [string]$Description = 'Describe what this mutator changes.',
    [string]$MapPrefix = 'DM',
    [string]$Dir
)
$ErrorActionPreference = 'Stop'
if ($Name -notmatch '^[A-Za-z_][A-Za-z0-9_]{0,40}$') { throw "invalid name '$Name' (letters, digits, _; starts with a letter)" }
if ($MapPrefix -notmatch '^[A-Za-z0-9]+$') { throw "invalid map prefix '$MapPrefix' (letters and digits, no dash)" }
if (-not $Title) { $Title = $Name }
foreach ($t in $Title, $Description) { if ($t -match '["\r\n]') { throw 'title and description must not contain quotes or line breaks' } }
if ($Title -match ',') { throw 'the title must not contain a comma (the .int Description is "Title,Help text")' }
$root = Split-Path -Parent $PSScriptRoot
if (-not $Dir) { $Dir = Join-Path $root 'ut' }
$pkgDir = Join-Path $Dir $Name
$int = Join-Path $Dir "$Name.int"
if (Test-Path -LiteralPath $pkgDir) { throw "$pkgDir already exists" }
if (Test-Path -LiteralPath $int) { throw "$int already exists" }
# a name that UT already has would load the wrong package
$cfgFile = Join-Path $root 'config.json'
if (Test-Path -LiteralPath $cfgFile) {
    . (Join-Path $PSScriptRoot 'DDConfig.ps1')
    foreach ($ext in '.u', '.utx', '.uax', '.umx') {
        foreach ($sub in 'System', 'Textures', 'Sounds', 'Music') {
            if (Test-Path -LiteralPath (Join-Path $DDUT "$sub\$Name$ext")) { throw "UT already has a package called $Name ($sub\$Name$ext): pick another name" }
        }
    }
}

if ($Kind -eq 'mutator') {
    $uc = @"
//=============================================================================
// $Name - $Title
// $Description
// Built with tools\Build-UTPackage.ps1 -Package $Name. Test: Start Practice Session > Mutators > $Title.
//=============================================================================
class $Name extends Mutator;

function PostBeginPlay()
{
	Super.PostBeginPlay();
	Log("$Name loaded in" @ Level.Game.Class);
}

// called for every player and bot when it (re)spawns
function ModifyPlayer(Pawn Other)
{
	// change Other here, e.g. Other.JumpZ = Other.Default.JumpZ * 2;
	Super.ModifyPlayer(Other);   // keep the chain: the next mutator gets its turn
}

defaultproperties
{
}
"@
    $line = "Object=(Name=$Name.$Name,Class=Class,MetaClass=Engine.Mutator,Description=`"$Title,$Description`")"
} else {
    $uc = @"
//=============================================================================
// $Name - $Title
// Built with tools\Build-UTPackage.ps1 -Package $Name. Test: Start Practice Session > Game Type > $Title
// (maps named $MapPrefix-*).
//=============================================================================
class $Name extends DeathMatchPlus;

event InitGame(string Options, out string Error)
{
	Super.InitGame(Options, Error);
	Log("$Name started, options" @ Options);
}

defaultproperties
{
	GameName="$Title"
	MapPrefix="$MapPrefix"
	BeaconName="$MapPrefix"
}
"@
    $line = "Object=(Name=$Name.$Name,Class=Class,MetaClass=Botpack.TournamentGameInfo)"
}
New-Item -ItemType Directory -Force (Join-Path $pkgDir 'Classes') | Out-Null
[IO.File]::WriteAllText((Join-Path $pkgDir "Classes\$Name.uc"), ($uc -replace "`r?`n", "`r`n"), [Text.Encoding]::ASCII)
[IO.File]::WriteAllText($int, "[Public]`r`n$line`r`n", [Text.Encoding]::ASCII)
"created $pkgDir\Classes\$Name.uc"
"created $int"
"next: pwsh -File tools\Build-UTPackage.ps1 -Package $Name"
