//=============================================================================
// SoccerKits - Full UT99 Chaos Legends Pool (Totally Randomized Per Match!)
//   - 28 iconic UT99 warriors across Male/Female Soldiers, Commandos, Skaarj
//     Hybrids, Nali WarCow, AtomicCow & Xan Kriegor (random GKs & attackers!)
//   - Team-colored Xan head (BossSkins.boss4T_<ColIdx> matches body color!)
//   - Returns authentic UT99 HUD Face Portrait Texture (*5<Face>) for the
//     classic red-bordered left-side UT99 Kill Feed!
//=============================================================================
class SoccerKits extends Object;

var string CharDefs[75];

static function byte GetTeamColorIndex(int TeamNum, string ClubCode)
{
	if (ClubCode ~= "GLD" || ClubCode ~= "GOLD" || ClubCode ~= "YEL")
		return 3;  // UT99 gold team skin
	if (ClubCode ~= "RED")
		return 0;
	if (ClubCode ~= "BLU" || ClubCode ~= "BLUE")
		return 1;
	if (ClubCode ~= "GRN" || ClubCode ~= "GREEN")
		return 2;

	if (TeamNum == 0)
		return 0;  // Default Home = Red
	return 1;      // Default Away = Blue
}

static function bool ApplyXanArmor(SoccerBot B, byte ColIdx, out Texture OutPortrait)
{
	local Mesh BossM;
	local string Suffix;
	local int i;

	if (B == None)
		return false;

	BossM = Mesh(DynamicLoadObject("Botpack.Boss", class'Mesh'));
	if (BossM != None)
		B.Mesh = BossM;

	for (i = 0; i < 8; i++)
		B.MultiSkins[i] = None;

	Suffix = "T_" $ ColIdx;
	B.MultiSkins[0] = Texture(DynamicLoadObject("BossSkins.boss1" $ Suffix, class'Texture'));
	B.MultiSkins[1] = Texture(DynamicLoadObject("BossSkins.boss2" $ Suffix, class'Texture'));
	B.MultiSkins[2] = Texture(DynamicLoadObject("BossSkins.boss3" $ Suffix, class'Texture'));
	// Team-colored Xan helmet & head (Boss4T_0/1/2/3 — matches body armor color!)
	B.MultiSkins[3] = Texture(DynamicLoadObject("BossSkins.boss4" $ Suffix, class'Texture'));
	B.DrawScale = 1.05;
	B.SoccerVoice = class<ChallengeVoicePack>(DynamicLoadObject("Botpack.VoiceBotBoss", class'Class', true));
	OutPortrait = Texture(DynamicLoadObject("BossSkins.Boss5Xan", class'Texture'));
	return true;
}

static function bool ApplyBotArchetype(SoccerBot B, string BotClassPath, string SkinName, string FaceName, string PortraitPath, byte TeamCol, float Scale, out Texture OutPortrait)
{
	local class<Bot> BC;
	local int i, Dot;
	local string SkinItem, FaceItem;

	// UT builds the face texture itself as <package>.<skin><n><face> (TournamentPlayer.SetMultiSkin), so it wants
	// "SoldierSkins.Malcom", not "SoldierSkins.blkt4Malcom": a full name fails and leaves the skin's default face
	// (wrong person under the right name and portrait)
	Dot = InStr(FaceName, ".");
	if (Dot > 0)
	{
		SkinItem = Mid(SkinName, InStr(SkinName, ".") + 1);
		FaceItem = Mid(FaceName, Dot + 1);
		if (Len(FaceItem) > Len(SkinItem) + 1 && Caps(Left(FaceItem, Len(SkinItem))) == Caps(SkinItem))
			FaceName = Left(FaceName, Dot + 1) $ Mid(FaceItem, Len(SkinItem) + 1);
	}

	BC = class<Bot>(DynamicLoadObject(BotClassPath, class'Class'));
	if (BC == None || BC.default.Mesh == None)
		return false;

	B.Mesh = BC.default.Mesh;
	B.DrawScale = Scale;
	B.SoccerVoice = class<ChallengeVoicePack>(DynamicLoadObject(BC.default.VoiceType, class'Class', true));
	for (i = 0; i < 8; i++)
		B.MultiSkins[i] = None;

	BC.static.SetMultiSkin(B, SkinName, FaceName, TeamCol);
	if (PortraitPath != "")
		OutPortrait = Texture(DynamicLoadObject(PortraitPath, class'Texture'));
	return true;
}

