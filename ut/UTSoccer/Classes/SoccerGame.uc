//=============================================================================
// SoccerGame - 11v11 UT99 Soccer Match GameInfo (2x 2:00 halves = 90' clock,
// 50/50 anti-bias symmetric bot update order, full football rules: throw-ins,
// corners, goal kicks, fouls & yellow cards, free kicks with wall, penalties,
// offside detection, UT announcer crossover flair, and match telemetry).
// Launch: SOC-PitchArena?Game=UTSoccer.SoccerGame[?HalfSeconds=120]
//=============================================================================
class SoccerGame extends TeamGamePlus;

var SoccerBall Ball;
var SoccerBot AllBots[24];
var int SoccerBotCount;

// Match phases:
//   0 = PreMatch Stadium Flyover & Starting XI Lineup Intro!
//   1 = Kickoff countdown
//   2 = Playing
//   3 = GoalScored celebration
//   4 = HalfTime break
//   5 = FullTime finished
//   6 = Set-Piece setup (Throw-In / Corner / GoalKick / FreeKick / Penalty)
//   7 = Penalty Kick ball in flight
//   8 = Instant Slow-Mo Goal Replay!
//   9 = Penalty Shootout setup
//  10 = Penalty Shootout kick in flight!
var int MatchPhase;
var int CurrentHalf;         // 1 or 2
var bool bSidesSwapped;
var int KickoffTeam;         // 0 = Home, 1 = Away
var float HalfDuration;      // Real seconds per half (default 120s = 2 min)
var int SimSpeed;            // Simulation speed multiplier (?SimSpeed=1..8, exact lockstep substeps!)
var float HalfClock;         // Elapsed real seconds in current half
var float PhaseTimer;
var float IntroProgress;
var bool bLineupWalk;        // starting line-ups walk-past between flyover and kick-off (?Lineup=0 to skip)
var float LineupDur;
var float LineupProgress;
var bool bHoldIntro;         // ?WaitGo=1: hold the flyover until 'socgo' (so a recording catches it whole)
var float HoldTimer;
var int LastGoalKind;        // 0 normal, 1 header, 2 long range
var float LastAnnounceTime;
var SoccerClubPack ClubPack;
// Optional football announcer pack (?Announcer=<package>; not ?Voice=, UT saves that into User.ini as the player
// voice): a sound package with the lines below by name (Goal, Header, Penalty, Shootout, SuddenDeath, Saved,
// WhatASave, OwnGoal, RedCard, KickOff, FinalMinutes, HatTrick, HalfTime, FullTime, ManOfTheMatch, Klassiker,
// RedScores, BlueScores, RedWins, BlueWins, OffThePost). Missing lines are skipped.
var string VoicePkg;
var Sound VGoal, VHeader, VPenalty, VShootout, VSuddenDeath, VSaved, VWhatASave, VOwnGoal, VRedCard, VKickOff;
var Sound VFinalMinutes, VHatTrick, VHalfTime, VFullTime, VMotm, VKlassiker, VRedScores, VBlueScores, VRedWins;
var Sound VBlueWins, VOffPost;
// One queue for announcer lines and bot taunts (a taunt also shows "Name: text" in the UT message panel)
var Sound VoiceQ[6];
var float VoiceQT[6];        // real seconds until the queued line plays
var string VoiceQText[6];
var Texture VoiceQPortrait[6];
var int VoiceQTeam[6];
var bool bSaidSuddenDeath;
var bool bTaunts;            // ?Taunts=0 to switch off: bots shout their UT taunts after frags, goals and in quiet play
// Squads: random from the whole UT99 cast by default; ?HomeSquad= / ?AwaySquad= take a preset (STEEL, LEGION,
// IRONGUARD, BLACKLEGION, RAWSTEEL, THUNDERCRASH, BLOODREAVERS, DARKPHALANX, VENOM, REDCLAW, IRONSKULL) or a
// comma list of names (first one keeps goal); slots left open are filled at random
var string SquadOpt[2];
var int SquadChar[22];
var float QuietReal;         // real seconds since the last line of any kind
// Drama (?Drama=0 to switch off): real slow motion on shots near goal, goals and the final whistle, a live
// goal-line camera for those shots, and a "final minutes" phase in a close game
const PITCH_GOAL_X = 1800.0;
var bool bDrama;
var float DramaDil, DramaHold;      // target time dilation and how long to hold it (real seconds)
var float ShotCamTimer;             // real seconds the live goal-line camera stays on
var int ShotCamSide;                // goal being attacked (+1 / -1)
var float ShotDramaCooldown;
var bool bFinalMinutes;
var string KitCode[2];       // UT team colour the side wears (RED/BLU/GRN/GLD); ClubCode is what the HUD shows     // 0..1 progress of Pre-Match Stadium Flyover
var bool bPlayed30SecWarn;
var int LastCountdownSec;
var bool bFlipTickOrder;     // Alternates every tick for exact 50/50 symmetry!
var bool bEnableReplays;
var bool bEnableIntro;
var bool bPenaltyShootout;   // ?Penalties=1 -> tied match goes to Penalty Shootout!
var bool bForceShootout;     // ?TestShootout=1 -> jump to shootout at FT even if not tied!
var float AmbienceTimer;
var bool bNoGore;            // ?Gore=0 -> no blood, pools or gibs

// Penalty Shootout state (up to 10 rounds tracked)
var bool bInShootout;
var bool bHadShootout;
var int ShootoutKickerTeam;
var int ShootoutScore[2];
var int ShootoutTaken[2];
var byte ShootoutHist0[10];  // 0=upcoming, 1=scored, 2=missed/saved
var byte ShootoutHist1[10];
var int ShootoutWinner;      // -1=none, 0=Home, 1=Away
var float ShootoutPostKickHold;
var bool bShootoutKickResolved;

// Man of the Match & Brutality state (computed at Full-Time)
var string MotmLabel;
var string MotmDetail;
var int MotmTeam;
var string BrutalLabel;

// Shock Soccer combat, powerup, goalie revenge & casualty tracking
var int FragsRed;
var int FragsBlue;
var bool bCardIsRed;
var SoccerPickup ActivePickup;
var float PickupSpawnTimer;
var float GoalieRevengeTimer;
var SoccerBot GoalieRevengeGK;
var SoccerBot GoalieRevengeTarget;
var bool bAnnihilationWin;
var int AnnihilationWinner;

// In-engine 20 Hz circular replay ring-buffer (120 frames = 6.0s -> captures Goal + Xan Revenge Combo!)
var vector ReplayBallPos[120];
var rotator ReplayBallRot[120];
var float ReplayTime[120];
var int ReplayHead;
var int ReplayCount;
var float ReplaySampleAccum;
var float ReplayPostGoalRec;
var float ReplayPlayPos;
var int ReplayStartOffset;
var float ReplayEndHold;
var float CurReplayTime;
var float ReplayGoalTimestamp;
var float ReplayRevengeTimestamp;
var vector ReplayRevengePos;
var vector ReplayRevengeGKPos;
var bool bReplayHasRevenge;
var bool bReplayRevengeFXDone;
// revenge shock ball flight, replayed as a ghost ball so the replay shows ball, beam and combo
var float RevengeLaunchTime, RevengeDetTime;
var vector RevengeLaunchPos, RevengeDetPos;
var bool bRevengeFlight;
var SoccerShockCore ReplayGhostCore;
var int LastGoalSide;        // -1 = West goal, +1 = East goal
var int ReplayCamVariant;    // 0 = Behind-Goal Net Cam, 1 = Low Pitchside Diagonal Cam

// Authentic Classic UT99 Left-Side Feed (Bot Face Portrait in Red Border + Original UT99 & Soccer Messages!)
var string KillFeedText[5];
var Texture KillFeedPortrait[5];
var int KillFeedTeam[5];
var int KillFeedKind[5];     // 0=Classic Kill, 1=Revenge/Combo, 2=Goal/Save/Shield, 3=Respawn/Pickup/Card
var float KillFeedTimer[5];
var int KillFeedCount;

// Structured Pro Goal Lower-Third Overlay state (read by SoccerHUD)
var string GoalCardScorer;
var string GoalCardCallout;
var string GoalCardMeta;     // Assist + Shot Speed km/h!
var int GoalCardTeam;
var float GoalCardTimer;

// Set-Piece state (used by SoccerSpectator for dynamic camera framing)
//   1 = Throw-In, 2 = Corner Kick, 3 = Goal Kick, 4 = Free Kick, 5 = Penalty Kick
var int SetPieceType;
var int SetPieceTeam;
var SoccerBot SetPieceTaker;
var vector SetPieceSpot;
var float PenaltyFlightTimer;

// Goal celebration focus (for dynamic TV zoom)
var vector GoalFocusPos;
var SoccerBot LastScorer;

// Offside tracking
var bool bOffsideArmed;
var int OffsideAttackTeam;
var float OffsideRefX;
var float OffsidePassOriginX;
var SoccerBot OffsidePasser;

// Score & Match Stats
var int ScoreRed;
var int ScoreBlue;
var int TotalGoals;
var int ShotsRed;
var int ShotsBlue;
var int SavesRed;
var int SavesBlue;
var int CornersRed;
var int CornersBlue;
var int FoulsRed;
var int FoulsBlue;
var int YellowsRed;
var int YellowsBlue;
var int OffsidesRed;
var int OffsidesBlue;
var int ThrowInsCount;
var int PenaltiesCount;
var float PossRedTime;
var float PossBlueTime;
var string TeamNameRed;
var string TeamNameBlue;
var string ClubCode[2];
var string ClubFullName[2];
var string MatchSubtitle;
var byte ClubR[2], ClubG[2], ClubB[2];
var byte ClubTxtR[2], ClubTxtG[2], ClubTxtB[2];
var byte GKR[2], GKG[2], GKB[2];
var string KeeperCode[2];     // colour code the keepers wear (one neither side plays in)

// Broadcast Banner & Yellow Card Overlay (read by SoccerHUD)
var string BannerTitle;
var string BannerSubtitle;
var int BannerTeam;          // 0=Red, 1=Blue, -1=Neutral
var float BannerTimer;
var float CardFlashTimer;
var string CardPlayerLabel;
var int CardTeam;

// Goal log for Full-Time summary card (up to 12 goals)
var string GoalLog[12];
var int GoalLogCount;

// UT99 Crossover Announcer & whistle sounds
var Sound SndPrepare;
var Sound SndFirstBlood;
var Sound SndDoubleKill;
var Sound SndTripleKill;
var Sound SndMultiKill;
var Sound SndUltraKill;
var Sound SndMonsterKill;
var Sound SndHeadshot;
var Sound SndRampage;
var Sound SndKillingSpree;
var Sound SndDominating;
var Sound SndUnstoppable;
var Sound SndGodLike;
var Sound SndTakenLead;
var Sound SndNiceCatch;
var Sound Snd30Sec;
var Sound SndCD3;
var Sound SndCD2;
var Sound SndCD1;
var Sound SndWinner;
var Sound SndWhistle;
var Sound SndWhistleFT;
var Sound SndCrowdAmb;
var Sound SndCrowdGoal;
var Sound SndCrowdOoh;

event InitGame(string Options, out string Error)
{
	local int OptHalf, OptSpeed, OptSeed, SeedTicks, k, i;

	Super.InitGame(Options, Error);
	InitialBots = 0;
	MinPlayers = 0;
	MaxPlayers = 32;
	bForceRespawn = false;
	bTournament = false;
	bStartMatch = true;
	bRequireReady = false;
	TimeLimit = 0;
	GoalTeamScore = 0;
	FragLimit = 0;

	// True wall-clock RNG entropy (UE1 FRand() otherwise starts identically on launch!)
	OptSeed = GetIntOption(Options, "Seed", -1);
	if (OptSeed >= 0)
		SeedTicks = (OptSeed % 2048) + 19;
	else
		SeedTicks = ((Level.Millisecond * 37 + Level.Second * 131 + Level.Minute * 53 + Level.Hour * 17) % 2048) + 23;
	for (k = 0; k < SeedTicks; k++)
		FRand();

	HalfDuration = 120.0;
	OptHalf = GetIntOption(Options, "HalfSeconds", 0);
	if (OptHalf >= 15 && OptHalf <= 900)
		HalfDuration = float(OptHalf);

	OptSpeed = GetIntOption(Options, "SimSpeed", 1);
	SimSpeed = Clamp(OptSpeed, 1, 8);
	Level.TimeDilation = 1.0;
	bEnableReplays = (SimSpeed == 1) && (GetIntOption(Options, "Replays", 1) != 0);
	bEnableIntro = (SimSpeed == 1) && (GetIntOption(Options, "Intro", 1) != 0);
	bPenaltyShootout = (GetIntOption(Options, "Penalties", 0) != 0);
	bForceShootout = (GetIntOption(Options, "TestShootout", 0) != 0);
	bLineupWalk = (GetIntOption(Options, "Lineup", 1) != 0);
	LineupDur = FClamp(GetIntOption(Options, "LineupSeconds", 20), 5, 30);
	bHoldIntro = (GetIntOption(Options, "WaitGo", 0) != 0);
	bDrama = (SimSpeed == 1) && (GetIntOption(Options, "Drama", 1) != 0);
	LoadClubPack(ParseOption(Options, "ClubPack"));
	VoicePkg = ParseOption(Options, "Announcer");
	SquadOpt[0] = ParseOption(Options, "HomeSquad");
	SquadOpt[1] = ParseOption(Options, "AwaySquad");
	bTaunts = (SimSpeed == 1) && (GetIntOption(Options, "Taunts", 1) != 0);
	i = GetIntOption(Options, "Gore", -1);
	if (i < 0 && ClubPack != None)
		bNoGore = ClubPack.bNoGoreByDefault;
	else
		bNoGore = (i == 0);
	if (bForceShootout)
		bPenaltyShootout = true;
	ShootoutWinner = -1;
	MotmTeam = -1;
	AnnihilationWinner = -1;
	LastCountdownSec = 99;
	PickupSpawnTimer = 14.0;

	// Resolve the two sides (?Home=RED|BLU|GLD|GRN, ?Away=...; default RED vs BLU)
	ConfigureClubs(ParseOption(Options, "Home"), ParseOption(Options, "Away"));

	MatchPhase = 0;
	CurrentHalf = 1;
	bSidesSwapped = false;
	if (FRand() < 0.5)
		KickoffTeam = 0;
	else
		KickoffTeam = 1;
}

function PostBeginPlay()
{
	Super.PostBeginPlay();

	SndPrepare      = Sound(DynamicLoadObject("Announcer.prepare", class'Sound'));
	SndFirstBlood   = Sound(DynamicLoadObject("Announcer.firstblood", class'Sound'));
	SndDoubleKill   = Sound(DynamicLoadObject("Announcer.doublekill", class'Sound'));
	SndTripleKill   = Sound(DynamicLoadObject("Announcer.triplekill", class'Sound'));
	SndMultiKill    = Sound(DynamicLoadObject("Announcer.multikill", class'Sound'));
	SndUltraKill    = Sound(DynamicLoadObject("Announcer.ultrakill", class'Sound'));
	SndMonsterKill  = Sound(DynamicLoadObject("Announcer.monsterkill", class'Sound'));
	SndHeadshot     = Sound(DynamicLoadObject("Announcer.headshot", class'Sound'));
	SndRampage      = Sound(DynamicLoadObject("Announcer.rampage", class'Sound'));
	SndKillingSpree = Sound(DynamicLoadObject("Announcer.killingspree", class'Sound'));
	SndDominating   = Sound(DynamicLoadObject("Announcer.dominating", class'Sound'));
	SndUnstoppable  = Sound(DynamicLoadObject("Announcer.unstoppable", class'Sound'));
	SndGodLike      = Sound(DynamicLoadObject("Announcer.godlike", class'Sound'));
	SndTakenLead    = Sound(DynamicLoadObject("Announcer.takenlead", class'Sound'));
	SndNiceCatch    = Sound(DynamicLoadObject("Announcer.nicecatch", class'Sound'));
	Snd30Sec        = Sound(DynamicLoadObject("Announcer.cd30sec", class'Sound'));
	SndCD3          = Sound(DynamicLoadObject("Announcer.cd3", class'Sound'));
	SndCD2          = Sound(DynamicLoadObject("Announcer.cd2", class'Sound'));
	SndCD1          = Sound(DynamicLoadObject("Announcer.cd1", class'Sound'));
	SndWinner       = Sound(DynamicLoadObject("Announcer.winner", class'Sound'));
	SndWhistle      = Sound'UTSoccer.RefWhistle';
	SndWhistleFT    = Sound'UTSoccer.RefWhistleFT';
	SndCrowdAmb     = Sound'UTSoccer.CrowdAmbience';
	SndCrowdGoal    = Sound'UTSoccer.CrowdGoalRoar';
	SndCrowdOoh     = Sound'UTSoccer.CrowdOoh';
	LoadVoicePack();

	SpawnBallAndTeams();
	if (bEnableIntro)
		StartPreMatchIntro();
	else
	{
		StartKickoffPhase("KICK OFF!", MatchSubtitle, -1, 2.2);
		PlayGlobalSound(SndPrepare);
	}
	AmbienceTimer = 0.25;
	LogEvent("START|halfsec=" $ int(HalfDuration) $ "|kickoff=" $ KickoffTeam $ "|home=" $ ClubCode[0] $ "|away=" $ ClubCode[1] $ "|pens=" $ int(bPenaltyShootout));
}

