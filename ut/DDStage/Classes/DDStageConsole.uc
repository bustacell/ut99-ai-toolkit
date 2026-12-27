// DDStageConsole - plays one staged scene in the real game: a planned camera with cuts, placed figures that turn and
// change their pose, triggered map events, and a sky that can be stopped. Written by tools\mapgen\stage.py into
// System\DDStagePath.ini, recorded by Film-Map.ps1 -Stage. Only used through the film's own ini, never by the normal game.
class DDStageConsole extends Console config(DDStagePath);

var config string Map;
var config int N, NS;                   // camera keys, shots
var config float KDT, Total;            // seconds between keys, length of the scene
var config float SettleSeconds, BlackSeconds;
var config bool bHidePawns, bHideItems;
var config vector P[2048];              // camera position, the point it looks at, field of view, roll (degrees)
var config vector A[2048];
var config float F[2048];
var config float R[2048];
var config int ShotK[64], ShotE[64];    // first and last key of a shot
var config float ShotT[64];             // when it starts
var config float EvT[32];
var config name EvTag[32];

struct Figure
{
	var string Body, Skin, Face, Gun;   // Botpack.TMale1, CommandoSkins.cmdo, CommandoSkins.Blake, Botpack.SniperRifle
	var float X, Y, Z;                  // stands on the floor below this point
	var int Yaw, Team;
	var name Anim;
	var float Rate;
	var float TurnT, TurnD, BackT, BackD;   // turn to YawTo and Anim2 at TurnT, back again at BackT (0 = never)
	var int YawTo;
	var name Anim2;
	var float Rate2, ShowT, HideT;
};
var config Figure G[16];

// the sky: brakes from SkyT1 over SkyD seconds, rests, turns again from SkyT2 (0 = never)
var config bool bSky, bSkyRot;
var config float SkyT1, SkyD, SkyT2;
var config rotator SkyRot;              // where it rests (bSkyRot), else wherever it comes to a stop

var DDStageFigure Guy[16];
var int GuyPhase[16];
var float GuyTween[16];
var SkyZoneInfo Sky[8];
var rotator SkyRest[8];
var int NumSky;
var bool bRocks, bBlack, bSetUp, bDone, bQuit;
var int EvDone[32];
var int Cur, Stage, Warmup;
var float T0, TW, LastFov;
var DDStageEye Eye;

event PostRender(canvas Canvas) {}
event Message(PlayerReplicationInfo PRI, coerce string Msg, name N) {}
event bool KeyEvent(EInputKey Key, EInputAction Action, FLOAT Delta)
{
	if (Action == IST_Press && Key == IK_Escape) bQuit = true;
	return true;
}

function Say(string S) { Log("ForgeStage " $ S); }

// Catmull-Rom between B and C (A0, D neighbours), U in 0..1
function vector CR(vector A0, vector B, vector C, vector D, float U)
{
	local float U2, U3;
	U2 = U * U; U3 = U2 * U;
	return 0.5 * ((2 * B) + (C - A0) * U + (2 * A0 - 5 * B + 4 * C - D) * U2 + (3 * B - A0 - 3 * C + D) * U3);
}

function float CRF(float A0, float B, float C, float D, float U)
{
	local float U2, U3;
	U2 = U * U; U3 = U2 * U;
	return 0.5 * ((2 * B) + (C - A0) * U + (2 * A0 - 5 * B + 4 * C - D) * U2 + (3 * B - A0 - 3 * C + D) * U3);
}

// the camera T seconds into the current shot
function Sample(float T, out vector Loc, out vector Look, out float Fov, out float Roll)
{
	local int K, K0, K2, K3;
	local float U;

	U = FMax(T, 0) / KDT;
	K = Clamp(ShotK[Cur] + int(U), ShotK[Cur], ShotE[Cur] - 1);
	U = FClamp(U - (K - ShotK[Cur]), 0, 1);
	K0 = Max(K - 1, ShotK[Cur]); K2 = Min(K + 1, ShotE[Cur]); K3 = Min(K + 2, ShotE[Cur]);
	Loc = CR(P[K0], P[K], P[K2], P[K3], U);
	Look = CR(A[K0], A[K], A[K2], A[K3], U);
	Fov = CRF(F[K0], F[K], F[K2], F[K3], U);
	Roll = R[K] + (R[K2] - R[K]) * U;
}

