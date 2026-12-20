//=============================================================================
// DDFilmMut - bot film, the match side (tools\mapgen\Film-Map.ps1, skill bot-film).
//
//   DM-Deck16][?Game=Botpack.DeathMatchPlus?OverrideClass=DDFilm.DDFilmSpectator?Mutator=DDFilm.DDFilmMut
//   ?FilmTime=<game seconds> ?FilmBots=<n> ?FilmSkill=<0..7, 7 = Godlike> ?FilmPov=<0..1 share of first-person shots>
//   ?FilmSettle=<seconds before the first cut> ?FilmSpeed=<0.1..1, the whole game slower>
// Sets the number and skill of the bots (the match starts by itself: the only human is a spectator) and writes every
// kill to the log on the same clock as the director's cuts (DDFilmSpectator):
//   ForgeFilm kill <seconds since rolling> <killer|victim|off> <killer name> > <victim name>
// killer / victim: the bot on camera made the kill / died; off: away from the camera. Suicides, falls and team kills
// are left out. The line format is shared with the other UT toolkits, so film_pick.py reads them all.
//=============================================================================
class DDFilmMut extends Mutator;

var bool bReady;
var DDFilmSpectator Cam;

static function string OptionOf(string URL, string Key, string Def)
{
	local int i;
	local string S;

	i = InStr(Caps(URL), "?" $ Caps(Key) $ "=");
	if (i < 0)
		return Def;
	S = Mid(URL, i + Len(Key) + 2);
	i = InStr(S, "?");
	if (i >= 0)
		S = Left(S, i);
	return S;
}

// every tick: the director; the first one sets the match up, after the game read its ini values, before its first timer adds bots
function Tick(float Delta)
{
	local DeathMatchPlus G;
	local string URL;

	if (bReady)
	{
		if (Cam != None)
			Cam.FilmTick();
		return;
	}
	bReady = true;
	G = DeathMatchPlus(Level.Game);
	if (G == None)
	{
		Log("ForgeFilm: this game type has no bots (" $ Level.Game.Class $ ")");
		return;
	}
	URL = Level.GetLocalURL();
	G.RemainingBots = Clamp(int(OptionOf(URL, "FilmBots", "6")), 2, 16);
	if (G.BotConfig != None)
	{
		G.BotConfig.bAdjustSkill = false;
		G.BotConfig.bRandomOrder = true;        // other faces in every take
		G.BotConfig.Difficulty = Clamp(int(OptionOf(URL, "FilmSkill", "6")), 0, 7);
	}
	Log("ForgeFilm: " $ G.RemainingBots $ " bots, game " $ G.Class);
}

function ScoreKill(Pawn Killer, Pawn Other)
{
	local string Who;

	if (Cam != None && Cam.FilmStart > 0 && Killer != None && Other != None && Killer != Other
		&& Killer.PlayerReplicationInfo != None && Other.PlayerReplicationInfo != None
		&& !(Level.Game.bTeamGame && Killer.PlayerReplicationInfo.Team == Other.PlayerReplicationInfo.Team))
	{
		Who = "off";
		if (Killer == Cam.Cur && Cam.DeadAt == 0)
		{
			Who = "killer";
			Cam.KillAt = Level.TimeSeconds;
		}
		else if (Other == Cam.Cur && Cam.DeadAt == 0)
			Who = "victim";
		Log("ForgeFilm kill " $ (Level.TimeSeconds - Cam.FilmStart) $ " " $ Who $ " "
			$ Killer.PlayerReplicationInfo.PlayerName $ " > " $ Other.PlayerReplicationInfo.PlayerName);
	}
	Super.ScoreKill(Killer, Other);
}

defaultproperties
{
}