// 28 Iconic UT99 Legends — Fisher-Yates shuffled every match so ANY bot can be GK, Striker, Defender, etc.!
static function string ApplyLegendById(SoccerBot B, int LegendId, int TeamNum, string ClubCode, out Texture OutPortrait)
{
	local byte ColIdx;
	local bool bOk;
	local string N;

	ColIdx = GetTeamColorIndex(TeamNum, ClubCode);
	OutPortrait = None;
	bOk = false;

	switch (LegendId % 28)
	{
		case 0:  N = "Xan";        bOk = ApplyXanArmor(B, ColIdx, OutPortrait); break;
		case 1:  N = "WarCow";     bOk = ApplyBotArchetype(B, "MultiMesh.TCowBot",    "TCowMeshSkins.warc",  "",                           "TCowMeshSkins.warcowface",    ColIdx, 0.96, OutPortrait); break;
		case 2:  N = "AtomicCow";  bOk = ApplyBotArchetype(B, "MultiMesh.TCowBot",    "TCowMeshSkins.atomic","",                           "TCowMeshSkins.atomiccowface", ColIdx, 0.96, OutPortrait); break;
		case 3:  N = "Luthor";    bOk = ApplyBotArchetype(B, "Botpack.TMale1Bot",    "CommandoSkins.daco",  "CommandoSkins.daco2Luthor",  "CommandoSkins.daco5Luthor",   ColIdx, 1.00, OutPortrait); break;
		case 4:  N = "Malcom";     bOk = ApplyBotArchetype(B, "Botpack.TMale2Bot",    "SoldierSkins.blkt",   "SoldierSkins.blkt4Malcom",   "SoldierSkins.blkt5Malcom",    ColIdx, 1.00, OutPortrait); break;
		case 5:  N = "Brock";      bOk = ApplyBotArchetype(B, "Botpack.TMale2Bot",    "SoldierSkins.sldr",   "SoldierSkins.sldr4Brock",    "SoldierSkins.sldr5Brock",     ColIdx, 1.00, OutPortrait); break;
		case 6:  N = "Lauren";     bOk = ApplyBotArchetype(B, "Botpack.TFemale2Bot",  "SGirlSkins.army",     "SGirlSkins.army4Lauren",     "SGirlSkins.army5Lauren",      ColIdx, 1.00, OutPortrait); break;
		case 7:  N = "Othello";    bOk = ApplyBotArchetype(B, "Botpack.TMale2Bot",    "SoldierSkins.blkt",   "SoldierSkins.blkt4Othello",  "SoldierSkins.blkt5Othello",   ColIdx, 1.00, OutPortrait); break;
		case 8:  N = "Dominator";  bOk = ApplyBotArchetype(B, "MultiMesh.TSkaarjBot", "TSkMSkins.Warr",      "TSkMSkins.Warr2Dominator",   "TSkMSkins.Warr5Dominator",    ColIdx, 1.02, OutPortrait); break;
		case 9:  N = "Berserker";  bOk = ApplyBotArchetype(B, "MultiMesh.TSkaarjBot", "TSkMSkins.Warr",      "TSkMSkins.Warr2Berserker",   "TSkMSkins.Warr5Berserker",    ColIdx, 1.02, OutPortrait); break;
		case 10: N = "Skrilax";    bOk = ApplyBotArchetype(B, "MultiMesh.TSkaarjBot", "TSkMSkins.PitF",      "TSkMSkins.PitF2Skrilax",     "TSkMSkins.PitF5Skrilax",      ColIdx, 1.02, OutPortrait); break;
		case 11: N = "Guardian";   bOk = ApplyBotArchetype(B, "MultiMesh.TSkaarjBot", "TSkMSkins.Warr",      "TSkMSkins.Warr2Guardian",    "TSkMSkins.Warr5Guardian",     ColIdx, 1.02, OutPortrait); break;
		case 12: N = "Firewall";   bOk = ApplyBotArchetype(B, "MultiMesh.TSkaarjBot", "TSkMSkins.MekS",      "TSkMSkins.MekS2Firewall",    "TSkMSkins.MekS5Firewall",     ColIdx, 1.02, OutPortrait); break;
		case 13: N = "Blake";      bOk = ApplyBotArchetype(B, "Botpack.TMale1Bot",    "CommandoSkins.cmdo",  "CommandoSkins.cmdo2Blake",   "CommandoSkins.cmdo5Blake",    ColIdx, 1.00, OutPortrait); break;
		case 14: N = "Boris";      bOk = ApplyBotArchetype(B, "Botpack.TMale1Bot",    "CommandoSkins.daco",  "CommandoSkins.daco2Boris",   "CommandoSkins.daco5Boris",    ColIdx, 1.00, OutPortrait); break;
		case 15: N = "Kragoth";    bOk = ApplyBotArchetype(B, "Botpack.TMale1Bot",    "CommandoSkins.goth",  "CommandoSkins.goth2Kragoth", "CommandoSkins.goth5Kragoth",  ColIdx, 1.00, OutPortrait); break;
		case 16: N = "Malakai";    bOk = ApplyBotArchetype(B, "Botpack.TMale1Bot",    "CommandoSkins.goth",  "CommandoSkins.goth2Malakai", "CommandoSkins.goth5Malakai",  ColIdx, 1.00, OutPortrait); break;
		case 17: N = "Drake";      bOk = ApplyBotArchetype(B, "Botpack.TMale2Bot",    "SoldierSkins.Gard",   "SoldierSkins.Gard4Drake",    "SoldierSkins.Gard5Drake",     ColIdx, 1.00, OutPortrait); break;
		case 18: N = "Wraith";     bOk = ApplyBotArchetype(B, "Botpack.TMale2Bot",    "SoldierSkins.Gard",   "SoldierSkins.Gard4Wraith",   "SoldierSkins.Gard5Wraith",    ColIdx, 1.00, OutPortrait); break;
		case 19: N = "Arkon";      bOk = ApplyBotArchetype(B, "Botpack.TMale2Bot",    "SoldierSkins.RawS",   "SoldierSkins.RawS4Arkon",    "SoldierSkins.RawS5Arkon",     ColIdx, 1.00, OutPortrait); break;
		case 20: N = "Slain";      bOk = ApplyBotArchetype(B, "Botpack.TMale2Bot",    "SoldierSkins.RawS",   "SoldierSkins.RawS4Slain",    "SoldierSkins.RawS5Slain",     ColIdx, 1.00, OutPortrait); break;
		case 21: N = "Riker";      bOk = ApplyBotArchetype(B, "Botpack.TMale2Bot",    "SoldierSkins.blkt",   "SoldierSkins.blkt4Riker",    "SoldierSkins.blkt5Riker",     ColIdx, 1.00, OutPortrait); break;
		case 22: N = "Ivana";      bOk = ApplyBotArchetype(B, "Botpack.TFemale1Bot",  "FCommandoSkins.cmdo", "FCommandoSkins.cmdo4ivana",  "FCommandoSkins.cmdo5ivana",   ColIdx, 1.00, OutPortrait); break;
		case 23: N = "Nikita";     bOk = ApplyBotArchetype(B, "Botpack.TFemale1Bot",  "FCommandoSkins.cmdo", "FCommandoSkins.cmdo4nikita", "FCommandoSkins.cmdo5nikita",  ColIdx, 1.00, OutPortrait); break;
		case 24: N = "Cryss";      bOk = ApplyBotArchetype(B, "Botpack.TFemale1Bot",  "FCommandoSkins.goth", "FCommandoSkins.goth4Cryss",  "FCommandoSkins.goth5Cryss",   ColIdx, 1.00, OutPortrait); break;
		case 25: N = "Visse";      bOk = ApplyBotArchetype(B, "Botpack.TFemale1Bot",  "FCommandoSkins.goth", "FCommandoSkins.goth4Visse",  "FCommandoSkins.goth5Visse",   ColIdx, 1.00, OutPortrait); break;
		case 26: N = "Risa";       bOk = ApplyBotArchetype(B, "Botpack.TFemale2Bot",  "SGirlSkins.Garf",     "SGirlSkins.Garf4Risa",       "SGirlSkins.Garf5Risa",        ColIdx, 1.00, OutPortrait); break;
		default: N = "Athena";     bOk = ApplyBotArchetype(B, "Botpack.TFemale2Bot",  "SGirlSkins.Venm",     "SGirlSkins.Venm4Athena",     "SGirlSkins.Venm5Athena",      ColIdx, 1.00, OutPortrait); break;
	}

	if (!bOk)
	{
		B.Mesh = class'Botpack.TMale2Bot'.default.Mesh;
		B.DrawScale = 1.0;
		class'Botpack.TMale2Bot'.static.SetMultiSkin(B, "SoldierSkins.sldr", "", ColIdx);
		OutPortrait = Texture(DynamicLoadObject("SoldierSkins.sldr5Brock", class'Texture'));
	}
	return N;
}