event playerpawn Login(string Portal, string Options, out string Error, class<playerpawn> SpawnClass)
{
	local PlayerPawn P;
	local string CleanOpts;

	CleanOpts = "?Class=UTSoccer.SoccerSpectator?OverrideClass=UTSoccer.SoccerSpectator?Name=BroadcastCam";
	P = Super.Login(Portal, CleanOpts, Error, class'UTSoccer.SoccerSpectator');
	if (P != None)
	{
		P.bShowScores = false;
		P.bBehindView = false;
		if (P.myHUD != None && !P.myHUD.IsA('SoccerHUD'))
			P.myHUD.Destroy();
		if (P.myHUD == None)
			P.myHUD = Spawn(class'UTSoccer.SoccerHUD', P);
	}
	return P;
}

function PostLogin(PlayerPawn NewPlayer)
{
	Super.PostLogin(NewPlayer);
	if (NewPlayer != None)
	{
		if (NewPlayer.myHUD != None && !NewPlayer.myHUD.IsA('SoccerHUD'))
			NewPlayer.myHUD.Destroy();
		if (NewPlayer.myHUD == None)
			NewPlayer.myHUD = Spawn(class'UTSoccer.SoccerHUD', NewPlayer);
		NewPlayer.bShowScores = false;
	}
}

function bool AddBot()
{
	return false;
}

// Optional club pack (?ClubPack=Package.Class, a subclass of SoccerClubPack in its own package): adds clubs,
// squads, stadium defaults. Missing or stale packs are skipped with a log line; the core never needs one.
function LoadClubPack(string PackName)
{
	local class<SoccerClubPack> PC;

	if (PackName == "")
		return;
	PC = class<SoccerClubPack>(DynamicLoadObject(PackName, class'Class', true));
	if (PC != None)
		ClubPack = Spawn(PC, Self);
	if (ClubPack == None)
		LogEvent("WARN|clubpack not loaded=" $ PackName);
	else
		LogEvent("CLUBPACK|" $ PackName);
}

function ConfigureClubs(string InHome, string InAway)
{
	local string MapStr, S;

	// GetURLMap() is still empty during InitGame; the level's own path starts with the map package name
	MapStr = string(Level);
	if (InStr(MapStr, ".") > 0)
		MapStr = Left(MapStr, InStr(MapStr, "."));
	MapStr = Caps(MapStr);
	if (InHome == "" && InAway == "" && ClubPack != None)
		ClubPack.DefaultClubs(MapStr, InHome, InAway);
	if (InHome == "") InHome = "RED";
	if (InAway == "") InAway = "BLU";
	SetupClubMeta(0, Caps(InHome));
	SetupClubMeta(1, Caps(InAway));
	// Two sides may not share a team colour; fall back to the classic RED vs BLU.
	if (class'SoccerKits'.static.GetTeamColorIndex(0, KitCode[0]) == class'SoccerKits'.static.GetTeamColorIndex(1, KitCode[1]))
	{
		SetupClubMeta(0, "RED");
		SetupClubMeta(1, "BLU");
	}
	PickKeeperColours();
	TeamNameRed = ClubCode[0];
	TeamNameBlue = ClubCode[1];
	if (ClubPack == None)
	{
		// a preset squad also names the scoreboard, banners and set-piece calls (kit colour stays from Home/Away)
		if (SquadTeamName(SquadOpt[0]) != "")
		{
			ClubFullName[0] = SquadTeamName(SquadOpt[0]);
			TeamNameRed = SquadShortName(SquadOpt[0]);
		}
		if (SquadTeamName(SquadOpt[1]) != "")
		{
			ClubFullName[1] = SquadTeamName(SquadOpt[1]);
			TeamNameBlue = SquadShortName(SquadOpt[1]);
		}
	}

	if (ClubPack != None)
		S = ClubPack.Subtitle(ClubCode[0], ClubCode[1], MapStr);
	if (S != "")
		MatchSubtitle = S;
	else if (InStr(MapStr, "DECK16") >= 0)
		MatchSubtitle = ClubFullName[0] $ " vs " $ ClubFullName[1] $ "  -  LIVE FROM DECK 16";
	else
		MatchSubtitle = ClubFullName[0] $ " vs " $ ClubFullName[1] $ "  -  11v11";
}

// Keepers get the two UT team colours neither side wears, gold first, so they stand out at a glance.
function PickKeeperColours()
{
	local byte Used0, Used1, Col;
	local int k, Slot;
	local byte Order[4];

	Used0 = class'SoccerKits'.static.GetTeamColorIndex(0, KitCode[0]);
	Used1 = class'SoccerKits'.static.GetTeamColorIndex(1, KitCode[1]);
	Order[0] = 3; Order[1] = 2; Order[2] = 0; Order[3] = 1;
	Slot = 0;
	for (k = 0; k < 4 && Slot < 2; k++)
	{
		Col = Order[k];
		if (Col == Used0 || Col == Used1)
			continue;
		switch (Col)
		{
			case 0: KeeperCode[Slot] = "RED"; GKR[Slot] = 212; GKG[Slot] = 34;  GKB[Slot] = 42;  break;
			case 1: KeeperCode[Slot] = "BLU"; GKR[Slot] = 34;  GKG[Slot] = 104; GKB[Slot] = 224; break;
			case 2: KeeperCode[Slot] = "GRN"; GKR[Slot] = 60;  GKG[Slot] = 220; GKB[Slot] = 80;  break;
			default: KeeperCode[Slot] = "GLD"; GKR[Slot] = 250; GKG[Slot] = 205; GKB[Slot] = 40; break;
		}
		Slot++;
	}
}

// Fictional UT99-flavoured sides, one per UT team colour (?Home=RED|BLU|GLD|GRN, same for ?Away).
function SetupClubMeta(int Slot, string Code)
{
	local byte Col;
	local string FullName, Kit;
	local byte R, G, B, TR, TG, TB;

	if (ClubPack != None && ClubPack.ClubInfo(Code, FullName, Kit, R, G, B, TR, TG, TB))
	{
		ClubCode[Slot] = Code;
		KitCode[Slot] = Kit;
		ClubFullName[Slot] = FullName;
		ClubR[Slot] = R; ClubG[Slot] = G; ClubB[Slot] = B;
		ClubTxtR[Slot] = TR; ClubTxtG[Slot] = TG; ClubTxtB[Slot] = TB;
		return;
	}
	Col = class'SoccerKits'.static.GetTeamColorIndex(Slot, Code);
	switch (Col)
	{
		case 0:
			ClubCode[Slot] = "RED";
			ClubFullName[Slot] = "THUNDER CRASH";
			ClubR[Slot] = 212; ClubG[Slot] = 34; ClubB[Slot] = 42;
			ClubTxtR[Slot] = 255; ClubTxtG[Slot] = 255; ClubTxtB[Slot] = 255;
			GKR[Slot] = 80; GKG[Slot] = 235; GKB[Slot] = 110;
			break;
		case 1:
			ClubCode[Slot] = "BLU";
			ClubFullName[Slot] = "IRON GUARD";
			ClubR[Slot] = 34; ClubG[Slot] = 104; ClubB[Slot] = 224;
			ClubTxtR[Slot] = 255; ClubTxtG[Slot] = 255; ClubTxtB[Slot] = 255;
			GKR[Slot] = 245; GKG[Slot] = 215; GKB[Slot] = 55;
			break;
		case 2:
			ClubCode[Slot] = "GRN";
			ClubFullName[Slot] = "SLIME RUNNERS";
			ClubR[Slot] = 46; ClubG[Slot] = 168; ClubB[Slot] = 64;
			ClubTxtR[Slot] = 255; ClubTxtG[Slot] = 255; ClubTxtB[Slot] = 255;
			GKR[Slot] = 236; GKG[Slot] = 96; GKB[Slot] = 220;
			break;
		default:
			ClubCode[Slot] = "GLD";
			ClubFullName[Slot] = "GOLDEN DECK";
			ClubR[Slot] = 236; ClubG[Slot] = 186; ClubB[Slot] = 32;
			ClubTxtR[Slot] = 16; ClubTxtG[Slot] = 16; ClubTxtB[Slot] = 18;
			GKR[Slot] = 52; GKG[Slot] = 188; GKB[Slot] = 248;
			break;
	}
	KitCode[Slot] = ClubCode[Slot];
}

// UT99 ladder teams (Botpack RatedTeamInfo rosters, first name keeps goal). STEEL and LEGION are full 11s:
// Raw Steel's men plus Iron Guard veterans, and the Black Legion's eight Necris plus three black-suited Commandos
// (Gromida, Gorn and Anna, who like the Legion wants Xan dethroned). The others get filled up at random.
function string SquadPreset(string P)
{
	switch (Caps(P))
	{
		case "STEEL":        return "Kregore,Slain,Manwell,Bruce,Arkon,Harlin,Johnson,Brock,Rankin,Lauren,Sara";
		case "LEGION":       return "Necroth,Kragoth,Malakai,Grail,Cryss,Freylis,Visse,Malise,Gromida,Gorn,Anna";
		case "IRONGUARD":    return "Johnson,Harlin,Rylisa,Lauren,Brock,Shyann,Rankin,Sara";
		case "BLACKLEGION":  return "Necroth,Cryss,Kragoth,Freylis,Malakai,Visse,Malise,Grail";
		case "RAWSTEEL":     return "Kregore,Slain,Manwell,Bruce,Arkon";
		case "THUNDERCRASH": return "Riker,Othello,Azure,Aryss,Malcom,Annaka,Ryanna";
		case "BLOODREAVERS": return "Boris,Kyla,Mariana,Luthor,Jayce,Ramirez,Tanya,Graves";
		case "DARKPHALANX":  return "Gorn,Ivana,Nikita,Anna,Whitman,Nickolai";
		case "VENOM":        return "Athena,Cilia,Sarena,Tara,Zanna";
		case "REDCLAW":      return "Guardian,Dominator,Berserker";
		case "IRONSKULL":    return "Firewall,Skrilax";
	}
	return P;
}

function string SquadTeamName(string P)
{
	switch (Caps(P))
	{
		case "STEEL":        return "IRON STEEL";
		case "LEGION":       return "BLACK LEGION";
		case "IRONGUARD":    return "IRON GUARD";
		case "BLACKLEGION":  return "BLACK LEGION";
		case "RAWSTEEL":     return "RAW STEEL";
		case "THUNDERCRASH": return "THUNDER CRASH";
		case "BLOODREAVERS": return "BLOOD REAVERS";
		case "DARKPHALANX":  return "DARK PHALANX";
		case "VENOM":        return "VENOM";
		case "REDCLAW":      return "RED CLAW";
		case "IRONSKULL":    return "IRON SKULL";
	}
	return "";
}

// Short scoreboard name of a preset squad (max 6 letters)
function string SquadShortName(string P)
{
	switch (Caps(P))
	{
		case "STEEL":        return "STEEL";
		case "LEGION":       return "LEGION";
		case "IRONGUARD":    return "GUARD";
		case "BLACKLEGION":  return "LEGION";
		case "RAWSTEEL":     return "STEEL";
		case "THUNDERCRASH": return "THUNDR";
		case "BLOODREAVERS": return "REAVRS";
		case "DARKPHALANX":  return "PHALNX";
		case "VENOM":        return "VENOM";
		case "REDCLAW":      return "CLAW";
		case "IRONSKULL":    return "SKULL";
	}
	return "";
}

// Fill SquadChar[t*11 + role] with character table indices: named players first (both sides), then random
function BuildSquads()
{
	local int t, r, i, j, Tmp, N, Pool[75], PoolPos, Idx;
	local byte Used[75];
	local string L, Nm;

	N = Min(class'UTSoccer.SoccerKits'.static.CharCount(), 75);
	for (i = 0; i < 22; i++)
		SquadChar[i] = -1;
	for (t = 0; t < 2; t++)
	{
		L = SquadPreset(SquadOpt[t]);
		r = 0;
		while (L != "" && r < 11)
		{
			i = InStr(L, ",");
			if (i < 0) { Nm = L; L = ""; }
			else { Nm = Left(L, i); L = Mid(L, i + 1); }
			Idx = class'UTSoccer.SoccerKits'.static.FindChar(Nm);
			if (Idx >= 0 && Idx < 75 && Used[Idx] == 0)
			{
				SquadChar[t * 11 + r] = Idx;
				Used[Idx] = 1;
				r++;
			}
			else if (Nm != "")
				LogEvent("SQUAD_UNKNOWN|team=" $ t $ "|name=" $ Nm);
		}
	}
	for (i = 0; i < N; i++)
		Pool[i] = i;
	for (i = N - 1; i > 0; i--)
	{
		j = Rand(i + 1);
		Tmp = Pool[i];
		Pool[i] = Pool[j];
		Pool[j] = Tmp;
	}
	PoolPos = 0;
	for (i = 0; i < 22; i++)
	{
		if (SquadChar[i] >= 0)
			continue;
		while (PoolPos < N && Used[Pool[PoolPos]] != 0)
			PoolPos++;
		if (PoolPos < N)
		{
			SquadChar[i] = Pool[PoolPos];
			Used[Pool[PoolPos]] = 1;
		}
	}
}

function SpawnBallAndTeams()
{
	local int t, r, i, j, Tmp, SNum, LegendPool[28], PickIdx;
	local SoccerBot B;
	local string RTag, PName;
	local float BX, BY;
	local vector SpawnLoc;

	// Fisher-Yates shuffle of all 28 iconic UT99 Legends so ANY bot can be GK, Striker, or Defender!
	for (i = 0; i < 28; i++)
		LegendPool[i] = i;
	for (i = 27; i > 0; i--)
	{
		j = Rand(i + 1);
		Tmp = LegendPool[i];
		LegendPool[i] = LegendPool[j];
		LegendPool[j] = Tmp;
	}

	BuildSquads();
	Ball = Spawn(class'UTSoccer.SoccerBall', Self, , vect(0, 0, 22), rot(0, 0, 0));
	Ball.SGame = Self;
	SoccerBotCount = 0;
	PickIdx = 0;

	for (t = 0; t < 2; t++)
	{
		for (r = 0; r < 11; r++)
		{
			GetFormationSlot(r, RTag, BX, BY);
			if (r == 0) SNum = 1;
			else SNum = r + 1;

			if (t == 0)
				SpawnLoc = vect(-400, 0, 42) + vect(0, 1, 0) * ((r - 5) * 90.0);
			else
				SpawnLoc = vect(400, 0, 42) + vect(0, 1, 0) * ((r - 5) * 90.0);

			B = Spawn(class'UTSoccer.SoccerBot', Self, , SpawnLoc, rot(0, 0, 0));
			if (B != None)
			{
				B.CharSlot = SquadChar[t * 11 + r] + 1;
				B.ConfigurePlayer(Self, Ball, t, r, SNum, LegendPool[PickIdx], RTag, BX, BY, KitCode[t]);
				if (ClubPack != None && ClubPack.SquadPlayer(ClubCode[t], r, PName, SNum))
				{
					B.DisplayName = PName;
					B.SquadNumber = SNum;
					if (B.PlayerReplicationInfo != None)
						B.PlayerReplicationInfo.PlayerName = PName;
				}
				AllBots[SoccerBotCount] = B;
				SoccerBotCount++;
			}
			PickIdx++;
		}
	}
	LogEvent("TEAMS|map=" $ string(Level) $ "|bots=" $ SoccerBotCount $ "|home=" $ ClubCode[0] $ "|away=" $ ClubCode[1]);
}

