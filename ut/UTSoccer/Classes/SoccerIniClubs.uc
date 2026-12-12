//=============================================================================
// SoccerIniClubs - a club pack that reads its clubs from System\UTSoccerClubs.ini, so new clubs, squads and
// stadium fixtures need no compiling:  ?ClubPack=UTSoccer.SoccerIniClubs
//
//   [UTSoccer.SoccerIniClubs]
//   bNoGoreFromIni=False                                        True = gibs off unless ?Gore=1
//   Clubs[0]=CODE|FULL NAME|KIT|R,G,B|TextR,TextG,TextB        KIT = UT team skin: RED, BLU, GRN or GLD
//   Squads[0]=CODE|1 Keeper|2 Name|...                          11 entries "number name" in role order:
//                                                               GK LB LCB RCB RB LCM CDM RCM LW ST RW
//   Venues[0]=MAPNAME|HOME|AWAY|Subtitle on that map            the fixture when the URL names no clubs
//   Rivalries[0]=CODE|CODE|Name of the derby                    shown on any map, either way round
//
// The file lives in the UT install (not in this repo). Map names are compared in upper case.
//=============================================================================
class SoccerIniClubs extends SoccerClubPack config(UTSoccerClubs);

var config string Clubs[64];
var config string Squads[64];
var config string Venues[32];
var config string Rivalries[32];
var config bool bNoGoreFromIni;

function PostBeginPlay()
{
	Super.PostBeginPlay();
	bNoGoreByDefault = bNoGoreFromIni;
}

// N-th field (0-based) of a "|"-separated line, trimmed of outer spaces
static function string Field(string S, int N, optional string Delim)
{
	local int i, p;

	if (Delim == "")
		Delim = "|";
	for (i = 0; i < N; i++)
	{
		p = InStr(S, Delim);
		if (p < 0)
			return "";
		S = Mid(S, p + Len(Delim));
	}
	p = InStr(S, Delim);
	if (p >= 0)
		S = Left(S, p);
	while (Left(S, 1) == " ")
		S = Mid(S, 1);
	while (Right(S, 1) == " ")
		S = Left(S, Len(S) - 1);
	return S;
}

function bool DefaultClubs(string MapName, out string Home, out string Away)
{
	local int i;

	for (i = 0; i < ArrayCount(Venues); i++)
		if (Venues[i] != "" && Caps(Field(Venues[i], 0)) == MapName)
		{
			Home = Caps(Field(Venues[i], 1));
			Away = Caps(Field(Venues[i], 2));
			return Home != "" && Away != "";
		}
	return false;
}

function bool ClubInfo(string Code, out string FullName, out string Kit, out byte R, out byte G, out byte B,
	out byte TxtR, out byte TxtG, out byte TxtB)
{
	local int i;
	local string C, T;

	for (i = 0; i < ArrayCount(Clubs); i++)
	{
		if (Clubs[i] == "" || Caps(Field(Clubs[i], 0)) != Code)
			continue;
		FullName = Field(Clubs[i], 1);
		Kit = Caps(Field(Clubs[i], 2));
		C = Field(Clubs[i], 3);
		T = Field(Clubs[i], 4);
		R = byte(Field(C, 0, ",")); G = byte(Field(C, 1, ",")); B = byte(Field(C, 2, ","));
		if (T == "")
			T = "255,255,255";
		TxtR = byte(Field(T, 0, ",")); TxtG = byte(Field(T, 1, ",")); TxtB = byte(Field(T, 2, ","));
		return true;
	}
	return false;
}

function bool SquadPlayer(string Code, int Role, out string PlayerName, out int ShirtNumber)
{
	local int i, p;
	local string E;

	for (i = 0; i < ArrayCount(Squads); i++)
	{
		if (Squads[i] == "" || Caps(Field(Squads[i], 0)) != Code)
			continue;
		E = Field(Squads[i], Role + 1);
		if (E == "")
			return false;
		p = InStr(E, " ");
		if (p > 0 && int(Left(E, p)) > 0)
		{
			ShirtNumber = int(Left(E, p));
			PlayerName = Mid(E, p + 1);
		}
		else
		{
			ShirtNumber = Role + 1;
			PlayerName = E;
		}
		return true;
	}
	return false;
}

function string Subtitle(string HomeCode, string AwayCode, string MapName)
{
	local int i;
	local string S, A, B, V;

	for (i = 0; i < ArrayCount(Rivalries); i++)
	{
		if (Rivalries[i] == "")
			continue;
		A = Caps(Field(Rivalries[i], 0));
		B = Caps(Field(Rivalries[i], 1));
		if ((A == HomeCode && B == AwayCode) || (A == AwayCode && B == HomeCode))
		{
			S = Field(Rivalries[i], 2);
			break;
		}
	}
	for (i = 0; i < ArrayCount(Venues); i++)
		if (Venues[i] != "" && Caps(Field(Venues[i], 0)) == MapName)
		{
			V = Field(Venues[i], 3);
			break;
		}
	if (S != "" && V != "")
		return S $ "  -  " $ V;
	return S $ V;
}

defaultproperties
{
}