// how far the sky is from its resting place, in seconds of its own turning speed
function float SkyTime(float Now)
{
	local float U, T;

	if (Now < SkyT1) return SkyD * -0.5 - (SkyT1 - Now);
	U = FMin(Now - SkyT1, SkyD);
	T = SkyD * -0.5 + U - U * U / (2 * SkyD);
	if (SkyT2 > 0 && Now > SkyT2) { U = Now - SkyT2; if (U < 1) T += U * U * 0.5; else T += U - 0.5; }
	return T;
}

function rotator Turned(rotator From, rotator Rate, float T)
{
	From.Pitch = (From.Pitch + int(Rate.Pitch * T)) & 65535;
	From.Yaw = (From.Yaw + int(Rate.Yaw * T)) & 65535;
	From.Roll = (From.Roll + int(Rate.Roll * T)) & 65535;
	return From;
}

function FindSky(PlayerPawn PP)
{
	local SkyZoneInfo Z;

	foreach PP.AllActors(class'SkyZoneInfo', Z)
		if (NumSky < 8)
		{
			if (bSkyRot) SkyRest[NumSky] = SkyRot;
			else SkyRest[NumSky] = Turned(Z.Rotation, Z.RotationRate, -SkyTime(0));
			Say("sky " $ Z.Name $ " rate " $ Z.RotationRate $ " rest " $ SkyRest[NumSky]);
			Sky[NumSky++] = Z;
		}
}

function DriveSky(PlayerPawn PP, float Now)
{
	local int i;
	local Actor X;
	local bool bHold;

	for (i = 0; i < NumSky; i++)
	{
		Sky[i].SetPhysics(PHYS_None);
		Sky[i].SetRotation(Turned(SkyRest[i], Sky[i].RotationRate, SkyTime(Now)));
	}
	// things in the sky box that turn by themselves (asteroids) rest with it
	bHold = Now > SkyT1 + SkyD * 0.6 && (SkyT2 <= 0 || Now < SkyT2);
	if (bHold == bRocks) return;
	bRocks = bHold;
	foreach PP.AllActors(class'Actor', X)
		if (SkyZoneInfo(X.Region.Zone) != None && SkyZoneInfo(X) == None && X.DrawType == DT_Mesh)
		{
			if (bHold && X.Physics == PHYS_Rotating) { X.SetPhysics(PHYS_None); X.Tag = 'DDStageRock'; }
			else if (!bHold && X.Tag == 'DDStageRock') X.SetPhysics(PHYS_Rotating);
		}
}

function float Ease(float U) { U = FClamp(U, 0, 1); return U * U * U * (U * (U * 6 - 15) + 10); }

// One eased move: the body turns while the pose blends into the next. The engine's own blend is linear and starts and
// stops with a jolt, so its position (AnimFrame runs from -1/frames up to 0) is set here.
function Move(int I, int Phase, float T, float D, name Seq, float SeqRate, int From, int To)
{
	local float E;
	local int Way;
	local rotator Ro;

	if (GuyPhase[I] != Phase) { GuyPhase[I] = Phase; Guy[I].LoopAnim(Seq, SeqRate, D); GuyTween[I] = Guy[I].AnimFrame; }
	if (T > D && GuyTween[I] == 0) return;
	E = Ease(T / D);
	if (GuyTween[I] < 0)
	{
		Guy[I].TweenRate = 0.0001;
		Guy[I].AnimFrame = GuyTween[I] * (1 - E);
		if (T >= D) { Guy[I].AnimFrame = 0; GuyTween[I] = 0; }
	}
	Way = (To - From) & 65535; if (Way > 32767) Way -= 65536;   // the short way round
	Ro.Yaw = From + int(Way * E);
	Guy[I].SetRotation(Ro);
}