function GetClubPlayer(string Code, int Team, int Role, out string OutName, out int OutNum)
{
	// Full UT99 Chaos Legends (matches exact character models in SoccerKits.ApplyUT99ChaosModel!)
	// Hybrid mode keeps club names/colors on the scoreboard with iconic UT99 warriors on the pitch!
	if (Team == 0)
	{
		switch (Role)
		{
			case 0:  OutName = "Xan";       OutNum = 1;  return;
			case 1:  OutName = "Brock";     OutNum = 2;  return;
			case 2:  OutName = "Dominator"; OutNum = 4;  return;
			case 3:  OutName = "Malcom";    OutNum = 5;  return;
			case 4:  OutName = "Lauren";    OutNum = 3;  return;
			case 5:  OutName = "Othello";   OutNum = 6;  return;
			case 6:  OutName = "Blake";     OutNum = 8;  return;
			case 7:  OutName = "Ivana";     OutNum = 10; return;
			case 8:  OutName = "Loque";     OutNum = 11; return;
			case 9:  OutName = "WarCow";    OutNum = 9;  return;
			default: OutName = "Cryss";     OutNum = 7;  return;
		}
	}
	else
	{
		switch (Role)
		{
			case 0:  OutName = "Xan";       OutNum = 1;  return;
			case 1:  OutName = "Boris";     OutNum = 2;  return;
			case 2:  OutName = "Berserker"; OutNum = 4;  return;
			case 3:  OutName = "Drake";     OutNum = 5;  return;
			case 4:  OutName = "Risa";      OutNum = 3;  return;
			case 5:  OutName = "Kragoth";   OutNum = 6;  return;
			case 6:  OutName = "Arkon";     OutNum = 8;  return;
			case 7:  OutName = "Visse";     OutNum = 10; return;
			case 8:  OutName = "Skrilax";   OutNum = 11; return;
			case 9:  OutName = "AtomicCow"; OutNum = 9;  return;
			default: OutName = "Nikita";    OutNum = 7;  return;
		}
	}
}

function GetFormationSlot(int Role, out string Tag, out float BX, out float BY)
{
	switch (Role)
	{
		case 0:  Tag = "GK";  BX = -0.94; BY =  0.00; break;
		case 1:  Tag = "LB";  BX = -0.56; BY = -0.78; break;
		case 2:  Tag = "LCB"; BX = -0.62; BY = -0.26; break;
		case 3:  Tag = "RCB"; BX = -0.62; BY =  0.26; break;
		case 4:  Tag = "RB";  BX = -0.56; BY =  0.78; break;
		case 5:  Tag = "LCM"; BX = -0.10; BY = -0.52; break;
		case 6:  Tag = "CDM"; BX = -0.22; BY =  0.00; break;
		case 7:  Tag = "RCM"; BX = -0.10; BY =  0.52; break;
		case 8:  Tag = "LW";  BX =  0.46; BY = -0.72; break;
		case 9:  Tag = "ST";  BX =  0.56; BY =  0.00; break;
		default: Tag = "RW";  BX =  0.46; BY =  0.72; break;
	}
}

function string GetCrossoverName(int Team, int Role)
{
	if (Team == 0)
	{
		switch (Role)
		{
			case 0:  return "Riker";
			case 1:  return "Arkon";
			case 2:  return "Krigor";
			case 3:  return "Gorge";
			case 4:  return "Othello";
			case 5:  return "Brock";
			case 6:  return "Vector";
			case 7:  return "Slain";
			case 8:  return "Tamerlane";
			case 9:  return "Xan";
			default: return "Malcolm";
		}
	}
	else
	{
		switch (Role)
		{
			case 0:  return "Harlin";
			case 1:  return "Alarik";
			case 2:  return "Kregore";
			case 3:  return "Dregor";
			case 4:  return "Bane";
			case 5:  return "Maverick";
			case 6:  return "Sarge";
			case 7:  return "Visse";
			case 8:  return "Valkyrie";
			case 9:  return "Loque";
			default: return "Cali";
		}
	}
}

function float TeamAttackDir(int Team)
{
	local float D;
	if (Team == 0)
		D = 1.0;
	else
		D = -1.0;
	if (bSidesSwapped)
		D = -D;
	return D;
}

function int DefendingTeamForSide(int Side)
{
	// Side = -1 (West goal), +1 (East goal)
	if (!bSidesSwapped)
	{
		if (Side < 0)
			return 0;
		return 1;
	}
	if (Side < 0)
		return 1;
	return 0;
}

function SoccerBot GetTeamGK(int Team)
{
	local int i;
	for (i = 0; i < SoccerBotCount; i++)
		if (AllBots[i] != None && AllBots[i].TeamNum == Team && AllBots[i].RoleIndex == 0)
			return AllBots[i];
	return None;
}

function SoccerBot GetTeamRole(int Team, int Role)
{
	local int i;
	local SoccerBot Fallback;

	for (i = 0; i < SoccerBotCount; i++)
	{
		if (AllBots[i] != None && !AllBots[i].bEliminated && AllBots[i].TeamNum == Team)
		{
			if (AllBots[i].RoleIndex == Role)
				return AllBots[i];
			if (AllBots[i].RoleIndex != 0 && (Fallback == None || AllBots[i].RoleTag == "ST"))
				Fallback = AllBots[i];
		}
	}
	if (Role != 0)
		return Fallback;
	return None;
}

function SoccerBot GetNearestOutfieldBot(int Team, vector Spot)
{
	local int i;
	local float BestD, D;
	local SoccerBot Best, B;

	BestD = 99999.0;
	for (i = 0; i < SoccerBotCount; i++)
	{
		B = AllBots[i];
		if (B == None || B.bEliminated || B.TeamNum != Team || B.RoleIndex == 0)
			continue;
		D = VSize((B.Location - Spot) * vect(1, 1, 0));
		if (D < BestD)
		{
			BestD = D;
			Best = B;
		}
	}
	return Best;
}

function int GetAliveCount(int Team)
{
	local int i, Cnt;
	for (i = 0; i < SoccerBotCount; i++)
		if (AllBots[i] != None && !AllBots[i].bEliminated && AllBots[i].TeamNum == Team)
			Cnt++;
	return Cnt;
}

// ============================================================================
// Shock Soccer: Beam FX, Dynamic Surviving Formation, Casualties & Powerups
// ============================================================================
function SpawnShockBeamFX(vector StartPos, vector EndPos, bool bSuper, optional float LifeMul)
{
	local Actor A;
	local vector Dir, P;
	local float Dist, Step, Cur;
	local rotator R;
	local class<Actor> BeamC, RingC;

	Dir = EndPos - StartPos;
	Dist = VSize(Dir);
	if (Dist < 8.0)
		return;
	Dir = Normal(Dir);
	R = rotator(Dir);

	if (bSuper)
		BeamC = class<Actor>(DynamicLoadObject("Botpack.SuperShockBeam", class'Class'));
	else
		BeamC = class<Actor>(DynamicLoadObject("Botpack.ShockBeam", class'Class'));

	if (BeamC != None)
	{
		Step = 135.0;
		for (Cur = 24.0; Cur < Dist; Cur += Step)
		{
			P = StartPos + Dir * Cur;
			A = Spawn(BeamC, Self, , P, R);
			if (A != None && LifeMul > 1.0 && A.LifeSpan > 0.0)
				A.LifeSpan = A.LifeSpan * LifeMul;
		}
	}
	RingC = class<Actor>(DynamicLoadObject("Botpack.UT_RingExplosion", class'Class'));
	if (RingC != None)
		Spawn(RingC, Self, , EndPos, R);
}

// Dynamically reshapes surviving outfielders so a team ALWAYS keeps attackers up front!
function RebalanceSurvivingFormations(int Team)
{
	local SoccerBot Alive[12];
	local int N, i, NumAtt, NumMid, NumDef, Idx;
	local float YFrac;

	N = 0;
	for (i = 0; i < SoccerBotCount; i++)
	{
		if (AllBots[i] != None && !AllBots[i].bEliminated && AllBots[i].TeamNum == Team && AllBots[i].RoleIndex != 0)
		{
			Alive[N] = AllBots[i];
			N++;
		}
	}
	if (N <= 0)
		return;

	// Choose balanced survivor shape that ALWAYS prioritizes keeping attackers!
	if (N >= 9)      { NumAtt = 3; NumMid = 3; NumDef = N - 6; }
	else if (N >= 7) { NumAtt = 3; NumMid = 2; NumDef = N - 5; }
	else if (N == 6) { NumAtt = 2; NumMid = 2; NumDef = 2; }
	else if (N == 5) { NumAtt = 2; NumMid = 1; NumDef = 2; }
	else if (N == 4) { NumAtt = 2; NumMid = 1; NumDef = 1; }
	else if (N == 3) { NumAtt = 1; NumMid = 1; NumDef = 1; }
	else if (N == 2) { NumAtt = 1; NumMid = 0; NumDef = 1; }
	else             { NumAtt = 1; NumMid = 0; NumDef = 0; }

	// Assign from back (defenders) -> midfield -> front (attackers) preserving original order
	Idx = 0;
	for (i = 0; i < NumDef; i++)
	{
		if (NumDef == 1) YFrac = 0.0;
		else YFrac = -0.72 + (1.44 * float(i) / float(NumDef - 1));
		Alive[Idx].BaseX = -0.58;
		Alive[Idx].BaseY = YFrac;
		Alive[Idx].RoleTag = "DEF";
		Idx++;
	}
	for (i = 0; i < NumMid; i++)
	{
		if (NumMid == 1) YFrac = 0.0;
		else YFrac = -0.56 + (1.12 * float(i) / float(NumMid - 1));
		Alive[Idx].BaseX = -0.08;
		Alive[Idx].BaseY = YFrac;
		Alive[Idx].RoleTag = "MID";
		Idx++;
	}
	for (i = 0; i < NumAtt; i++)
	{
		if (NumAtt == 1) YFrac = 0.0;
		else YFrac = -0.68 + (1.36 * float(i) / float(NumAtt - 1));
		Alive[Idx].BaseX = 0.54;
		Alive[Idx].BaseY = YFrac;
		if (i == NumAtt / 2)
			Alive[Idx].RoleTag = "ST";
		else
			Alive[Idx].RoleTag = "ATT";
		Idx++;
	}
	LogEvent("REBALANCE|team=" $ Team $ "|outfield=" $ N $ "|shape=" $ NumDef $ "-" $ NumMid $ "-" $ NumAtt);
}

function float GetRespawnDelay()
{
	// Scaled proportionally to match length (~12.5 simulated match minutes in the respawn bay!)
	return FClamp(HalfDuration * 0.28, 12.0, 42.0);
}

function OnPlayerRespawned(SoccerBot B)
{
	if (B == None)
		return;
	RebalanceSurvivingFormations(B.TeamNum);
	PushUTFeed(B.DisplayName $ " warped back onto the pitch!", B.PortraitTex, 3, B.TeamNum);
	LogEvent("RESPAWN|team=" $ B.TeamNum $ "|player=" $ B.DisplayName);
}

function PushUTFeed(string Msg, Texture Portrait, int Kind, int AccentTeam)
{
	local int i;

	for (i = 4; i > 0; i--)
	{
		KillFeedText[i]     = KillFeedText[i - 1];
		KillFeedPortrait[i] = KillFeedPortrait[i - 1];
		KillFeedKind[i]     = KillFeedKind[i - 1];
		KillFeedTeam[i]     = KillFeedTeam[i - 1];
		KillFeedTimer[i]    = KillFeedTimer[i - 1];
	}
	KillFeedText[0]     = Msg;
	KillFeedPortrait[0] = Portrait;
	KillFeedKind[0]     = Kind;
	KillFeedTeam[0]     = AccentTeam;
	KillFeedTimer[0]    = 11.0;
	if (KillFeedCount < 5)
		KillFeedCount++;
}

function OnPlayerEliminated(SoccerBot Victim, SoccerBot Killer, bool bGib, bool bGoalieRevenge)
{
	local int AliveOutfield, Roll;
	local string Verb, Msg, GKName;

	if (Victim == None)
		return;

	if (Killer != None && Killer != Victim)
	{
		Killer.Frags++;
		Killer.MatchRating = FMin(9.9, Killer.MatchRating + 0.45);
		AnnounceKill(Killer);
		if (Killer.TeamNum == 0) FragsRed++;
		else FragsBlue++;
	}

	if (bGoalieRevenge)
	{
		ReplayRevengeTimestamp = Level.TimeSeconds;
		ReplayRevengePos = Victim.LastDeathLoc;
		if (Killer != None)
		{
			ReplayRevengeGKPos = Killer.Location;
			GKName = Killer.DisplayName;
		}
		else
			GKName = "GK";
		bReplayHasRevenge = true;

		ShowBanner(Caps(GKName) $ "'S REVENGE!!", GKName $ " VAPORIZES #" $ Victim.SquadNumber $ " " $ Victim.DisplayName $ " WITH A SHOCK COMBO!", 1 - Victim.TeamNum, 2.4);
		if (FRand() < 0.5)
			Msg = GKName $ " (GK) donated a Revenge Shock Combo to " $ Victim.DisplayName $ "!";
		else
			Msg = Victim.DisplayName $ " scored - and " $ GKName $ " (GK) vaporized them on the spot!";
		if (Killer != None)
			PushUTFeed(Msg, Killer.PortraitTex, 1, 1 - Victim.TeamNum);
		else
			PushUTFeed(Msg, Victim.PortraitTex, 1, 1 - Victim.TeamNum);
		PlayGlobalSound(SndCrowdOoh);
		LogEvent("FRAG_REVENGE|gk=" $ GKName $ "|victim=" $ Victim.DisplayName $ "|team=" $ Victim.TeamNum);
	}
	else if (Killer != None)
	{
		Roll = Rand(3);
		if (bGib)
		{
			Verb = "SHOCK-COMBO'D";
			if (Roll == 0)
				Msg = Killer.DisplayName $ "'s Shock Combo obliterated " $ Victim.DisplayName $ "!";
			else if (Roll == 1)
				Msg = Victim.DisplayName $ " was vaporized by " $ Killer.DisplayName $ "'s Shock Core!";
			else
				Msg = Killer.DisplayName $ " blew " $ Victim.DisplayName $ " off the pitch with a Shock Combo!";
			PushUTFeed(Msg, Killer.PortraitTex, 1, Killer.TeamNum);
		}
		else
		{
			Verb = "FRAGGED";
			if (Roll == 0)
				Msg = Killer.DisplayName $ " inflicted mortal damage upon " $ Victim.DisplayName $ ".";
			else if (Roll == 1)
				Msg = Victim.DisplayName $ " couldn't dodge " $ Killer.DisplayName $ "'s Shock Beam.";
			else
				Msg = Killer.DisplayName $ " electrified " $ Victim.DisplayName $ " in midfield!";
			PushUTFeed(Msg, Killer.PortraitTex, 0, Killer.TeamNum);
		}
		ShowBanner("PLAYER ELIMINATED!", Killer.DisplayName $ " " $ Verb $ " #" $ Victim.SquadNumber $ " " $ Victim.DisplayName $ "!", Killer.TeamNum, 1.9);
		LogEvent("FRAG|killer=" $ Killer.DisplayName $ "|victim=" $ Victim.DisplayName $ "|gib=" $ int(bGib));
		if (FRand() < 0.7 && !QueueBusy())
			BotTaunt(Killer, 0.9);
	}

	// Automatically rebalance surviving teammates so attackers stay up front!
	RebalanceSurvivingFormations(Victim.TeamNum);

	// Check total outfield annihilation!
	AliveOutfield = GetAliveCount(Victim.TeamNum) - 1;  // exclude invincible GK
	if (AliveOutfield <= 0 && MatchPhase != 5)
	{
		bAnnihilationWin = true;
		AnnihilationWinner = 1 - Victim.TeamNum;
		FinishMatchFinal();
	}
}

function OnPickupCollected(SoccerBot Picker, int PType)
{
	local string PName;

	ActivePickup = None;
	if (PType == 0) PName = "SHIELD BELT";
	else if (PType == 1) PName = "UDAMAGE AMP";
	else PName = "JUMP BOOTS";

	ShowBanner(PName $ "!", "#" $ Picker.SquadNumber $ " " $ Picker.DisplayName $ " GRABS " $ PName $ "!", Picker.TeamNum, 1.9);
	PushUTFeed(Picker.DisplayName $ " grabbed the " $ PName $ "!", Picker.PortraitTex, 3, Picker.TeamNum);
	LogEvent("PICKUP|team=" $ Picker.TeamNum $ "|player=" $ Picker.DisplayName $ "|type=" $ PName);
}