// ---- Character table: every UT99 bot face that has its own face texture, plus the Skaarj, cows and Xan ----------
// Entry: Name|BotClass|Package.Skin|Package.Face|Package.Portrait, or Name|#<legend id> for the special models.
// Used for the random squads and for named squads (?HomeSquad= / ?AwaySquad=, see SoccerGame).
static function int CharCount()
{
	return 75;
}

static function string CharName(int i)
{
	local string D;
	D = default.CharDefs[i];
	return Left(D, InStr(D, "|"));
}

static function int FindChar(string N)
{
	local int i;
	for (i = 0; i < CharCount(); i++)
		if (CharName(i) ~= N)
			return i;
	return -1;
}

static function string NextField(out string S)
{
	local int p;
	local string F;
	p = InStr(S, "|");
	if (p < 0)
	{
		F = S;
		S = "";
		return F;
	}
	F = Left(S, p);
	S = Mid(S, p + 1);
	return F;
}

static function string ApplyCharacter(SoccerBot B, int Idx, int TeamNum, string ClubCode, out Texture OutPortrait)
{
	local string D, N, BotClass, Skin, Face, Portrait;
	local byte ColIdx;

	D = default.CharDefs[Idx];
	N = NextField(D);
	BotClass = NextField(D);
	if (Left(BotClass, 1) == "#")
	{
		ApplyLegendById(B, int(Mid(BotClass, 1)), TeamNum, ClubCode, OutPortrait);
		return N;
	}
	Skin = NextField(D);
	Face = NextField(D);
	Portrait = NextField(D);
	ColIdx = GetTeamColorIndex(TeamNum, ClubCode);
	OutPortrait = None;
	if (!ApplyBotArchetype(B, BotClass, Skin, Face, Portrait, ColIdx, 1.0, OutPortrait))
	{
		B.Mesh = class'Botpack.TMale2Bot'.default.Mesh;
		class'Botpack.TMale2Bot'.static.SetMultiSkin(B, "SoldierSkins.sldr", "", ColIdx);
	}
	return N;
}