function Figures(float Now)
{
	local int i;

	for (i = 0; i < 16; i++)
		if (Guy[i] != None)
		{
			Guy[i].bHidden = Now < G[i].ShowT || (G[i].HideT > 0 && Now > G[i].HideT);
			if (G[i].BackT > 0 && Now >= G[i].BackT) Move(i, 2, Now - G[i].BackT, G[i].BackD, G[i].Anim, G[i].Rate, G[i].YawTo, G[i].Yaw);
			else if (G[i].TurnT > 0 && Now >= G[i].TurnT) Move(i, 1, Now - G[i].TurnT, G[i].TurnD, G[i].Anim2, G[i].Rate2, G[i].Yaw, G[i].YawTo);
		}
}

function PlaceFigure(PlayerPawn PP, int I)
{
	local DDStageFigure S;
	local class<Pawn> BC;
	local class<Weapon> WC;
	local Weapon W;
	local vector L, HL, HN;
	local rotator Ro;

	L.X = G[I].X; L.Y = G[I].Y; L.Z = G[I].Z; Ro.Yaw = G[I].Yaw;
	BC = class<Pawn>(DynamicLoadObject(G[I].Body, class'Class'));
	if (BC == None) { Say("figure " $ I $ " failed: no class " $ G[I].Body); return; }
	if (PP.Trace(HL, HN, L - vect(0, 0, 600), L, false) != None) L = HL + vect(0, 0, 39);
	else Say("figure " $ I $ " stands on nothing: no floor within 600 units");
	S = PP.Spawn(class'DDStageFigure',,, L, Ro);
	if (S == None) { Say("figure " $ I $ " failed: no room at " $ L); return; }
	S.Mesh = BC.default.Mesh;
	BC.static.SetMultiSkin(S, G[I].Skin, G[I].Face, G[I].Team);
	if (!S.HasAnim(G[I].Anim) || (G[I].TurnT > 0 && !S.HasAnim(G[I].Anim2))) Say("figure " $ I $ " failed: pose unknown to this body");
	S.AmbientGlow = 48;
	S.LoopAnim(G[I].Anim, G[I].Rate);
	S.AnimFrame = 0.07 * I;             // a group must not breathe in step
	if (G[I].Gun != "")
	{
		WC = class<Weapon>(DynamicLoadObject(G[I].Gun, class'Class'));
		if (WC != None) W = PP.Spawn(WC, S,, L);
		if (W == None) Say("figure " $ I $ " failed: no weapon " $ G[I].Gun);
		else { W.RespawnTime = 0; W.BecomeItem(); W.SetOwner(S); W.Instigator = S; W.GotoState(''); S.Weapon = W; }
	}
	Guy[I] = S;
	Say("figure " $ I $ " at " $ S.Location);
}

function SetUp(PlayerPawn PP)
{
	local Pawn O;
	local Inventory IV;
	local DeathMatchPlus DM;
	local vector Start;
	local int i;

	Start = PP.Location;
	Eye = PP.Spawn(class'DDStageEye',,, P[0]);
	if (Eye == None) return;
	PP.SetCollision(false, false, false); PP.bCollideWorld = false; PP.bHidden = true;
	if (bHidePawns) foreach PP.AllActors(class'Pawn', O) if (O != PP && !O.IsA('StationaryPawn')) O.bHidden = true;
	DM = DeathMatchPlus(PP.Level.Game);
	if (DM != None) { DM.bRequireReady = false; DM.CountDown = 0; DM.StartMatch(); }
	// the starting weapon that drops at the player's place, and with bHideItems everything that lies in the map
	foreach PP.AllActors(class'Inventory', IV)
		if (IV.Owner == PP || (IV.Owner == None && (bHideItems || VSize(IV.Location - Start) < 100))) { IV.bHidden = true; IV.LifeSpan = 0.05; }
	for (i = 0; i < 16; i++) if (G[i].Body != "") PlaceFigure(PP, i);
	LastFov = F[0];
	bSetUp = true;
	Say("ready map " $ Map $ " keys " $ N $ " shots " $ NS $ " seconds " $ Total);
}