// UT's multi-kill (3 s window) and spree calls, plus a gold feed line
function AnnounceKill(SoccerBot K)
{
	local string Call;
	local Sound S;

	if (Level.TimeSeconds - K.LastFragTime < 3.0)
		K.MultiLevel++;
	else
		K.MultiLevel = 0;
	K.LastFragTime = Level.TimeSeconds;
	K.SpreeCount++;

	switch (K.MultiLevel)
	{
		case 0:  break;
		case 1:  Call = "Double Kill!";  S = SndDoubleKill;  break;
		case 2:  Call = "Multi Kill!";   S = SndMultiKill;   break;
		case 3:  Call = "ULTRA KILL!!";  S = SndUltraKill;   break;
		default: Call = "M O N S T E R  K I L L !!!"; S = SndMonsterKill; break;
	}
	if (S == None)
	{
		if (K.SpreeCount == 3)       { Call = "is on a Killing Spree!"; S = SndKillingSpree; }
		else if (K.SpreeCount == 5)  { Call = "is on a Rampage!";       S = SndRampage; }
		else if (K.SpreeCount == 7)  { Call = "is Dominating!";         S = SndDominating; }
		else if (K.SpreeCount == 9)  { Call = "is Unstoppable!";        S = SndUnstoppable; }
		else if (K.SpreeCount == 11) { Call = "is Godlike!";            S = SndGodLike; }
	}
	if (S == None)
		return;
	Announce(S);
	PushUTFeed(K.DisplayName $ " " $ Call, K.PortraitTex, 1, K.TeamNum);
	LogEvent("ANNOUNCE|who=" $ K.DisplayName $ "|call=" $ Call);
}

function bool IsRevengeLaneBlocked(SoccerBot GK, SoccerBot Scorer)
{
	local int i;
	local SoccerBot B;
	local vector AB, AP, Closest;
	local float LenSq, T, Dist;

	if (GK == None || Scorer == None)
		return false;
	AB = (Scorer.Location - GK.Location) * vect(1, 1, 0);
	LenSq = AB dot AB;
	if (LenSq < 100.0)
		return false;

	for (i = 0; i < SoccerBotCount; i++)
	{
		B = AllBots[i];
		if (B == None || B.bEliminated || B == GK || B == Scorer)
			continue;
		if (B.TeamNum != GK.TeamNum)
			continue;
		AP = (B.Location - GK.Location) * vect(1, 1, 0);
		T = FClamp((AP dot AB) / LenSq, 0.0, 1.0);
		if (T < 0.04 || T > 0.96)
			continue;
		Closest = GK.Location + AB * T;
		Dist = VSize((B.Location - Closest) * vect(1, 1, 0));
		if (Dist < 90.0)
			return true;
	}
	return false;
}

function LaunchGoalieRevengeCombo(SoccerBot GK, SoccerBot Scorer)
{
	local SoccerShockCore Core;
	local vector StartP, Aim;
	local rotator R;

	if (GK == None || Scorer == None || Scorer.bEliminated)
		return;
	// never the own keeper after an own goal (that was a team kill that counted as a frag)
	if (GK.TeamNum == Scorer.TeamNum)
		return;

	// Snap GK cleanly facing the fleeing scorer + hop up so the Shock Combo fires cleanly OVER everyone!
	Aim = (Scorer.Location - GK.Location) * vect(1, 1, 0);
	if (VSize(Aim) > 4.0)
	{
		R = rotator(Aim);
		R.Pitch = 0;
		R.Roll = 0;
		GK.SetRotation(R);
		GK.ViewRotation = R;
		GK.DesiredRotation = R;
		StartP = GK.Location + Normal(Aim) * 34.0 + vect(0, 0, 42);
	}
	else
	{
		StartP = GK.Location + vect(0, 0, 42);
	}

	GK.StartJump(210.0);
	RevengeLaunchTime = Level.TimeSeconds;
	RevengeLaunchPos = StartP;
	bRevengeFlight = false;
	Core = Spawn(class'UTSoccer.SoccerShockCore', GK, , StartP, rotator(Scorer.Location - StartP));
	if (Core != None)
		Core.LaunchCore(Self, GK, StartP, Scorer.Location + Scorer.Velocity * (VSize(Scorer.Location - StartP) / 1100.0) + vect(0, 0, 14), Scorer, 1100.0, 1.4, true);
}

function NoteRevengeDetonation(vector L)
{
	RevengeDetTime = Level.TimeSeconds;
	RevengeDetPos = L;
	bRevengeFlight = true;
}

function SpawnPitchPickup()
{
	local vector Spot;
	local int PType;

	if (ActivePickup != None)
		return;
	PType = Rand(3);  // 0=ShieldBelt, 1=UDamage, 2=JumpBoots
	Spot.X = (FRand() - 0.5) * 1800.0;
	Spot.Y = (FRand() - 0.5) * 1400.0;
	Spot.Z = 34.0;
	ActivePickup = Spawn(class'UTSoccer.SoccerPickup', Self, , Spot, rot(0, 0, 0));
	if (ActivePickup != None)
	{
		ActivePickup.InitPickup(Self, PType, Spot);
		LogEvent("PICKUP_SPAWN|type=" $ PType $ "|x=" $ int(Spot.X) $ "|y=" $ int(Spot.Y));
	}
}

// ============================================================================
// Offside detection
// ============================================================================
function float GetOffsideLineX(int AttackTeam)
{
	local int i, DefTeam;
	local float AD, Deep1, Deep2, Val;
	local SoccerBot B;

	DefTeam = 1 - AttackTeam;
	AD = TeamAttackDir(AttackTeam);
	// Find the 2nd-deepest defender (largest X*AD among defending team)
	Deep1 = -9999.0;
	Deep2 = -9999.0;
	for (i = 0; i < SoccerBotCount; i++)
	{
		B = AllBots[i];
		if (B == None || B.bEliminated || B.TeamNum != DefTeam)
			continue;
		Val = B.Location.X * AD;
		if (Val > Deep1)
		{
			Deep2 = Deep1;
			Deep1 = Val;
		}
		else if (Val > Deep2)
		{
			Deep2 = Val;
		}
	}
	if (Deep2 < -5000.0)
		Deep2 = 0.0;
	return Deep2 * AD;
}

function ClearOffside()
{
	local int i;
	bOffsideArmed = false;
	OffsidePasser = None;
	for (i = 0; i < SoccerBotCount; i++)
		if (AllBots[i] != None)
			AllBots[i].bWasOffsideAtPass = false;
}

function SnapshotOffside(SoccerBot Passer)
{
	local int i;
	local float AD, LineX, PX, Threshold;
	local SoccerBot B;

	ClearOffside();
	if (Passer == None || MatchPhase != 2)
		return;

	AD = TeamAttackDir(Passer.TeamNum);
	LineX = GetOffsideLineX(Passer.TeamNum);
	PX = Passer.Location.X;
	// 150 uu tolerance: only clear offsides are called (64 gave about 8 per 2x 2:00 match, too many)
	Threshold = FMax(FMax(0.0, PX * AD), LineX * AD) + 150.0;

	bOffsideArmed = true;
	OffsideAttackTeam = Passer.TeamNum;
	OffsidePasser = Passer;

	for (i = 0; i < SoccerBotCount; i++)
	{
		B = AllBots[i];
		if (B == None || B == Passer || B.TeamNum != Passer.TeamNum || B.RoleIndex == 0)
			continue;
		if ((B.Location.X * AD) > Threshold)
			B.bWasOffsideAtPass = true;
	}
}

function bool CheckOffsideOnReceive(SoccerBot Receiver)
{
	local vector Spot;

	if (!bOffsideArmed || Receiver == None)
		return false;

	if (Receiver.TeamNum != OffsideAttackTeam)
	{
		// Defender intercepted -> clears offside!
		ClearOffside();
		return false;
	}

	if (Receiver != OffsidePasser && Receiver.bWasOffsideAtPass)
	{
		ClearOffside();
		if (Receiver.TeamNum == 0)
			OffsidesRed++;
		else
			OffsidesBlue++;
		Spot = Receiver.Location;
		Spot.X = FClamp(Spot.X, -1580.0, 1580.0);
		Spot.Y = FClamp(Spot.Y, -1040.0, 1040.0);
		Spot.Z = 18.0;
		PlayGlobalSound(SndWhistle);
		LogEvent("OFFSIDE|team=" $ Receiver.TeamNum $ "|player=" $ Receiver.DisplayName);
		StartSetPiece(4, 1 - Receiver.TeamNum, Spot, "OFFSIDE!", Receiver.DisplayName $ " CAUGHT BEYOND THE LINE", 1.15);
		return true;
	}

	ClearOffside();
	return false;
}

// ============================================================================
// Set Pieces: Throw-In, Corner Kick, Goal Kick, Free Kick, Penalty Kick
// ============================================================================
function OnTouchlineOut(vector OutPos)
{
	local int AwardTeam;
	local vector Spot;

	if (MatchPhase != 2)
		return;
	ClearOffside();
	ThrowInsCount++;

	if (Ball.LastTouchTeam == 0)
		AwardTeam = 1;
	else if (Ball.LastTouchTeam == 1)
		AwardTeam = 0;
	else
		AwardTeam = Rand(2);

	Spot.X = FClamp(OutPos.X, -1680.0, 1680.0);
	if (OutPos.Y >= 0)
		Spot.Y = 1135.0;
	else
		Spot.Y = -1135.0;
	Spot.Z = 18.0;

	LogEvent("THROWIN|team=" $ AwardTeam $ "|x=" $ int(Spot.X));
	StartSetPiece(1, AwardTeam, Spot, "THROW-IN", GetTeamTag(AwardTeam) $ " BALL", 0.75);
}

function OnEndlineOut(int Side, vector OutPos)
{
	local int DefTeam, AttTeam;
	local vector Spot;
	local float CornerY;

	if (MatchPhase == 10)
	{
		// Missed Penalty Shootout kick (wide/over)!
		ResolveShootoutKick(false, "MISSED WIDE!");
		return;
	}
	if (MatchPhase != 2 && MatchPhase != 7)
		return;
	ClearOffside();

	DefTeam = DefendingTeamForSide(Side);
	AttTeam = 1 - DefTeam;

	// If defending team touched it last -> CORNER KICK! Else -> GOAL KICK!
	if (Ball.LastTouchTeam == DefTeam && MatchPhase == 2)
	{
		if (AttTeam == 0)
			CornersRed++;
		else
			CornersBlue++;
		if (OutPos.Y >= 0)
			CornerY = 1115.0;
		else
			CornerY = -1115.0;
		Spot = vect(1, 0, 0) * (Side * 1765.0) + vect(0, 1, 0) * CornerY + vect(0, 0, 18);
		PlayGlobalSound(SndWhistle);
		LogEvent("CORNER|team=" $ AttTeam $ "|side=" $ Side);
		StartSetPiece(2, AttTeam, Spot, "CORNER KICK!", GetTeamTag(AttTeam) $ " CROWD THE BOX!", 1.25);
	}
	else
	{
		Spot = vect(1, 0, 0) * (Side * 1630.0) + vect(0, 1, 0) * FClamp(OutPos.Y * 0.2, -200.0, 200.0) + vect(0, 0, 18);
		LogEvent("GOALKICK|team=" $ DefTeam);
		StartSetPiece(3, DefTeam, Spot, "GOAL KICK", GetTeamTag(DefTeam) $ " KEEPER RESTARTS", 0.90);
	}
}

function OnFoulCommitted(SoccerBot Fouler, SoccerBot Victim)
{
	local int AwardTeam;
	local float VictimAD;
	local vector Spot;
	local bool bInPenaltyBox, bYellow;

	if (MatchPhase != 2 || Fouler == None || Victim == None)
		return;
	ClearOffside();

	AwardTeam = Victim.TeamNum;
	if (Fouler.TeamNum == 0)
		FoulsRed++;
	else
		FoulsBlue++;

	Fouler.MatchRating = FMax(5.0, Fouler.MatchRating - 0.25);
	PlayGlobalSound(SndWhistle);

	// 2nd Yellow OR brutal lunge (22%) -> RED CARD ORBITAL SHOCK SMITE!!
	if (Fouler.YellowCards >= 1 || FRand() < 0.22)
	{
		bCardIsRed = true;
		CardFlashTimer = 3.5;
		CardTeam = Fouler.TeamNum;
		CardPlayerLabel = "#" $ Fouler.SquadNumber $ " " $ Fouler.DisplayName $ " (SMITED!)";
		SpawnShockBeamFX(Fouler.Location + vect(0, 0, 950), Fouler.Location, true);
		SpawnGoalFireworks(0, 1 - Fouler.TeamNum);
		PlayGlobalSound(Sound'Botpack.AmpFire');
		PushUTFeed("REF smited " $ Fouler.DisplayName $ " with an ORBITAL RED CARD!", Fouler.PortraitTex, 1, -1);
		QueueVoice(VRedCard, 0.7);
		LogEvent("RED_SMITE|team=" $ Fouler.TeamNum $ "|player=" $ Fouler.DisplayName);
		Fouler.TakeShockDamage(999, None, Fouler.Location + vect(0, 0, 200), true, false);
	}
	else if (FRand() < 0.45)
	{
		bYellow = true;
		bCardIsRed = false;
		Fouler.YellowCards++;
		Fouler.MatchRating = FMax(5.0, Fouler.MatchRating - 0.35);
		if (Fouler.TeamNum == 0)
			YellowsRed++;
		else
			YellowsBlue++;
		CardFlashTimer = 3.2;
		CardTeam = Fouler.TeamNum;
		CardPlayerLabel = "#" $ Fouler.SquadNumber $ " " $ Fouler.DisplayName;
		LogEvent("YELLOW|team=" $ Fouler.TeamNum $ "|player=" $ Fouler.DisplayName);
	}

	// Is Victim inside the opponent's penalty box (X*AD > 1260 and |Y| < 600)?
	VictimAD = TeamAttackDir(AwardTeam);
	bInPenaltyBox = ((Victim.Location.X * VictimAD) > 1260.0 && Abs(Victim.Location.Y) < 600.0);

	if (bInPenaltyBox)
	{
		PenaltiesCount++;
		Spot = vect(1, 0, 0) * (VictimAD * 1440.0) + vect(0, 0, 18);
		LogEvent("PENALTY|team=" $ AwardTeam $ "|fouler=" $ Fouler.DisplayName);
		QueueVoice(VPenalty, 0.9);
		StartSetPiece(5, AwardTeam, Spot, "PENALTY KICK!!", Fouler.DisplayName $ " BRINGS DOWN " $ Victim.DisplayName $ "!", 1.75);
	}
	else
	{
		Spot = Victim.Location;
		Spot.X = FClamp(Spot.X, -1620.0, 1620.0);
		Spot.Y = FClamp(Spot.Y, -1060.0, 1060.0);
		Spot.Z = 18.0;
		LogEvent("FOUL|team=" $ Fouler.TeamNum $ "|fouler=" $ Fouler.DisplayName $ "|yellow=" $ int(bYellow));
		StartSetPiece(4, AwardTeam, Spot, "FOUL - FREE KICK", Fouler.DisplayName $ " CLIPS " $ Victim.DisplayName, 1.25);
	}
}

function StartSetPiece(int SPType, int AwardTeam, vector Spot, string Title, string Sub, float Dur)
{
	MatchPhase = 6;
	SetPieceType = SPType;
	SetPieceTeam = AwardTeam;
	SetPieceSpot = Spot;
	PhaseTimer = Dur;
	ShowBanner(Title, Sub, AwardTeam, Dur + 0.5);

	Ball.PlaceAt(Spot);
	ArrangeSetPiecePositions(SPType, AwardTeam, Spot);
}

