//=============================================================================
// SoccerClubPack - base class for optional club packs.
//
// A club pack lives in its own package (e.g. MyClubs.u with "class MyClubs extends SoccerClubPack") and is
// loaded with ?ClubPack=MyClubs.MyClubs. It can add clubs (name, HUD colours, which UT team skin they wear),
// squads (names and shirt numbers per formation slot), default fixtures for certain maps and a match
// subtitle. Everything it does not answer falls back to the built-in sides. Rebuild a pack after every
// UTSoccer.u build: UT refuses a package compiled against an older UTSoccer.u, and the game then runs
// without it (a WARN line in the log).
//=============================================================================
class SoccerClubPack extends Info;

var bool bNoGoreByDefault;      // a pack can turn gibs off unless the URL says ?Gore=1

// Home/away codes when the URL names none (MapName is upper case). Return true if set.
function bool DefaultClubs(string MapName, out string Home, out string Away)
{
	return false;
}

// Code is upper case. Kit = the UT team skin colour: RED, BLU, GRN or GLD.
function bool ClubInfo(string Code, out string FullName, out string Kit, out byte R, out byte G, out byte B,
	out byte TxtR, out byte TxtG, out byte TxtB)
{
	return false;
}

// Role: 0 GK, 1 LB, 2 LCB, 3 RCB, 4 RB, 5 LCM, 6 CDM, 7 RCM, 8 LW, 9 ST, 10 RW
function bool SquadPlayer(string Code, int Role, out string PlayerName, out int ShirtNumber)
{
	return false;
}

// Banner line under the kick-off title; "" keeps the default.
function string Subtitle(string HomeCode, string AwayCode, string MapName)
{
	return "";
}

defaultproperties
{
	bHidden=True
}