// hide the player for good: no body, no weapon, no HUD of the game
function HidePlayer(PlayerPawn PP)
{
	local Inventory IV;
	local int i;

	PP.bBehindView = false; PP.bShowScores = false; PP.Weapon = None; PP.PendingWeapon = None; PP.DrawType = DT_None; PP.Mesh = None;
	while (PP.Inventory != None && i++ < 60) { IV = PP.Inventory; IV.Destroy(); if (PP.Inventory == IV) PP.Inventory = IV.Inventory; }
	if (DDStageHUD(PP.myHUD) == None) { if (PP.myHUD != None) PP.myHUD.Destroy(); PP.myHUD = PP.Spawn(class'DDStageHUD', PP); }
}

event Tick(float Delta)
{
	local PlayerPawn PP;
	local vector Loc, Look;
	local float Fov, Roll, Now;
	local rotator Rot;
	local int i;
	local Actor X;

	if (Viewport == None || Viewport.Actor == None || N < 2) return;
	PP = Viewport.Actor;
	if (Caps(PP.Level.GetURLMap()) != Caps(Map) && Caps(PP.Level.GetURLMap()) != Caps(Map $ ".unr")) return;
	if (!bSetUp) { SetUp(PP); return; }
	if (bQuit) { bQuit = false; PP.ConsoleCommand("exit"); return; }

	// TimeSeconds runs at the game's speed (1.1 in UT's own hardcore mode): Now is real time
	if (Stage == 3) Now = (PP.Level.TimeSeconds - T0) / PP.Level.TimeDilation;
	while (Cur < NS - 1 && Now >= ShotT[Cur + 1]) { Cur++; Say("shot " $ Cur $ " at " $ Now); }
	Sample(Now - ShotT[Cur], Loc, Look, Fov, Roll);
	Rot = rotator(Look - Loc); Rot.Roll = Roll * 65536.0 / 360.0;
	HidePlayer(PP);
	PP.ViewTarget = Eye; PP.DesiredFOV = LastFov; PP.FOVAngle = LastFov; LastFov = Fov;
	PP.SetLocation(Loc); PP.ViewRotation = Rot; Eye.SetLocation(Loc); Eye.SetRotation(Rot);
	if (bSky) { if (Stage < 3 && NumSky == 0) FindSky(PP); DriveSky(PP, Now); }
	Figures(Now);

	if (Warmup < 45) { Warmup++; TW = PP.Level.TimeSeconds; return; }
	if (Stage == 0) { if (PP.Level.TimeSeconds - TW >= SettleSeconds) { Stage = 1; TW = PP.Level.TimeSeconds; bBlack = true; } return; }
	if (Stage == 1) { if (PP.Level.TimeSeconds - TW >= BlackSeconds) { Stage = 3; bBlack = false; T0 = PP.Level.TimeSeconds; Say("start"); } return; }
	for (i = 0; i < 32; i++)
		if (EvDone[i] == 0 && EvTag[i] != '' && EvTag[i] != 'None' && Now >= EvT[i])
		{
			EvDone[i] = 1;
			Say("event " $ EvTag[i] $ " at " $ Now);
			foreach PP.AllActors(class'Actor', X, EvTag[i]) X.Trigger(PP, PP);
		}
	if (Now > Total && !bDone) { bDone = true; bBlack = true; Say("done " $ Now); }
	if (Now > Total + BlackSeconds) PP.ConsoleCommand("exit");
}

defaultproperties
{
	KDT=0.1
	SettleSeconds=3
	BlackSeconds=2
}