function ArrangeSetPiecePositions(int SPType, int AwardTeam, vector Spot)
{
	local int i, WallIdx, BoxAttIdx, BoxDefIdx;
	local float AD, GoalX, EdgeX;
	local vector TakerPos, FacePos, GoalPos, DirToGoal, Perp, P;
	local SoccerBot B, GK;

	AD = TeamAttackDir(AwardTeam);
	GoalX = AD * 1800.0;
	GoalPos = vect(1, 0, 0) * GoalX + vect(0, 0, 42);

	// Choose taker
	if (SPType == 3)
		SetPieceTaker = GetTeamGK(AwardTeam);
	else if (SPType == 5)
		SetPieceTaker = GetTeamRole(AwardTeam, 9);  // Star striker takes Penalties!
	else if (SPType == 2)
		SetPieceTaker = GetTeamRole(AwardTeam, 8);  // Winger whips in Corners!
	else
		SetPieceTaker = GetNearestOutfieldBot(AwardTeam, Spot);

	if (SetPieceTaker == None)
		SetPieceTaker = GetTeamRole(AwardTeam, 9);

	// Place taker right behind the ball
	if (SPType == 1)
	{
		// Throw-in from touchline
		TakerPos = Spot + vect(0, 1, 0) * (FClamp(Spot.Y, -1.0, 1.0) * 32.0);
		FacePos = vect(1, 0, 0) * (Spot.X + AD * 200.0);
	}
	else if (SPType == 5)
	{
		// Striker steps back behind the penalty spot for a tense run-up
		TakerPos = Spot - vect(1, 0, 0) * (AD * 95.0);
		FacePos = GoalPos;
	}
	else if (SPType == 2)
	{
		TakerPos = Spot + vect(1, 0, 0) * (AD * 28.0) + vect(0, 1, 0) * (FClamp(Spot.Y, -1.0, 1.0) * 28.0);
		FacePos = vect(1, 0, 0) * (AD * 1500.0);
	}
	else
	{
		DirToGoal = Normal((GoalPos - Spot) * vect(1, 1, 0));
		TakerPos = Spot - DirToGoal * 55.0;
		FacePos = GoalPos;
	}
	SetPieceTaker.WarpToSpot(TakerPos, FacePos);

	// Arrange remaining 21 players realistically for the specific set piece!
	if (SPType == 5)
	{
		// PENALTY KICK: GK on goal line, everyone else outside the penalty box (X*AD < 1200)!
		GK = GetTeamGK(1 - AwardTeam);
		if (GK != None)
			GK.WarpToSpot(vect(1, 0, 0) * (GoalX - AD * 26.0), Spot);

		EdgeX = AD * 1160.0;
		BoxAttIdx = 0;
		BoxDefIdx = 0;
		for (i = 0; i < SoccerBotCount; i++)
		{
			B = AllBots[i];
			if (B == None || B == SetPieceTaker || B == GK)
				continue;
			if (B.RoleIndex == 0)
			{
				B.WarpToSpot(vect(1, 0, 0) * (-AD * 1650.0), Spot);
			}
			else if (B.TeamNum == AwardTeam)
			{
				P = vect(1, 0, 0) * (EdgeX - AD * (40.0 + (BoxAttIdx % 2) * 80.0)) + vect(0, 1, 0) * (-420.0 + BoxAttIdx * 95.0);
				B.WarpToSpot(P, Spot);
				BoxAttIdx++;
			}
			else
			{
				P = vect(1, 0, 0) * (EdgeX - AD * (10.0 + (BoxDefIdx % 2) * 70.0)) + vect(0, 1, 0) * (-470.0 + BoxDefIdx * 105.0);
				B.WarpToSpot(P, Spot);
				BoxDefIdx++;
			}
		}
		return;
	}

	if (SPType == 2)
	{
		// CORNER KICK: attackers & defenders crowd the penalty box for headers!
		GK = GetTeamGK(1 - AwardTeam);
		if (GK != None)
			GK.WarpToSpot(vect(1, 0, 0) * (GoalX - AD * 55.0) + vect(0, 1, 0) * (FClamp(Spot.Y, -1.0, 1.0) * 40.0), Spot);

		BoxAttIdx = 0;
		BoxDefIdx = 0;
		for (i = 0; i < SoccerBotCount; i++)
		{
			B = AllBots[i];
			if (B == None || B == SetPieceTaker || B == GK)
				continue;
			if (B.RoleIndex == 0)
			{
				B.WarpToSpot(vect(1, 0, 0) * (-AD * 1650.0), Spot);
			}
			else if (B.TeamNum == AwardTeam && (B.RoleIndex >= 5 || B.RoleIndex == 2 || B.RoleIndex == 3))
			{
				// 6-7 attackers pack the box!
				P = vect(1, 0, 0) * (AD * (1420.0 + (BoxAttIdx % 3) * 110.0)) + vect(0, 1, 0) * (-260.0 + BoxAttIdx * 92.0);
				B.WarpToSpot(P, Spot);
				BoxAttIdx++;
			}
			else if (B.TeamNum != AwardTeam && B.RoleIndex <= 7)
			{
				// 7 defenders mark inside the box!
				P = vect(1, 0, 0) * (AD * (1480.0 + (BoxDefIdx % 3) * 100.0)) + vect(0, 1, 0) * (-290.0 + BoxDefIdx * 96.0);
				B.WarpToSpot(P, Spot);
				BoxDefIdx++;
			}
		}
		return;
	}

	if (SPType == 4)
	{
		// FREE KICK: push defenders 270 uu back; form a 3-man wall if in shooting range!
		DirToGoal = Normal((GoalPos - Spot) * vect(1, 1, 0));
		Perp.X = -DirToGoal.Y;
		Perp.Y = DirToGoal.X;
		Perp.Z = 0.0;
		WallIdx = 0;
		for (i = 0; i < SoccerBotCount; i++)
		{
			B = AllBots[i];
			if (B == None || B == SetPieceTaker || B.RoleIndex == 0)
				continue;
			if (B.TeamNum != AwardTeam)
			{
				if (VSize((GoalPos - Spot) * vect(1, 1, 0)) < 1220.0 && WallIdx < 3)
				{
					// 3-man defensive wall!
					P = Spot + DirToGoal * 270.0 + Perp * ((WallIdx - 1) * 44.0);
					B.WarpToSpot(P, Spot);
					WallIdx++;
				}
				else if (VSize((B.Location - Spot) * vect(1, 1, 0)) < 280.0)
				{
					P = Spot + Normal((B.Location - Spot) * vect(1, 1, 0)) * 290.0;
					B.WarpToSpot(P, Spot);
				}
			}
		}
		return;
	}

	// Throw-in & Goal Kick: just ensure opponents respect 200 uu distance from the ball
	for (i = 0; i < SoccerBotCount; i++)
	{
		B = AllBots[i];
		if (B == None || B == SetPieceTaker || B.RoleIndex == 0)
			continue;
		if (B.TeamNum != AwardTeam && VSize((B.Location - Spot) * vect(1, 1, 0)) < 220.0)
		{
			P = Spot + Normal((B.Location - Spot) * vect(1, 1, 0)) * 240.0;
			B.WarpToSpot(P, Spot);
		}
	}
}

// ============================================================================
// Match Clock, Events, Fireworks, Scoring
// ============================================================================
function string GetTeamTag(int Team)
{
	if (Team == 0)
		return TeamNameRed;
	return TeamNameBlue;
}

function int GetMatchMinute()
{
	local float BaseMin, Frac;
	if (CurrentHalf == 1)
		BaseMin = 0.0;
	else
		BaseMin = 45.0;
	Frac = FClamp(HalfClock / FMax(1.0, HalfDuration), 0.0, 1.0);
	return int(BaseMin + Frac * 45.0);
}

function ShowBanner(string Title, string Sub, int Team, float Dur)
{
	BannerTitle = Title;
	BannerSubtitle = Sub;
	BannerTeam = Team;
	BannerTimer = Dur;
}

function PlayGlobalSound(Sound S)
{
	local Pawn P;
	if (S == None)
		return;
	for (P = Level.PawnList; P != None; P = P.NextPawn)
	{
		if (PlayerPawn(P) != None)
			PlayerPawn(P).ClientPlaySound(S, true, true);
	}
}

function LogEvent(string Payload)
{
	Log("UTSOCCER|" $ Payload $ "|t=" $ Level.TimeSeconds $ "|min=" $ GetMatchMinute(), 'UTSoccer');
}

function ClearReplayBuffer()
{
	ReplayHead = 0;
	ReplayCount = 0;
	ReplaySampleAccum = 0.0;
}

function RecordReplaySample(float dt)
{
	local int i, Slot;

	if (!bEnableReplays || Ball == None)
		return;
	ReplaySampleAccum += dt;
	if (ReplaySampleAccum < 0.05)
		return;
	ReplaySampleAccum -= 0.05;

	Slot = ReplayHead;
	ReplayBallPos[Slot] = Ball.Location;
	ReplayBallRot[Slot] = Ball.Rotation;
	ReplayTime[Slot] = Level.TimeSeconds;
	for (i = 0; i < SoccerBotCount; i++)
		if (AllBots[i] != None)
			AllBots[i].RecordReplayFrame(Slot);

	ReplayHead = (ReplayHead + 1) % 120;
	if (ReplayCount < 120)
		ReplayCount++;
}

function SyncReplayGoreVisibility(float AtTime)
{
	local SoccerBloodPool BP;
	local SoccerCorpse CP;

	foreach AllActors(class'UTSoccer.SoccerBloodPool', BP)
		BP.bHidden = (BP.SpawnTime > AtTime);
	foreach AllActors(class'UTSoccer.SoccerCorpse', CP)
		CP.bHidden = (CP.SpawnTime > AtTime);
}

function RestoreAllGoreVisibility()
{
	local SoccerBloodPool BP;
	local SoccerCorpse CP;

	foreach AllActors(class'UTSoccer.SoccerBloodPool', BP)
		BP.bHidden = false;
	foreach AllActors(class'UTSoccer.SoccerCorpse', CP)
		CP.bHidden = false;
}

function StartGoalReplay()
{
	local int PlayFrames;

	PlayFrames = Min(ReplayCount, 96);  // Last 4.8 seconds -> captures Shot + Goal + Xan's Revenge Shock Combo!
	ReplayStartOffset = ReplayCount - PlayFrames;
	ReplayPlayPos = 0.0;
	ReplayEndHold = 0.65;
	bReplayRevengeFXDone = false;
	if (ReplayGhostCore != None)
		ReplayGhostCore.Destroy();
	ReplayGhostCore = None;
	// angle by goal type: headers side-on at goal-mouth height, long shots ride with the ball, the rest alternate
	if (LastGoalKind == 1)
		ReplayCamVariant = 2;
	else if (LastGoalKind == 2)
		ReplayCamVariant = 3;
	else
		ReplayCamVariant = (TotalGoals - 1) % 2;
	MatchPhase = 8;
	LogEvent("REPLAY_START|frames=" $ PlayFrames $ "|cam=" $ ReplayCamVariant);
}

function StepGoalReplay(float dt)
{
	local int PlayFrames, idx, f0, f1, Slot0, Slot1, i;
	local float Alpha;
	local vector BPos;
	local class<Actor> RingC, WaveC, ExploC, BurstC;

	PlayFrames = Min(ReplayCount, 96);
	if (PlayFrames < 4)
	{
		RestoreAllGoreVisibility();
		StartKickoffPhase("KICK OFF", "", -1, 1.2);
		return;
	}

	// Play at 11.5 fps (recorded at 20 fps) = crisp 0.575x broadcast slow-motion!
	ReplayPlayPos += dt * 11.5;
	idx = int(ReplayPlayPos);
	if (idx >= PlayFrames - 1)
	{
		idx = PlayFrames - 2;
		Alpha = 1.0;
		ReplayEndHold -= dt;
		if (ReplayEndHold <= 0.0)
		{
			RestoreAllGoreVisibility();
			ClearReplayBuffer();
			StartKickoffPhase("KICK OFF", "", -1, 1.2);
			return;
		}
	}
	else
	{
		Alpha = ReplayPlayPos - float(idx);
	}

	f0 = ReplayStartOffset + idx;
	f1 = f0 + 1;
	Slot0 = (ReplayHead - ReplayCount + f0 + 240) % 120;
	Slot1 = (ReplayHead - ReplayCount + f1 + 240) % 120;

	// Sync blood pools & corpses to exact replay timestamp (no pre-death blood before Xan hits!)
	CurReplayTime = ReplayTime[Slot0] + (ReplayTime[Slot1] - ReplayTime[Slot0]) * Alpha;
	SyncReplayGoreVisibility(CurReplayTime);

	// the keeper's shock ball flying in the replay (ghost copy along the recorded line)
	if (bReplayHasRevenge && bRevengeFlight && !bReplayRevengeFXDone && CurReplayTime >= RevengeLaunchTime
		&& RevengeDetTime > RevengeLaunchTime)
	{
		if (ReplayGhostCore == None)
		{
			ReplayGhostCore = Spawn(class'UTSoccer.SoccerShockCore', Self, , RevengeLaunchPos, rot(0, 0, 0));
			if (ReplayGhostCore != None)
				ReplayGhostCore.bReplayGhost = true;
		}
		if (ReplayGhostCore != None)
			ReplayGhostCore.SetLocation(RevengeLaunchPos + (RevengeDetPos - RevengeLaunchPos)
				* FClamp((CurReplayTime - RevengeLaunchTime) / (RevengeDetTime - RevengeLaunchTime), 0.0, 1.0));
	}

	// Re-fire the keeper's shock combo in the replay right at the moment of impact (beam kept longer: slow motion)
	if (bReplayHasRevenge && !bReplayRevengeFXDone && CurReplayTime >= ReplayRevengeTimestamp)
	{
		bReplayRevengeFXDone = true;
		if (ReplayGhostCore != None)
			ReplayGhostCore.Destroy();
		ReplayGhostCore = None;
		if (bRevengeFlight)
			ReplayRevengePos = RevengeDetPos - vect(0, 0, 12);
		SpawnShockBeamFX(ReplayRevengeGKPos + vect(0, 0, 14), ReplayRevengePos + vect(0, 0, 12), false, 3.0);
		RingC  = class<Actor>(DynamicLoadObject("Botpack.UT_ComboRing", class'Class'));
		WaveC  = class<Actor>(DynamicLoadObject("Botpack.ShockrifleWave", class'Class'));
		ExploC = class<Actor>(DynamicLoadObject("Botpack.ShockExplo", class'Class'));
		BurstC = class<Actor>(DynamicLoadObject("Botpack.UT_BloodBurst", class'Class'));
		if (RingC  != None) Spawn(RingC,  Self, , ReplayRevengePos + vect(0, 0, 12), rot(0, 0, 0));
		if (WaveC  != None) Spawn(WaveC,  Self, , ReplayRevengePos + vect(0, 0, 12), rot(0, 0, 0));
		if (ExploC != None) Spawn(ExploC, Self, , ReplayRevengePos + vect(0, 0, 12), rot(0, 0, 0));
		if (BurstC != None) Spawn(BurstC, Self, , ReplayRevengePos + vect(0, 0, 16), rot(0, 0, 0));
		PlayGlobalSound(Sound'Botpack.AmpFire');
	}

	if (Ball != None)
	{
		BPos = ReplayBallPos[Slot0] + (ReplayBallPos[Slot1] - ReplayBallPos[Slot0]) * Alpha;
		Ball.SetLocation(BPos);
		Ball.SetRotation(ReplayBallRot[Slot1]);
		if (Ball.Shadow != None)
			Ball.Shadow.UpdateFromBall(BPos);
	}
	for (i = 0; i < SoccerBotCount; i++)
		if (AllBots[i] != None)
			AllBots[i].ApplyReplayLerp(Slot0, Slot1, Alpha);
}

function StartPreMatchIntro()
{
	local int i;

	ClearOffside();
	ClearReplayBuffer();
	MatchPhase = 0;
	PhaseTimer = 5.0;
	IntroProgress = 0.0;
	HoldTimer = 0.0;
	if (Ball != None)
		Ball.ResetToCenter();
	for (i = 0; i < SoccerBotCount; i++)
		if (AllBots[i] != None)
			AllBots[i].WarpToKickoff(AllBots[i].TeamNum == KickoffTeam);
	if (!bHoldIntro)
	{
		PlayGlobalSound(SndPrepare);
		QueueKlassiker();
	}
}

// Rivalry call on the flyover when the match subtitle names one (e.g. a club pack's "DER KLASSIKER")
function QueueKlassiker()
{
	if (VKlassiker != None && InStr(Caps(MatchSubtitle), "KLASSIKER") >= 0)
		QueueVoice(VKlassiker, 2.2);
}

// 'socgo' from the spectator: release a held flyover (?WaitGo=1)
function ReleaseIntro()
{
	if (!bHoldIntro)
		return;
	bHoldIntro = false;
	PlayGlobalSound(SndPrepare);
	QueueKlassiker();
	LogEvent("INTRO_GO");
}