defaultproperties
{
	CharDefs(0)="Blake|Botpack.TMale1Bot|CommandoSkins.cmdo|CommandoSkins.Blake|CommandoSkins.cmdo5Blake"
	CharDefs(1)="Gorn|Botpack.TMale1Bot|CommandoSkins.cmdo|CommandoSkins.Gorn|CommandoSkins.cmdo5Gorn"
	CharDefs(2)="Nickolai|Botpack.TMale1Bot|CommandoSkins.cmdo|CommandoSkins.Nickolai|CommandoSkins.cmdo5Nickolai"
	CharDefs(3)="Whitman|Botpack.TMale1Bot|CommandoSkins.cmdo|CommandoSkins.Whitman|CommandoSkins.cmdo5Whitman"
	CharDefs(4)="Boris|Botpack.TMale1Bot|CommandoSkins.daco|CommandoSkins.Boris|CommandoSkins.daco5Boris"
	CharDefs(5)="Graves|Botpack.TMale1Bot|CommandoSkins.daco|CommandoSkins.Graves|CommandoSkins.daco5Graves"
	CharDefs(6)="Luthor|Botpack.TMale1Bot|CommandoSkins.daco|CommandoSkins.Luthor|CommandoSkins.daco5Luthor"
	CharDefs(7)="Ramirez|Botpack.TMale1Bot|CommandoSkins.daco|CommandoSkins.Ramirez|CommandoSkins.daco5Ramirez"
	CharDefs(8)="Grail|Botpack.TMale1Bot|CommandoSkins.goth|CommandoSkins.Grail|CommandoSkins.goth5Grail"
	CharDefs(9)="Kragoth|Botpack.TMale1Bot|CommandoSkins.goth|CommandoSkins.Kragoth|CommandoSkins.goth5Kragoth"
	CharDefs(10)="Malakai|Botpack.TMale1Bot|CommandoSkins.goth|CommandoSkins.Malakai|CommandoSkins.goth5Malakai"
	CharDefs(11)="Necroth|Botpack.TMale1Bot|CommandoSkins.goth|CommandoSkins.Necrotic|CommandoSkins.goth5Necrotic"
	CharDefs(12)="Indina|Botpack.TFemale1Bot|FCommandoSkins.aphe|FCommandoSkins.Indina|FCommandoSkins.aphe5Indina"
	CharDefs(13)="Portia|Botpack.TFemale1Bot|FCommandoSkins.aphe|FCommandoSkins.Portia|FCommandoSkins.aphe5Portia"
	CharDefs(14)="Anna|Botpack.TFemale1Bot|FCommandoSkins.cmdo|FCommandoSkins.Anna|FCommandoSkins.cmdo5Anna"
	CharDefs(15)="Ivana|Botpack.TFemale1Bot|FCommandoSkins.cmdo|FCommandoSkins.Ivana|FCommandoSkins.cmdo5Ivana"
	CharDefs(16)="Nikita|Botpack.TFemale1Bot|FCommandoSkins.cmdo|FCommandoSkins.Nikita|FCommandoSkins.cmdo5Nikita"
	CharDefs(17)="Gromida|Botpack.TFemale1Bot|FCommandoSkins.cmdo|FCommandoSkins.gromida|FCommandoSkins.cmdo5gromida"
	CharDefs(18)="Jayce|Botpack.TFemale1Bot|FCommandoSkins.daco|FCommandoSkins.Jayce|FCommandoSkins.daco5Jayce"
	CharDefs(19)="Kyla|Botpack.TFemale1Bot|FCommandoSkins.daco|FCommandoSkins.Kyla|FCommandoSkins.daco5Kyla"
	CharDefs(20)="Mariana|Botpack.TFemale1Bot|FCommandoSkins.daco|FCommandoSkins.Mariana|FCommandoSkins.daco5Mariana"
	CharDefs(21)="Tanya|Botpack.TFemale1Bot|FCommandoSkins.daco|FCommandoSkins.Tanya|FCommandoSkins.daco5Tanya"
	CharDefs(22)="Cryss|Botpack.TFemale1Bot|FCommandoSkins.goth|FCommandoSkins.Cryss|FCommandoSkins.goth5Cryss"
	CharDefs(23)="Freylis|Botpack.TFemale1Bot|FCommandoSkins.goth|FCommandoSkins.Freylis|FCommandoSkins.goth5Freylis"
	CharDefs(24)="Malise|Botpack.TFemale1Bot|FCommandoSkins.goth|FCommandoSkins.Malise|FCommandoSkins.goth5Malise"
	CharDefs(25)="Visse|Botpack.TFemale1Bot|FCommandoSkins.goth|FCommandoSkins.visse|FCommandoSkins.goth5visse"
	CharDefs(26)="Lauren|Botpack.TFemale2Bot|SGirlSkins.Army|SGirlSkins.Lauren|SGirlSkins.Army5Lauren"
	CharDefs(27)="Rylisa|Botpack.TFemale2Bot|SGirlSkins.Army|SGirlSkins.Rylisa|SGirlSkins.Army5Rylisa"
	CharDefs(28)="Sara|Botpack.TFemale2Bot|SGirlSkins.Army|SGirlSkins.Sara|SGirlSkins.Army5Sara"
	CharDefs(29)="Shyann|Botpack.TFemale2Bot|SGirlSkins.Army|SGirlSkins.Shyann|SGirlSkins.Army5Shyann"
	CharDefs(30)="Isis|Botpack.TFemale2Bot|SGirlSkins.Garf|SGirlSkins.Isis|SGirlSkins.Garf5Isis"
	CharDefs(31)="Risa|Botpack.TFemale2Bot|SGirlSkins.Garf|SGirlSkins.Risa|SGirlSkins.Garf5Risa"
	CharDefs(32)="Tasha|Botpack.TFemale2Bot|SGirlSkins.Garf|SGirlSkins.Tasha|SGirlSkins.Garf5Tasha"
	CharDefs(33)="Vixen|Botpack.TFemale2Bot|SGirlSkins.Garf|SGirlSkins.Vixen|SGirlSkins.Garf5Vixen"
	CharDefs(34)="Athena|Botpack.TFemale2Bot|SGirlSkins.Venm|SGirlSkins.Athena|SGirlSkins.Venm5Athena"
	CharDefs(35)="Cilia|Botpack.TFemale2Bot|SGirlSkins.Venm|SGirlSkins.Cilia|SGirlSkins.Venm5Cilia"
	CharDefs(36)="Sarena|Botpack.TFemale2Bot|SGirlSkins.Venm|SGirlSkins.Sarena|SGirlSkins.Venm5Sarena"
	CharDefs(37)="Tara|Botpack.TFemale2Bot|SGirlSkins.Venm|SGirlSkins.Tara|SGirlSkins.Venm5Tara"
	CharDefs(38)="Zanna|Botpack.TFemale2Bot|SGirlSkins.Venm|SGirlSkins.Zanna|SGirlSkins.Venm5Zanna"
	CharDefs(39)="Azure|Botpack.TFemale2Bot|SGirlSkins.fbth|SGirlSkins.Azure|SGirlSkins.fbth5Azure"
	CharDefs(40)="Annaka|Botpack.TFemale2Bot|SGirlSkins.fbth|SGirlSkins.annaka|SGirlSkins.fbth5annaka"
	CharDefs(41)="Aryss|Botpack.TFemale2Bot|SGirlSkins.fbth|SGirlSkins.aryss|SGirlSkins.fbth5aryss"
	CharDefs(42)="Olga|Botpack.TFemale2Bot|SGirlSkins.fbth|SGirlSkins.olga|SGirlSkins.fbth5olga"
	CharDefs(43)="Ryanna|Botpack.TFemale2Bot|SGirlSkins.fbth|SGirlSkins.ryanna|SGirlSkins.fbth5ryanna"
	CharDefs(44)="Cathode|Botpack.TFemale2Bot|SGirlSkins.fwar|SGirlSkins.Cathode|SGirlSkins.fwar5Cathode"
	CharDefs(45)="Fury|Botpack.TFemale2Bot|SGirlSkins.fwar|SGirlSkins.Fury|SGirlSkins.fwar5Fury"
	CharDefs(46)="Lilith|Botpack.TFemale2Bot|SGirlSkins.fwar|SGirlSkins.Lilith|SGirlSkins.fwar5Lilith"
	CharDefs(47)="Drake|Botpack.TMale2Bot|SoldierSkins.Gard|SoldierSkins.Drake|SoldierSkins.Gard5Drake"
	CharDefs(48)="Ivan|Botpack.TMale2Bot|SoldierSkins.Gard|SoldierSkins.Ivan|SoldierSkins.Gard5Ivan"
	CharDefs(49)="Radkin|Botpack.TMale2Bot|SoldierSkins.Gard|SoldierSkins.Radkin|SoldierSkins.Gard5Radkin"
	CharDefs(50)="Von|Botpack.TMale2Bot|SoldierSkins.Gard|SoldierSkins.Von|SoldierSkins.Gard5Von"
	CharDefs(51)="Wraith|Botpack.TMale2Bot|SoldierSkins.Gard|SoldierSkins.Wraith|SoldierSkins.Gard5Wraith"
	CharDefs(52)="Arkon|Botpack.TMale2Bot|SoldierSkins.RawS|SoldierSkins.Arkon|SoldierSkins.RawS5Arkon"
	CharDefs(53)="Bruce|Botpack.TMale2Bot|SoldierSkins.RawS|SoldierSkins.Bruce|SoldierSkins.RawS5Bruce"
	CharDefs(54)="Kregore|Botpack.TMale2Bot|SoldierSkins.RawS|SoldierSkins.Kregore|SoldierSkins.RawS5Kregore"
	CharDefs(55)="Manwell|Botpack.TMale2Bot|SoldierSkins.RawS|SoldierSkins.Manwell|SoldierSkins.RawS5Manwell"
	CharDefs(56)="Slain|Botpack.TMale2Bot|SoldierSkins.RawS|SoldierSkins.Slain|SoldierSkins.RawS5Slain"
	CharDefs(57)="Brock|Botpack.TMale2Bot|SoldierSkins.SLDR|SoldierSkins.Brock|SoldierSkins.SLDR5Brock"
	CharDefs(58)="Johnson|Botpack.TMale2Bot|SoldierSkins.SLDR|SoldierSkins.Johnson|SoldierSkins.SLDR5Johnson"
	CharDefs(59)="Harlin|Botpack.TMale2Bot|SoldierSkins.Sldr|SoldierSkins.Harlin|SoldierSkins.Sldr5Harlin"
	CharDefs(60)="Rankin|Botpack.TMale2Bot|SoldierSkins.Sldr|SoldierSkins.Rankin|SoldierSkins.Sldr5Rankin"
	CharDefs(61)="Malcom|Botpack.TMale2Bot|SoldierSkins.blkt|SoldierSkins.Malcom|SoldierSkins.blkt5Malcom"
	CharDefs(62)="Othello|Botpack.TMale2Bot|SoldierSkins.blkt|SoldierSkins.Othello|SoldierSkins.blkt5Othello"
	CharDefs(63)="Riker|Botpack.TMale2Bot|SoldierSkins.blkt|SoldierSkins.Riker|SoldierSkins.blkt5Riker"
	CharDefs(64)="Matrix|Botpack.TMale2Bot|SoldierSkins.hkil|SoldierSkins.Matrix|SoldierSkins.hkil5Matrix"
	CharDefs(65)="Tensor|Botpack.TMale2Bot|SoldierSkins.hkil|SoldierSkins.Tensor|SoldierSkins.hkil5Tensor"
	CharDefs(66)="Vector|Botpack.TMale2Bot|SoldierSkins.hkil|SoldierSkins.Vector|SoldierSkins.hkil5Vector"
	CharDefs(67)="Xan|#0"
	CharDefs(68)="WarCow|#1"
	CharDefs(69)="AtomicCow|#2"
	CharDefs(70)="Dominator|#8"
	CharDefs(71)="Berserker|#9"
	CharDefs(72)="Skrilax|#10"
	CharDefs(73)="Guardian|#11"
	CharDefs(74)="Firewall|#12"
}