// Starting line-ups: both sides stand along the halfway area facing the main camera, which dollies past them.
function StartLineupWalk()
{
	local int i, r;
	local SoccerBot B;
	local vector P;

	ClearReplayBuffer();
	MatchPhase = 11;
	PhaseTimer = LineupDur;
	LineupProgress = 0.0;
	if (Ball != None)
		Ball.PlaceAt(vect(0, -420, 22));
	for (i = 0; i < SoccerBotCount; i++)
	{
		B = AllBots[i];
		if (B == None)
			continue;
		r = B.RoleIndex;
		if (B.TeamNum == 0)
			P = vect(-1, 0, 0) * (130.0 + (10 - r) * 96.0);
		else
			P = vect(1, 0, 0) * (130.0 + (10 - r) * 96.0);
		P += vect(0, 260, 42);
		B.WarpToSpot(P, P + vect(0, 600, 0));
	}
	PlayGlobalSound(SndCrowdGoal);
	LogEvent("LINEUP|sec=" $ int(LineupDur));
}

// One UT announcer line at a time: a call never cuts into the previous one
function Announce(Sound S, optional bool bForce)
{
	if (S == None)
		return;
	if (!bForce && Level.TimeSeconds - LastAnnounceTime < 1.6)
		return;
	LastAnnounceTime = Level.TimeSeconds;
	PlayGlobalSound(S);
}

function Sound VoiceLine(string N)
{
	return Sound(DynamicLoadObject(VoicePkg $ "." $ N, class'Sound', true));
}

function LoadVoicePack()
{
	if (VoicePkg == "")
		return;
	VGoal = VoiceLine("Goal");
	VHeader = VoiceLine("Header");
	VPenalty = VoiceLine("Penalty");
	VShootout = VoiceLine("Shootout");
	VSuddenDeath = VoiceLine("SuddenDeath");
	VSaved = VoiceLine("Saved");
	VWhatASave = VoiceLine("WhatASave");
	VOwnGoal = VoiceLine("OwnGoal");
	VRedCard = VoiceLine("RedCard");
	VKickOff = VoiceLine("KickOff");
	VFinalMinutes = VoiceLine("FinalMinutes");
	VHatTrick = VoiceLine("HatTrick");
	VHalfTime = VoiceLine("HalfTime");
	VFullTime = VoiceLine("FullTime");
	VMotm = VoiceLine("ManOfTheMatch");
	VKlassiker = VoiceLine("Klassiker");
	VRedScores = VoiceLine("RedScores");
	VBlueScores = VoiceLine("BlueScores");
	VRedWins = VoiceLine("RedWins");
	VBlueWins = VoiceLine("BlueWins");
	VOffPost = VoiceLine("OffThePost");
	LogEvent("VOICE|pkg=" $ VoicePkg $ "|goal=" $ int(VGoal != None) $ "|fulltime=" $ int(VFullTime != None));
}

// Queue an announcer line Delay real seconds from now (lines never overlap: each waits for the previous one)
function QueueVoice(Sound S, float Delay, optional string Text, optional Texture Portrait, optional int Team)
{
	local int i;
	if (S == None)
		return;
	for (i = 0; i < 6; i++)
	{
		if (VoiceQ[i] == None)
		{
			VoiceQ[i] = S;
			VoiceQT[i] = Delay;
			VoiceQText[i] = Text;
			VoiceQPortrait[i] = Portrait;
			VoiceQTeam[i] = Team;
			return;
		}
	}
}

function UpdateVoiceQueue(float RealDt)
{
	local int i;
	QuietReal += RealDt;
	for (i = 0; i < 6; i++)
	{
		if (VoiceQ[i] == None)
			continue;
		VoiceQT[i] -= RealDt;
		if (VoiceQT[i] <= 0.0)
		{
			if (Level.TimeSeconds - LastAnnounceTime < 1.4 * Level.TimeDilation)
				VoiceQT[i] = 0.25;
			else
			{
				LastAnnounceTime = Level.TimeSeconds;
				QuietReal = 0.0;
				PlayGlobalSound(VoiceQ[i]);
				if (VoiceQText[i] != "")
					PushUTFeed(VoiceQText[i], VoiceQPortrait[i], 0, VoiceQTeam[i]);
				LogEvent("SAY|" $ VoiceQ[i].Name $ "|" $ VoiceQText[i]);
				VoiceQ[i] = None;
			}
		}
	}
	// quiet stretch of open play: someone near the ball mouths off
	if (bTaunts && MatchPhase == 2 && QuietReal > 10.0)
	{
		QuietReal = -5.0 * FRand();
		BotTaunt(BotNearBall(), 0.0);
	}
}

function bool QueueBusy()
{
	local int i;
	for (i = 0; i < 6; i++)
		if (VoiceQ[i] != None)
			return true;
	return false;
}

// A bot shouts one of its own UT taunts (sound + "Name: text" in the message panel), like a player would
function BotTaunt(SoccerBot B, float Delay)
{
	local class<ChallengeVoicePack> V;
	local int i;
	if (!bTaunts)
		return;
	if (B == None || B.bEliminated)
	{
		LogEvent("TAUNT_SKIP|nobot");
		return;
	}
	V = B.SoccerVoice;
	if (V == None || V.default.numTaunts <= 0)
		V = class'Botpack.VoiceMaleTwo';
	i = Rand(V.default.numTaunts);
	if (V.default.TauntSound[i] == None)
	{
		LogEvent("TAUNT_SKIP|nosound|" $ V.Name $ "|" $ i);
		return;
	}
	QueueVoice(V.default.TauntSound[i], Delay, B.DisplayName $ ": " $ V.default.TauntString[i], B.PortraitTex, B.TeamNum);
}

function SoccerBot BotNearBall()
{
	local int i, n;
	local SoccerBot Pick[4];
	local float D;
	if (Ball == None)
		return None;
	for (i = 0; i < SoccerBotCount && n < 4; i++)
	{
		if (AllBots[i] == None || AllBots[i].bEliminated || AllBots[i].RoleIndex == 0)
			continue;
		D = VSize(AllBots[i].Location - Ball.Location);
		if (D < 900.0)
		{
			Pick[n] = AllBots[i];
			n++;
		}
	}
	if (n > 0)
		return Pick[Rand(n)];
	// nobody close to the ball: any outfielder
	for (i = 0; i < 12; i++)
	{
		n = Rand(SoccerBotCount);
		if (AllBots[n] != None && !AllBots[n].bEliminated && AllBots[n].RoleIndex != 0)
			return AllBots[n];
	}
	return None;
}

function OnWoodworkHit(int Side, bool bCrossbar)
{
	PlayGlobalSound(SndCrowdOoh);
	if (MatchPhase == 10)
	{
		if (bCrossbar)
			ResolveShootoutKick(false, "OFF THE CROSSBAR!!");
		else
			ResolveShootoutKick(false, "OFF THE POST!!");
		return;
	}
	if (bCrossbar)
	{
		ShowBanner("CROSSBAR!!", "RATTLES THE WOODWORK!", -1, 1.5);
		LogEvent("CROSSBAR|side=" $ Side);
	}
	else
	{
		ShowBanner("OFF THE POST!!", "INCHES AWAY!", -1, 1.5);
		QueueVoice(VOffPost, 0.3);
		LogEvent("POST|side=" $ Side);
	}
}

function ComputeManOfTheMatch()
{
	local int i, WinTeam, Whole, Tenths;
	local float BestVal, Val;
	local SoccerBot B, Best;
	local string RatingStr, Reason;

	if (bAnnihilationWin && AnnihilationWinner >= 0)
	{
		WinTeam = AnnihilationWinner;
		ShowBanner("ANNIHILATION - " $ GetTeamTag(WinTeam) $ " WINS!", "ALL OPPONENT OUTFIELDERS ELIMINATED!", WinTeam, 999.0);
	}
	else if (bHadShootout && ShootoutWinner >= 0)
		WinTeam = ShootoutWinner;
	else if (ScoreRed > ScoreBlue)
		WinTeam = 0;
	else if (ScoreBlue > ScoreRed)
		WinTeam = 1;
	else
		WinTeam = -1;

	BestVal = -1.0;
	for (i = 0; i < SoccerBotCount; i++)
	{
		B = AllBots[i];
		if (B == None)
			continue;
		Val = B.MatchRating;
		if (WinTeam >= 0 && B.TeamNum == WinTeam)
			Val += 0.35;
		if (Val > BestVal)
		{
			BestVal = Val;
			Best = B;
		}
	}
	if (Best == None)
		return;

	MotmTeam = Best.TeamNum;
	Whole = int(Best.MatchRating);
	Tenths = int((Best.MatchRating - float(Whole)) * 10.0 + 0.5);
	if (Tenths >= 10) { Whole++; Tenths = 0; }
	RatingStr = Whole $ "." $ Tenths;

	MotmLabel = "#" $ Best.SquadNumber $ " " $ Best.DisplayName $ " (" $ GetTeamTag(Best.TeamNum) $ ")  -  " $ RatingStr;
	if (Best.GoalsScored >= 2)
		Reason = Best.GoalsScored $ " GOALS";
	else if (Best.GoalsScored == 1 && Best.Assists >= 1)
		Reason = "1 GOAL, " $ Best.Assists $ " ASSIST";
	else if (Best.GoalsScored == 1)
		Reason = "1 GOAL";
	else if (Best.SavesMade >= 1)
		Reason = Best.SavesMade $ " BIG SAVES";
	else if (Best.Assists >= 1)
		Reason = Best.Assists $ " ASSISTS";
	else
		Reason = "DOMINANT DISPLAY";
	MotmDetail = Reason;
	LogEvent("MOTM|team=" $ MotmTeam $ "|player=" $ Best.DisplayName $ "|rating=" $ RatingStr $ "|detail=" $ Reason);

	// Also compute MOST BRUTAL PLAYER (highest frags)!
	Best = None;
	BestVal = 0.0;
	for (i = 0; i < SoccerBotCount; i++)
	{
		B = AllBots[i];
		if (B != None && float(B.Frags) > BestVal)
		{
			BestVal = float(B.Frags);
			Best = B;
		}
	}
	if (Best != None && Best.Frags > 0)
		BrutalLabel = "#" $ Best.SquadNumber $ " " $ Best.DisplayName $ " (" $ GetTeamTag(Best.TeamNum) $ ") - " $ Best.Frags $ " FRAGS";
	else
		BrutalLabel = "";
}

// ============================================================================
// Penalty Shootout (Phases 9 & 10)
// ============================================================================
function int ShootoutRoleForIndex(int KickIdx)
{
	// Order of penalty takers: ST -> RCM -> LW -> RW -> LCM -> CDM -> RB -> LB -> LCB -> RCB
	switch (KickIdx % 10)
	{
		case 0:  return 9;
		case 1:  return 7;
		case 2:  return 8;
		case 3:  return 10;
		case 4:  return 5;
		case 5:  return 6;
		case 6:  return 4;
		case 7:  return 1;
		case 8:  return 2;
		default: return 3;
	}
}

function StartPenaltyShootout()
{
	local int i;

	bInShootout = true;
	bHadShootout = true;
	ShootoutScore[0] = 0;
	ShootoutScore[1] = 0;
	ShootoutTaken[0] = 0;
	ShootoutTaken[1] = 0;
	ShootoutWinner = -1;
	for (i = 0; i < 10; i++)
	{
		ShootoutHist0[i] = 0;
		ShootoutHist1[i] = 0;
	}
	ShootoutKickerTeam = Rand(2);
	LogEvent("SHOOTOUT_START|first=" $ ShootoutKickerTeam);
	QueueVoice(VShootout, 0.6);
	SetupNextShootoutKick();
}

function SetupNextShootoutKick()
{
	local int i, KickerRole, AttIdx, DefIdx;
	local SoccerBot GK, B;
	local vector Spot, P;

	Spot = vect(-1440, 0, 18);  // West penalty spot
	SetPieceSpot = Spot;
	SetPieceTeam = ShootoutKickerTeam;
	SetPieceType = 5;

	KickerRole = ShootoutRoleForIndex(ShootoutTaken[ShootoutKickerTeam]);
	SetPieceTaker = GetTeamRole(ShootoutKickerTeam, KickerRole);
	GK = GetTeamGK(1 - ShootoutKickerTeam);

	Ball.PlaceAt(Spot);
	if (SetPieceTaker != None)
		SetPieceTaker.WarpToSpot(vect(-1340, 0, 42), vect(-1800, 0, 42));
	if (GK != None)
		GK.WarpToSpot(vect(-1774, 0, 42), Spot);

	// Line up all remaining 20 players at the center circle watching the drama!
	AttIdx = 0;
	DefIdx = 0;
	for (i = 0; i < SoccerBotCount; i++)
	{
		B = AllBots[i];
		if (B == None || B == SetPieceTaker || B == GK)
			continue;
		if (B.TeamNum == 0)
		{
			P = vect(-40, 0, 42) + vect(0, 1, 0) * (-450.0 + AttIdx * 90.0);
			B.WarpToSpot(P, Spot);
			AttIdx++;
		}
		else
		{
			P = vect(40, 0, 42) + vect(0, 1, 0) * (-450.0 + DefIdx * 90.0);
			B.WarpToSpot(P, Spot);
			DefIdx++;
		}
	}

	MatchPhase = 9;
	PhaseTimer = 1.85;
	bShootoutKickResolved = false;
	if (SetPieceTaker != None)
		ShowBanner("PENALTY SHOOTOUT", "#" $ SetPieceTaker.SquadNumber $ " " $ SetPieceTaker.DisplayName $ " (" $ GetTeamTag(ShootoutKickerTeam) $ ") STEPS UP!", ShootoutKickerTeam, 1.8);
}

function ResolveShootoutKick(bool bScored, string Msg)
{
	local int Slot, Rem0, Rem1;

	if (!bInShootout || bShootoutKickResolved)
		return;
	bShootoutKickResolved = true;

	Slot = Clamp(ShootoutTaken[ShootoutKickerTeam], 0, 9);
	if (bScored)
	{
		ShootoutScore[ShootoutKickerTeam]++;
		if (ShootoutKickerTeam == 0) ShootoutHist0[Slot] = 1;
		else ShootoutHist1[Slot] = 1;
		PlayGlobalSound(SndCrowdGoal);
		SpawnGoalFireworks(-1, ShootoutKickerTeam);
		ShowBanner("SCORED!!", SetPieceTaker.DisplayName $ " BURIES IT!  (" $ ShootoutScore[0] $ " - " $ ShootoutScore[1] $ ")", ShootoutKickerTeam, 1.8);
	}
	else
	{
		if (ShootoutKickerTeam == 0) ShootoutHist0[Slot] = 2;
		else ShootoutHist1[Slot] = 2;
		PlayGlobalSound(SndCrowdOoh);
		ShowBanner(Msg, GetTeamTag(1 - ShootoutKickerTeam) $ " STAYS ALIVE!  (" $ ShootoutScore[0] $ " - " $ ShootoutScore[1] $ ")", 1 - ShootoutKickerTeam, 1.8);
	}
	ShootoutTaken[ShootoutKickerTeam]++;
	LogEvent("SHOOTOUT_KICK|team=" $ ShootoutKickerTeam $ "|kicker=" $ SetPieceTaker.DisplayName $ "|scored=" $ int(bScored) $ "|pens=" $ ShootoutScore[0] $ "-" $ ShootoutScore[1]);

	// Check FIFA shootout win condition (Best-of-5 early clinch OR Sudden Death after 5 each!)
	if (ShootoutTaken[0] <= 5 && ShootoutTaken[1] <= 5)
	{
		Rem0 = 5 - ShootoutTaken[0];
		Rem1 = 5 - ShootoutTaken[1];
		if (ShootoutScore[0] > ShootoutScore[1] + Rem1)
			ShootoutWinner = 0;
		else if (ShootoutScore[1] > ShootoutScore[0] + Rem0)
			ShootoutWinner = 1;
	}
	else if (ShootoutTaken[0] == ShootoutTaken[1])
	{
		if (ShootoutScore[0] > ShootoutScore[1])
			ShootoutWinner = 0;
		else if (ShootoutScore[1] > ShootoutScore[0])
			ShootoutWinner = 1;
	}
	if (ShootoutTaken[0] >= 10 && ShootoutTaken[1] >= 10 && ShootoutWinner < 0)
		ShootoutWinner = Rand(2);
	if (ShootoutWinner < 0 && !bSaidSuddenDeath && ShootoutTaken[0] == 5 && ShootoutTaken[1] == 5)
	{
		bSaidSuddenDeath = true;
		QueueVoice(VSuddenDeath, 0.9);
	}

	ShootoutPostKickHold = 1.6;
}

function FinishMatchFinal()
{
	local float TotPoss;
	local int PossPctRed, PossPctBlue, i, WinTeam;

	StartDrama(0.45, 1.8);
	bInShootout = false;
	MatchPhase = 5;
	ComputeManOfTheMatch();
	TotPoss = FMax(1.0, PossRedTime + PossBlueTime);
	PossPctRed = int((PossRedTime / TotPoss) * 100.0 + 0.5);
	PossPctBlue = 100 - PossPctRed;

	if (bAnnihilationWin && AnnihilationWinner >= 0)
	{
		WinTeam = AnnihilationWinner;
		ShowBanner("ANNIHILATION - " $ GetTeamTag(WinTeam) $ " WINS!", "ALL OPPONENT OUTFIELDERS ELIMINATED!", WinTeam, 999.0);
	}
	else if (bHadShootout && ShootoutWinner >= 0)
	{
		WinTeam = ShootoutWinner;
		ShowBanner("FULL TIME - " $ GetTeamTag(WinTeam) $ " WINS ON PENS!",
			ClubFullName[0] $ " " $ ScoreRed $ "-" $ ScoreBlue $ " (" $ ShootoutScore[0] $ "-" $ ShootoutScore[1] $ " PENS) " $ ClubFullName[1], WinTeam, 999.0);
		LogEvent("SHOOTOUT_WIN|winner=" $ WinTeam $ "|pens=" $ ShootoutScore[0] $ "-" $ ShootoutScore[1]);
	}
	else if (ScoreRed > ScoreBlue)
	{
		WinTeam = 0;
		ShowBanner("FULL TIME - " $ TeamNameRed $ " WINS!", ClubFullName[0] $ "  " $ ScoreRed $ " - " $ ScoreBlue $ "  " $ ClubFullName[1], 0, 999.0);
	}
	else if (ScoreBlue > ScoreRed)
	{
		WinTeam = 1;
		ShowBanner("FULL TIME - " $ TeamNameBlue $ " WINS!", ClubFullName[0] $ "  " $ ScoreRed $ " - " $ ScoreBlue $ "  " $ ClubFullName[1], 1, 999.0);
	}
	else
	{
		WinTeam = -1;
		ShowBanner("FULL TIME - DRAW!", ClubFullName[0] $ "  " $ ScoreRed $ " - " $ ScoreBlue $ "  " $ ClubFullName[1], -1, 999.0);
	}

	PlayGlobalSound(SndWhistleFT);
	if (VoicePkg != "" && VFullTime != None)
	{
		QueueVoice(VFullTime, 0.9);
		if (WinTeam == 0 && GetTeamTag(0) == "RED" && VRedWins != None)
			QueueVoice(VRedWins, 2.4);
		else if (WinTeam == 1 && GetTeamTag(1) == "BLU" && VBlueWins != None)
			QueueVoice(VBlueWins, 2.4);
		else if (WinTeam >= 0)
			QueueVoice(SndWinner, 2.4);
		QueueVoice(VMotm, 6.5);
	}
	else
		PlayGlobalSound(SndWinner);
	for (i = 0; i < SoccerBotCount; i++)
		if (AllBots[i] != None)
			AllBots[i].StartCelebration(WinTeam >= 0 && AllBots[i].TeamNum == WinTeam, AllBots[i].Location, false);

	LogEvent("FULLTIME|score=" $ ScoreRed $ "-" $ ScoreBlue
		$ "|shots=" $ ShotsRed $ "-" $ ShotsBlue
		$ "|saves=" $ SavesRed $ "-" $ SavesBlue
		$ "|corners=" $ CornersRed $ "-" $ CornersBlue
		$ "|fouls=" $ FoulsRed $ "-" $ FoulsBlue
		$ "|yellows=" $ YellowsRed $ "-" $ YellowsBlue
		$ "|offsides=" $ OffsidesRed $ "-" $ OffsidesBlue
		$ "|throws=" $ ThrowInsCount
		$ "|pens=" $ PenaltiesCount
		$ "|frags=" $ FragsRed $ "-" $ FragsBlue
		$ "|alive=" $ GetAliveCount(0) $ "-" $ GetAliveCount(1)
		$ "|poss=" $ PossPctRed $ "-" $ PossPctBlue);
}

function StartKickoffPhase(string Title, string Sub, int Team, float Dur)
{
	local int i;

	ClearOffside();
	ClearReplayBuffer();
	MatchPhase = 1;
	SetPieceType = 0;
	PhaseTimer = Dur;
	ShowBanner(Title, Sub, Team, Dur);
	if (Title == "KICK OFF!")
		QueueVoice(VKickOff, Dur * 0.55);

	if (Ball != None)
		Ball.ResetToCenter();

	for (i = 0; i < SoccerBotCount; i++)
	{
		if (AllBots[i] != None)
			AllBots[i].WarpToKickoff(AllBots[i].TeamNum == KickoffTeam);
	}
}

function OnShotTaken(SoccerBot Shooter)
{
	if (Shooter == None)
		return;
	if (Shooter.TeamNum == 0)
		ShotsRed++;
	else
		ShotsBlue++;
	LogEvent("SHOT|team=" $ Shooter.TeamNum $ "|player=" $ Shooter.DisplayName);
}

function OnGoalkeeperSave(SoccerBot GK)
{
	if (GK == None)
		return;
	GK.SavesMade++;
	GK.MatchRating = FMin(9.9, GK.MatchRating + 0.55);

	if (MatchPhase == 10)
	{
		if (VSaved != None)
			QueueVoice(VSaved, 0.0);
		else
			PlayGlobalSound(SndNiceCatch);
		ResolveShootoutKick(false, "SAVED BY " $ GK.DisplayName $ "!!");
		return;
	}
	if (GK.TeamNum == 0)
		SavesRed++;
	else
		SavesBlue++;
	PlayGlobalSound(SndCrowdOoh);
	if (MatchPhase == 7)
	{
		MatchPhase = 2;
		ShowBanner("PENALTY SAVED!", GK.DisplayName $ " DENIES THE SPOT KICK!", GK.TeamNum, 2.2);
		if (VSaved != None)
			QueueVoice(VSaved, 0.0);
		else
			PlayGlobalSound(SndNiceCatch);
	}
	else
	{
		ShowBanner("WHAT A SAVE!", GK.DisplayName $ " (#" $ GK.SquadNumber $ ")", GK.TeamNum, 1.5);
		if (VWhatASave != None && FRand() < 0.5)
			QueueVoice(VWhatASave, 0.2);
		else if (FRand() < 0.45)
			PlayGlobalSound(SndNiceCatch);
	}
	LogEvent("SAVE|team=" $ GK.TeamNum $ "|gk=" $ GK.DisplayName);
}

function SpawnGoalFireworks(int ScoredSide, int ScoringTeam)
{
	local vector FXPos;
	local class<Actor> RingClass, SparkC;

	FXPos = vect(1, 0, 0) * (ScoredSide * 1810.0) + vect(0, 0, 80);
	if (ScoringTeam == 0)
		RingClass = class<Actor>(DynamicLoadObject("Botpack.UT_RingExplosion3", class'Class'));
	else
		RingClass = class<Actor>(DynamicLoadObject("Botpack.UT_RingExplosion", class'Class'));
	if (RingClass == None)
		RingClass = class<Actor>(DynamicLoadObject("Botpack.UT_RingExplosion", class'Class'));
	if (RingClass != None)
		Spawn(RingClass, Self, , FXPos, rot(0, 0, 0));

	SparkC = class<Actor>(DynamicLoadObject("Botpack.UT_Sparks", class'Class'));
	if (SparkC != None)
	{
		Spawn(SparkC, Self, , FXPos + vect(0, -140, 20), rot(8000, 0, 0));
		Spawn(SparkC, Self, , FXPos + vect(0, 140, 20), rot(8000, 32768, 0));
	}
}

function OnGoalScored(int ScoredSide)
{
	local int ScoringTeam, LeadDiff, MyScore, OppScore, i, MatchMin, ShotKmh;
	local SoccerBot Scorer, Assister;
	local string ScorerLabel, CalloutTag, MetaStr;
	local Sound AnnSnd;
	local bool bWasHeader;

	if (MatchPhase == 10)
	{
		ResolveShootoutKick(true, "SCORED!!");
		return;
	}
	if (MatchPhase != 2 && MatchPhase != 7)
		return;
	ClearOffside();

	ScoringTeam = 1 - DefendingTeamForSide(ScoredSide);
	LastGoalSide = ScoredSide;
	bWasHeader = (Ball != None && Ball.bWasHeaderShot);
	ShotCamTimer = 0.0;
	StartDrama(0.3, 1.1);
	LastGoalKind = 0;
	if (bWasHeader)
		LastGoalKind = 1;
	else if (Ball != None && VSize((Ball.LastKickPos - vect(1, 0, 0) * (ScoredSide * 1800.0)) * vect(1, 1, 0)) > 950.0)
		LastGoalKind = 2;
	ShotKmh = 0;
	if (Ball != None)
		ShotKmh = Ball.LastShotSpeedKmh;

	if (ScoringTeam == 0)
	{
		ScoreRed++;
		MyScore = ScoreRed;
		OppScore = ScoreBlue;
	}
	else
	{
		ScoreBlue++;
		MyScore = ScoreBlue;
		OppScore = ScoreRed;
	}
	TotalGoals++;
	MatchMin = Clamp(GetMatchMinute() + 1, 1, 90);

	Scorer = Ball.LastToucher;
	Assister = Ball.AssistToucher;
	LastScorer = Scorer;
	GoalFocusPos = vect(1, 0, 0) * (ScoredSide * 1800.0) + vect(0, 0, 75);

	if (Scorer != None && Scorer.TeamNum == ScoringTeam)
	{
		Scorer.GoalsScored++;
		Scorer.MatchRating = FMin(9.9, Scorer.MatchRating + 1.35);
		if (Scorer.GoalsScored >= 2)
		{
			Scorer.bHasBounty = true;
			Scorer.UpdateAuraVisuals();
		}
		if (MatchPhase == 7)
			ScorerLabel = "#" $ Scorer.SquadNumber $ " " $ Scorer.DisplayName $ " (PEN)  " $ MatchMin $ "'";
		else
			ScorerLabel = "#" $ Scorer.SquadNumber $ " " $ Scorer.DisplayName $ "  " $ MatchMin $ "'";
	}
	else if (Scorer != None)
	{
		ScorerLabel = Scorer.DisplayName $ " (OG)  " $ MatchMin $ "'";
	}
	else
	{
		ScorerLabel = GetTeamTag(ScoringTeam) $ " GOAL  " $ MatchMin $ "'";
	}

	// Build Assist + Shot Speed km/h metadata line!
	MetaStr = "";
	if (MatchPhase != 7 && Assister != None && Assister != Scorer && Assister.TeamNum == ScoringTeam)
	{
		Assister.Assists++;
		Assister.MatchRating = FMin(9.9, Assister.MatchRating + 0.65);
		MetaStr = "ASSIST: #" $ Assister.SquadNumber $ " " $ Assister.DisplayName;
	}
	if (ShotKmh >= 65)
	{
		if (MetaStr != "")
			MetaStr = MetaStr $ "   *   " $ ShotKmh $ " KM/H";
		else
			MetaStr = ShotKmh $ " KM/H STRIKE";
	}

	// Contextually accurate UT99 Crossover Announcer callout!
	LeadDiff = MyScore - OppScore;  // >0 = leading, ==0 = equalizer, <0 = still trailing!
	CalloutTag = GetTeamTag(ScoringTeam) $ " SCORES!";
	AnnSnd = SndKillingSpree;

	if (TotalGoals == 1)
	{
		CalloutTag = "FIRST BLOOD!";
		AnnSnd = SndFirstBlood;
	}
	else if (Scorer != None && Scorer.TeamNum == ScoringTeam && Scorer.GoalsScored >= 4)
	{
		CalloutTag = "MONSTER KILL! (" $ Scorer.GoalsScored $ " GOALS)";
		AnnSnd = SndMonsterKill;
	}
	else if (Scorer != None && Scorer.TeamNum == ScoringTeam && Scorer.GoalsScored == 3)
	{
		CalloutTag = "HAT TRICK  -  TRIPLE KILL!";
		AnnSnd = SndTripleKill;
	}
	else if (Scorer != None && Scorer.TeamNum == ScoringTeam && Scorer.GoalsScored == 2)
	{
		CalloutTag = "BRACE  -  DOUBLE KILL!";
		AnnSnd = SndDoubleKill;
	}
	else if (bWasHeader)
	{
		CalloutTag = "HEADER  -  HEADSHOT!";
		AnnSnd = SndHeadshot;
	}
	else if (LeadDiff == 0)
	{
		// Equalizer (e.g. 1-1, 2-2) -> NEVER say "Taken the lead!"
		CalloutTag = "EQUALIZER!  ALL SQUARE!";
		AnnSnd = SndRampage;
	}
	else if (LeadDiff == 1)
	{
		// Just took the lead (e.g. 2-1, 3-2)
		CalloutTag = "TAKEN THE LEAD!";
		AnnSnd = SndTakenLead;
	}
	else if (LeadDiff >= 5)
	{
		CalloutTag = "GODLIKE!";
		AnnSnd = SndGodLike;
	}
	else if (LeadDiff == 4)
	{
		CalloutTag = "UNSTOPPABLE!";
		AnnSnd = SndUnstoppable;
	}
	else if (LeadDiff == 3)
	{
		CalloutTag = "DOMINATING!";
		AnnSnd = SndDominating;
	}
	else if (LeadDiff == 2)
	{
		CalloutTag = "EXTENDING THE LEAD!";
		AnnSnd = SndKillingSpree;
	}
	else
	{
		// Still trailing (e.g. pulling back to 1-2 or 2-3)
		CalloutTag = "FIGHTING BACK!";
		AnnSnd = SndKillingSpree;
	}

	if (GoalLogCount < 12)
	{
		GoalLog[GoalLogCount] = "[" $ GetTeamTag(ScoringTeam) $ "] " $ ScorerLabel;
		GoalLogCount++;
	}

	SpawnGoalFireworks(ScoredSide, ScoringTeam);
	PlayGlobalSound(SndCrowdGoal);
	if (VoicePkg != "" && VGoal != None)
	{
		// football call first, the UT kill-streak call after it
		if (Scorer != None && Scorer.TeamNum != ScoringTeam)
			QueueVoice(VOwnGoal, 0.0);
		else if (Scorer != None && Scorer.GoalsScored == 3)
			QueueVoice(VHatTrick, 0.0);
		else if (bWasHeader)
			QueueVoice(VHeader, 0.0);
		else if (TotalGoals > 1 && FRand() < 0.5 && GetTeamTag(ScoringTeam) == "RED" && VRedScores != None)
			QueueVoice(VRedScores, 0.0);
		else if (TotalGoals > 1 && FRand() < 0.5 && GetTeamTag(ScoringTeam) == "BLU" && VBlueScores != None)
			QueueVoice(VBlueScores, 0.0);
		else
			QueueVoice(VGoal, 0.0);
		if (AnnSnd != SndHeadshot && AnnSnd != SndTripleKill)
			QueueVoice(AnnSnd, 1.6);
	}
	else
		PlayGlobalSound(AnnSnd);
	if (Scorer != None && Scorer.TeamNum == ScoringTeam && FRand() < 0.75)
		BotTaunt(Scorer, 3.2);

	// Drive Pro Lower-Third Goal Card (leaves pitch & celebration 100% unobstructed!)
	GoalCardScorer = ScorerLabel;
	GoalCardCallout = CalloutTag;
	GoalCardMeta = MetaStr;
	GoalCardTeam = ScoringTeam;
	GoalCardTimer = 6.5;
	BannerTimer = 0.0;

	MatchPhase = 3;
	SetPieceType = 0;
	PhaseTimer = 3.25;
	ReplayGoalTimestamp = Level.TimeSeconds;
	bReplayHasRevenge = false;
	ReplayPostGoalRec = 2.45;  // Capture BOTH the goal AND Xan's full Shock Combo vaporization in slow-mo replay!!
	KickoffTeam = 1 - ScoringTeam;

	// Schedule Invincible Goalkeeper's Shock Combo Revenge on the Scorer!!
	GoalieRevengeGK = GetTeamGK(1 - ScoringTeam);
	GoalieRevengeTarget = Scorer;
	if (Scorer != None)
	{
		if (bWasHeader)
			PushUTFeed(Scorer.DisplayName $ " headed home a " $ ShotKmh $ " KM/H missile! (" $ ScoreRed $ "-" $ ScoreBlue $ ")", Scorer.PortraitTex, 2, ScoringTeam);
		else
			PushUTFeed(Scorer.DisplayName $ " buried a " $ ShotKmh $ " KM/H screamer! (" $ ScoreRed $ "-" $ ScoreBlue $ ")", Scorer.PortraitTex, 2, ScoringTeam);
	}
	if (GoalieRevengeGK != None && Scorer != None && !Scorer.bEliminated && !Scorer.bIsInvincibleGK)
		GoalieRevengeTimer = 0.65;
	else
		GoalieRevengeTimer = 0.0;

	for (i = 0; i < SoccerBotCount; i++)
		if (AllBots[i] != None)
			AllBots[i].StartCelebration(AllBots[i].TeamNum == ScoringTeam, GoalFocusPos, AllBots[i] == Scorer);

	LogEvent("GOAL|team=" $ ScoringTeam $ "|scorer=" $ ScorerLabel $ "|tag=" $ CalloutTag $ "|score=" $ ScoreRed $ "-" $ ScoreBlue);
}

function AssignPressRanks()
{
	local int t, i, Best0, Best1;
	local float D0, D1, D;
	local SoccerBot B;

	for (t = 0; t < 2; t++)
	{
		Best0 = -1; Best1 = -1;
		D0 = 99999.0; D1 = 99999.0;
		for (i = 0; i < SoccerBotCount; i++)
		{
			B = AllBots[i];
			if (B == None || B.bEliminated || B.TeamNum != t)
				continue;
			B.PressRank = 99;
			if (B.RoleIndex == 0)
				continue;
			D = VSize((B.Location - Ball.Location) * vect(1, 1, 0));
			if (D < D0)
			{
				D1 = D0; Best1 = Best0;
				D0 = D;  Best0 = i;
			}
			else if (D < D1)
			{
				D1 = D;  Best1 = i;
			}
		}
		if (Best0 >= 0) AllBots[Best0].PressRank = 0;
		if (Best1 >= 0) AllBots[Best1].PressRank = 1;
	}
}

function Tick(float DeltaTime)
{
	local float dt;
	local int s;
	local Pawn P;

	dt = FMin(DeltaTime, 0.033);
	if (bDrama)
		UpdateDrama(DeltaTime / FMax(Level.TimeDilation, 0.05));
	if (VoicePkg != "" || bTaunts)
		UpdateVoiceQueue(DeltaTime / FMax(Level.TimeDilation, 0.05));
	for (s = 0; s < SimSpeed; s++)
		StepMatch(dt);

	// Drive broadcast spectator camera every real frame (immune to PlayerPawn state shadowing!)
	for (P = Level.PawnList; P != None; P = P.NextPawn)
		if (SoccerSpectator(P) != None)
			SoccerSpectator(P).UpdateBroadcastCam(dt);
}

// Slow motion in real seconds: ease into the target dilation, hold, ease back to normal speed
function StartDrama(float Dilation, float HoldReal)
{
	if (!bDrama)
		return;
	DramaDil = Dilation;
	DramaHold = FMax(DramaHold, HoldReal);
}

function UpdateDrama(float RealDt)
{
	local float Target;

	RealDt = FMin(RealDt, 0.1);
	if (ShotCamTimer > 0.0)
		ShotCamTimer = FMax(0.0, ShotCamTimer - RealDt);
	if (ShotDramaCooldown > 0.0)
		ShotDramaCooldown -= RealDt;
	Target = 1.0;
	if (DramaHold > 0.0 && MatchPhase != 8)
	{
		DramaHold -= RealDt;
		Target = DramaDil;
	}
	Level.TimeDilation = Level.TimeDilation + (Target - Level.TimeDilation) * FMin(1.0, RealDt * 7.0);
	if (Abs(Level.TimeDilation - Target) < 0.01)
		Level.TimeDilation = Target;
}

// From SoccerBall.KickBall: a shot struck near goal gets slow motion and the live goal-line camera
function OnShotStruck(SoccerBot Kicker, vector Dir)
{
	local int Side;
	local float Dist;

	if (!bDrama || MatchPhase != 2 || ShotDramaCooldown > 0.0 || Ball == None)
		return;
	if (Dir.X >= 0.0) Side = 1; else Side = -1;
	Dist = VSize((Ball.Location - vect(1, 0, 0) * (Side * PITCH_GOAL_X)) * vect(1, 1, 0));
	if (Dist > 1350.0)
		return;
	ShotCamSide = Side;
	ShotCamTimer = 1.5;
	ShotDramaCooldown = 9.0;
	StartDrama(0.42, 0.75);
}

function StepMatch(float dt)
{
	local float RemSec;
	local int i, idx, HalfCount, SecInt;

	// Loop continuous stadium crowd murmur during real-time broadcasts!
	if (SimSpeed == 1 && SndCrowdAmb != None)
	{
		AmbienceTimer -= dt;
		if (AmbienceTimer <= 0.0)
		{
			AmbienceTimer = 4.85;
			PlayGlobalSound(SndCrowdAmb);
		}
	}

	if (BannerTimer > 0.0)
		BannerTimer = FMax(0.0, BannerTimer - dt);
	if (CardFlashTimer > 0.0)
		CardFlashTimer = FMax(0.0, CardFlashTimer - dt);
	if (GoalCardTimer > 0.0)
		GoalCardTimer = FMax(0.0, GoalCardTimer - dt);
	for (i = 0; i < KillFeedCount; i++)
		if (KillFeedTimer[i] > 0.0)
			KillFeedTimer[i] = FMax(0.0, KillFeedTimer[i] - dt);

	// Phase 0: Pre-Match Stadium Flyover & Starting XI Lineup Intro!
	if (MatchPhase == 0)
	{
		if (bHoldIntro)
		{
			HoldTimer += dt;
			if (HoldTimer > 25.0)
				ReleaseIntro();
			return;
		}
		PhaseTimer -= dt;
		IntroProgress = FClamp(1.0 - (PhaseTimer / 5.0), 0.0, 1.0);
		if (PhaseTimer <= 0.0)
		{
			if (bLineupWalk)
				StartLineupWalk();
			else
				StartKickoffPhase("KICK OFF!", MatchSubtitle, -1, 1.4);
		}
		return;
	}

	// Phase 11: starting line-ups walk-past
	if (MatchPhase == 11)
	{
		PhaseTimer -= dt;
		LineupProgress = FClamp(1.0 - (PhaseTimer / LineupDur), 0.0, 1.0);
		if (PhaseTimer <= 0.0)
		{
			StartKickoffPhase("KICK OFF!", MatchSubtitle, -1, 1.6);
			Announce(SndPrepare, true);
		}
		return;
	}

	// Phase 8: Instant Slow-Mo Goal Replay!
	if (MatchPhase == 8)
	{
		StepGoalReplay(dt);
		return;
	}

	// Phase 9: Penalty Shootout Setup
	if (MatchPhase == 9)
	{
		PhaseTimer -= dt;
		if (PhaseTimer <= 0.0)
		{
			MatchPhase = 10;
			PenaltyFlightTimer = 2.0;
			PlayGlobalSound(SndWhistle);
			if (SetPieceTaker != None)
				SetPieceTaker.ExecuteSetPieceKick(5);
		}
		return;
	}

	if (Ball != None)
		Ball.AdvanceBall(dt);

	// Phase 10: Penalty Shootout Kick Flight!
	if (MatchPhase == 10)
	{
		for (i = 0; i < SoccerBotCount; i++)
			if (AllBots[i] != None)
				AllBots[i].ThinkSoccer(dt);
		if (bShootoutKickResolved)
		{
			ShootoutPostKickHold -= dt;
			if (ShootoutPostKickHold <= 0.0)
			{
				if (ShootoutWinner >= 0)
					FinishMatchFinal();
				else
				{
					ShootoutKickerTeam = 1 - ShootoutKickerTeam;
					SetupNextShootoutKick();
				}
			}
		}
		else
		{
			PenaltyFlightTimer -= dt;
			if (PenaltyFlightTimer <= 0.0)
				ResolveShootoutKick(false, "STOPPED!");
		}
		return;
	}

	// Phase 1: Kickoff countdown
	if (MatchPhase == 1)
	{
		PhaseTimer -= dt;
		if (PhaseTimer <= 0.0)
		{
			MatchPhase = 2;
			PlayGlobalSound(SndWhistle);
			for (i = 0; i < SoccerBotCount; i++)
			{
				if (AllBots[i] != None && !AllBots[i].bEliminated && AllBots[i].TeamNum == KickoffTeam && (AllBots[i].RoleTag == "ST" || AllBots[i].RoleIndex == 9))
				{
					Ball.ClaimBall(AllBots[i], false);
					break;
				}
			}
			if (Ball.Holder == None)
				Ball.ClaimBall(GetNearestOutfieldBot(KickoffTeam, vect(0, 0, 42)), false);
			LogEvent("KICKOFF|half=" $ CurrentHalf $ "|team=" $ KickoffTeam);
		}
		return;
	}

	// Phase 3: Goal celebration + XAN GOALKEEPER SHOCK COMBO EXECUTION!!
	if (MatchPhase == 3)
	{
		if (GoalieRevengeTimer > 0.0)
		{
			GoalieRevengeTimer -= dt;
			if (GoalieRevengeTimer <= 0.0 && GoalieRevengeGK != None && GoalieRevengeTarget != None && !GoalieRevengeTarget.bEliminated)
			{
				LaunchGoalieRevengeCombo(GoalieRevengeGK, GoalieRevengeTarget);
			}
		}
		if (ReplayPostGoalRec > 0.0)
		{
			ReplayPostGoalRec = FMax(0.0, ReplayPostGoalRec - dt);
			RecordReplaySample(dt);
		}
		for (i = 0; i < SoccerBotCount; i++)
			if (AllBots[i] != None)
				AllBots[i].ThinkSoccer(dt);
		PhaseTimer -= dt;
		if (PhaseTimer <= 0.0)
		{
			if (bEnableReplays && ReplayCount >= 20)
				StartGoalReplay();
			else
				StartKickoffPhase("KICK OFF", "", -1, 1.2);
		}
		return;
	}

	// Phase 4: Half-time break
	if (MatchPhase == 4)
	{
		PhaseTimer -= dt;
		if (PhaseTimer <= 0.0)
		{
			CurrentHalf = 2;
			HalfClock = 0.0;
			bSidesSwapped = true;
			bPlayed30SecWarn = false;
			LastCountdownSec = 99;
			KickoffTeam = 1 - KickoffTeam;
			StartKickoffPhase("SECOND HALF", "SIDES SWAPPED", -1, 2.0);
			PlayGlobalSound(SndPrepare);
		}
		return;
	}

	// Phase 5: Full time
	if (MatchPhase == 5)
		return;

	// Phase 6: Set-Piece setup
	if (MatchPhase == 6)
	{
		RecordReplaySample(dt);
		PhaseTimer -= dt;
		if (PhaseTimer <= 0.0)
		{
			if (SetPieceType == 5)
			{
				MatchPhase = 7;
				PenaltyFlightTimer = 1.65;
				PlayGlobalSound(SndWhistle);
				if (SetPieceTaker != None)
					SetPieceTaker.ExecuteSetPieceKick(5);
			}
			else
			{
				MatchPhase = 2;
				if (SetPieceTaker != None)
					SetPieceTaker.ExecuteSetPieceKick(SetPieceType);
				SetPieceType = 0;
			}
		}
		return;
	}

	// Phase 7: Penalty Kick ball in flight (GK actively reacts)
	if (MatchPhase == 7)
	{
		RecordReplaySample(dt);
		for (i = 0; i < SoccerBotCount; i++)
			if (AllBots[i] != None)
				AllBots[i].ThinkSoccer(dt);
		PenaltyFlightTimer -= dt;
		if (PenaltyFlightTimer <= 0.0)
		{
			MatchPhase = 2;
			SetPieceType = 0;
		}
		return;
	}

	// Phase 2: Live football match!
	if (MatchPhase == 2)
	{
		RecordReplaySample(dt);
		HalfClock += dt;

		// Match-length scaled respawn bay: eliminated players warp back onto the pitch after ~12.5' !
		for (i = 0; i < SoccerBotCount; i++)
		{
			if (AllBots[i] != None && AllBots[i].bEliminated && AllBots[i].RespawnTimer > 0.0)
			{
				AllBots[i].RespawnTimer -= dt;
				if (AllBots[i].RespawnTimer <= 0.0)
					AllBots[i].RespawnOnPitch();
			}
		}

		// Spawn UT99 pitch powerups every ~20-26 seconds!
		if (ActivePickup == None)
		{
			PickupSpawnTimer -= dt;
			if (PickupSpawnTimer <= 0.0)
			{
				SpawnPitchPickup();
				PickupSpawnTimer = 20.0 + FRand() * 8.0;
			}
		}

		if (Ball != None)
		{
			if (Ball.LastTouchTeam == 0)
				PossRedTime += dt;
			else if (Ball.LastTouchTeam == 1)
				PossBlueTime += dt;
		}

		if (CurrentHalf == 2)
		{
			RemSec = HalfDuration - HalfClock;
			if (bDrama && !bFinalMinutes && RemSec <= HalfDuration * 0.12 && Abs(ScoreRed - ScoreBlue) <= 1)
			{
				bFinalMinutes = true;
				if (ScoreRed == ScoreBlue)
					ShowBanner("FINAL MINUTES", "ALL SQUARE  -  NEXT GOAL WINS IT", -1, 2.6);
				else if (ScoreRed > ScoreBlue)
					ShowBanner("FINAL MINUTES", ClubFullName[0] $ " HANGING ON  -  " $ ScoreRed $ "-" $ ScoreBlue, 0, 2.6);
				else
					ShowBanner("FINAL MINUTES", ClubFullName[1] $ " HANGING ON  -  " $ ScoreRed $ "-" $ ScoreBlue, 1, 2.6);
				PlayGlobalSound(SndCrowdOoh);
				QueueVoice(VFinalMinutes, 0.4);
				LogEvent("FINAL_MINUTES|score=" $ ScoreRed $ "-" $ ScoreBlue);
			}
			if (!bPlayed30SecWarn && RemSec <= 30.0)
			{
				bPlayed30SecWarn = true;
				PlayGlobalSound(Snd30Sec);
			}
			SecInt = int(RemSec) + 1;
			if (RemSec > 0.0 && RemSec <= 3.1 && SecInt < LastCountdownSec)
			{
				LastCountdownSec = SecInt;
				if (SecInt == 3) PlayGlobalSound(SndCD3);
				else if (SecInt == 2) PlayGlobalSound(SndCD2);
				else if (SecInt == 1) PlayGlobalSound(SndCD1);
			}
		}

		if (HalfClock >= HalfDuration)
		{
			if (CurrentHalf == 1)
			{
				MatchPhase = 4;
				PhaseTimer = 3.8;
				PlayGlobalSound(SndWhistleFT);
				ShowBanner("HALF TIME", TeamNameRed $ " " $ ScoreRed $ " - " $ ScoreBlue $ " " $ TeamNameBlue, -1, 3.8);
				QueueVoice(VHalfTime, 0.9);
				LogEvent("HALFTIME|score=" $ ScoreRed $ "-" $ ScoreBlue $ "|shots=" $ ShotsRed $ "-" $ ShotsBlue $ "|saves=" $ SavesRed $ "-" $ SavesBlue);
				return;
			}
			else
			{
				if ((bPenaltyShootout && ScoreRed == ScoreBlue) || bForceShootout)
				{
					PlayGlobalSound(SndWhistleFT);
					StartPenaltyShootout();
					return;
				}
				FinishMatchFinal();
				return;
			}
		}

		AssignPressRanks();

		// Alternate team update order every single tick for exact 50/50 coin-flip symmetry!
		bFlipTickOrder = !bFlipTickOrder;
		HalfCount = SoccerBotCount / 2;
		for (i = 0; i < SoccerBotCount; i++)
		{
			if (bFlipTickOrder)
				idx = (i + HalfCount) % SoccerBotCount;
			else
				idx = i;
			if (AllBots[idx] != None)
				AllBots[idx].ThinkSoccer(dt);
		}
	}
}

defaultproperties
{
	HUDType=Class'UTSoccer.SoccerHUD'
	DefaultPlayerClass=Class'UTSoccer.SoccerSpectator'
	GameName="UTSoccer (Bot Football)"
	MapPrefix="SOC"
	BeaconName="SOC"
	bTeamGame=True
	bNoMonsters=True
	bStartMatch=True
	HalfDuration=120.0
	SimSpeed=1
	TeamNameRed="RED"
	TeamNameBlue="BLU"
}
