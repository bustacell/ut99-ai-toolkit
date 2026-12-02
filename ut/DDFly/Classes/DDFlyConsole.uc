//=============================================================================
// DDFlyConsole - in-game flythrough capture at the map's own speed (tools\mapgen\Render-Flythrough.ps1).
//
// Used only through its own ini (Console=DDFly.DDFlyConsole in DDFly.ini); the normal game and Demo Director are
// not touched. Reads the camera keys from DDFlyPath.ini (one key every KDT seconds: position, look-at point, field
// of view, roll) and saves one screenshot per output frame. Between two frames the game runs at its normal speed,
// so the sky, water, lava, flags and animated meshes move as in play; while a frame is drawn and saved the clock is
// held almost still. A screenshot can take hundreds of milliseconds: the clock is resumed only after that tick and
// then steered towards the frame's exact time in small ticks (none longer than 13 ms of game time).
// Doors are opened and frozen open before the flight (lifts keep running): a spectator opens no door, and the camera
// path is planned against the level geometry, in which movers are not.
// Log lines (DDFly.log): FLY|start|..., FLY|door|..., FLY|frame=i|time=..|target=.., FLY|done|frames=N.
//=============================================================================
class DDFlyConsole extends Console config(DDFlyPath);

var config string Map;
var config int N;
var config float KDT, FPS;
var config int FirstFrame, LastFrame;
var config vector P[2048];
var config vector A[2048];
var config float F[2048];
var config float R[2048];
// Realtime=True: no screenshots; the camera flies the path live at the game's own speed (like a spectator in ghost
// mode, everything animating as in play) for a screen recorder. Logs the frame rate: FLY|rt|... and FLY|done|...
// Before a live flight: PreviewSeconds showing the first view (the recorder checks its capture and starts), then
// BlackSeconds of black screen (bBlack, drawn by DDFlyHUD): the recording is cut at the first picture after it.
var config bool Realtime;
var config float PreviewSeconds, BlackSeconds;
var bool bBlack;
var float RTStart, RTLast, RTSum, RTMax, RTWait;
var int RTTicks, RTSlow, RTBad, RTStage;

var int Frame, Warmup, EndTicks, FlushTicks, ClockStage, Shots;
var float NativeSpeed, FlightStart, LastTickTime, LastDilation, TickCost, PeakCost, EndClock;
var DDFlyEye Eye;
var bool bSetUp, bDone;

event PostRender(canvas Canvas) {}
event Message(PlayerReplicationInfo PRI, coerce string Msg, name N) {}

function Log2(string S) { Log("FLY|" $ S); }

// Catmull-Rom point between B and C (A, D neighbours), U in 0..1 (as DDCam's path mode)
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

// camera at flight time T (seconds from the first key)
function Sample(float T, out vector Loc, out vector Look, out float Fov, out float Roll)
{
	local int K, K0, K2, K3;
	local float U;
	U = T / KDT;
	K = Clamp(int(U), 0, N - 2);
	U = FClamp(U - K, 0, 1);
	K0 = Max(K - 1, 0); K2 = Min(K + 1, N - 1); K3 = Min(K + 2, N - 1);
	Loc = CR(P[K0], P[K], P[K2], P[K3], U);
	Look = CR(A[K0], A[K], A[K2], A[K3], U);
	Fov = CRF(F[K0], F[K], F[K2], F[K3], U);
	Roll = R[K] + (R[K2] - R[K]) * U;
}

function bool IsLift(PlayerPawn PP, Mover M)
{
	local LiftCenter L;
	if (M.Tag == '' || M.Tag == 'None')
		return false;
	foreach PP.AllActors(class'LiftCenter', L)
		if (L.LiftTag == M.Tag)
			return true;
	return false;
}

function OpenDoors(PlayerPawn PP)
{
	local Mover M;
	local int K;
	foreach PP.AllActors(class'Mover', M)
	{
		if (IsLift(PP, M) || M.NumKeys < 2)
			continue;
		if (M.InitialState != 'BumpOpenTimed' && M.InitialState != 'StandOpenTimed' && M.InitialState != 'TriggerOpenTimed'
			&& M.InitialState != 'TriggerToggle' && M.InitialState != 'TriggerControl' && M.InitialState != 'BumpButton')
			continue;
		K = M.NumKeys - 1;
		M.GotoState('');
		M.SetLocation(M.BasePos + M.KeyPos[K]);
		M.SetRotation(M.BaseRot + M.KeyRot[K]);
		M.KeyNum = K;
		M.PrevKeyNum = K;
		Log2("door|" $ M.Name $ "|" $ M.InitialState $ "|key=" $ K);
	}
}

function SetUp(PlayerPawn PP)
{
	local Pawn O;
	local HUD H;
	Eye = PP.Spawn(class'DDFlyEye',,, P[0]);
	if (Eye == None)
		return;
	PP.SetCollision(false, false, false);
	PP.bCollideWorld = false;
	PP.bHidden = true;
	PP.bBehindView = false;
	PP.bShowScores = false;
	if (PP.myHUD != None)
		PP.myHUD.Destroy();
	H = PP.Spawn(class'DDFlyHUD', PP);
	PP.myHUD = H;
	foreach PP.AllActors(class'Pawn', O)
		if (O != PP)
			O.bHidden = true;
	OpenDoors(PP);
	NativeSpeed = PP.Level.TimeDilation;
	TickCost = 0.045;
	PeakCost = 0.065;
	Frame = FirstFrame;
	bSetUp = true;
	Log2("start|map=" $ Map $ "|keys=" $ N $ "|kdt=" $ KDT $ "|fps=" $ FPS $ "|frames=" $ FirstFrame $ ".." $ LastFrame
		$ "|normal=" $ NativeSpeed);
}

event Tick(float Delta)
{
	local PlayerPawn PP;
	local vector Loc, Look;
	local float Fov, Roll, Now, Target, Step, Remaining;
	local rotator Rot;
	if (Viewport == None || Viewport.Actor == None || N < 2 || FPS <= 0 || KDT <= 0)
		return;
	PP = Viewport.Actor;
	if (Caps(PP.Level.GetURLMap()) != Caps(Map) && Caps(PP.Level.GetURLMap()) != Caps(Map $ ".unr"))
		return;
	if (!bSetUp)
	{
		SetUp(PP);
		return;
	}
	if (bDone)
	{
		PP.Level.TimeDilation = NativeSpeed;
		return;
	}
	if (Frame > LastFrame)
	{
		bDone = true;
		PP.Level.TimeDilation = NativeSpeed;
		Log2("done|frames=" $ Shots);
		return;
	}
	// the view of this frame (set every tick: the spectator must not drift)
	if (Realtime && RTStart > 0)
	{
		Now = (PP.Level.TimeSeconds - RTStart) / NativeSpeed + FirstFrame / FPS;
		if (Now > LastFrame / FPS)
		{
			bDone = true;
			Log2("done|frames=" $ RTTicks $ "|seconds=" $ (Now - FirstFrame / FPS) $ "|avg_ms=" $ (1000 * RTSum / Max(RTTicks, 1))
				$ "|max_ms=" $ (1000 * RTMax) $ "|over_17ms=" $ RTSlow $ "|over_34ms=" $ RTBad);
			return;
		}
		Sample(Now, Loc, Look, Fov, Roll);
	}
	else
		Sample(Frame / FPS, Loc, Look, Fov, Roll);
	Rot = rotator(Look - Loc);
	Rot.Roll = Roll * 65536.0 / 360.0;
	PP.bBehindView = false;
	PP.bShowScores = false;
	PP.ViewTarget = Eye;
	PP.DesiredFOV = Fov;
	PP.FOVAngle = Fov;
	PP.SetLocation(Loc);
	PP.ViewRotation = Rot;
	Eye.SetLocation(Loc);
	Eye.SetRotation(Rot);
	if (Warmup < 45)          // textures, lighting and the view settle before the first frame
	{
		Warmup++;
		return;
	}
	if (Realtime)
	{
		PP.Level.TimeDilation = NativeSpeed;
		if (RTStage == 0)                          // the first view, for the recorder's capture check
		{
			RTWait = PP.Level.TimeSeconds;
			RTStage = 1;
			Log2("rt|preview|seconds=" $ PreviewSeconds);
			return;
		}
		if (RTStage == 1)
		{
			if (PP.Level.TimeSeconds - RTWait < PreviewSeconds * NativeSpeed)
				return;
			RTWait = PP.Level.TimeSeconds;
			RTStage = 2;
			bBlack = true;
			Log2("rt|black|seconds=" $ BlackSeconds);
			return;
		}
		if (RTStage == 2)
		{
			if (PP.Level.TimeSeconds - RTWait < BlackSeconds * NativeSpeed)
				return;
			RTStage = 3;
			bBlack = false;
			RTStart = PP.Level.TimeSeconds;
			Log2("rt|start");
			return;
		}
		Step = Delta / NativeSpeed;                // the real time of this frame
		RTTicks++;
		RTSum += Step;
		RTMax = FMax(RTMax, Step);
		if (Step > 0.0172) RTSlow++;
		if (Step > 0.0345) RTBad++;
		if (PP.Level.TimeSeconds - RTLast > NativeSpeed)
		{
			RTLast = PP.Level.TimeSeconds;
			Log2("rt|t=" $ ((PP.Level.TimeSeconds - RTStart) / NativeSpeed) $ "|ticks=" $ RTTicks $ "|max_ms=" $ (1000 * RTMax));
		}
		return;
	}
	if (FlushTicks > 0)       // a screenshot was requested: hold the clock until it has been taken
	{
		FlushTicks--;
		PP.Level.TimeDilation = 0.00001;
		return;
	}
	Now = PP.Level.TimeSeconds;
	if (Shots == 0 && ClockStage == 0)
		FlightStart = Now - NativeSpeed * FirstFrame / FPS;
	Target = FlightStart + NativeSpeed * Frame / FPS;
	Remaining = Target - Now;
	if (Remaining > 0.0025)
	{
		if (ClockStage > 0)
		{
			Step = FClamp((Now - LastTickTime) / LastDilation, 0.005, 0.22);
			TickCost = 0.68 * TickCost + 0.32 * Step;
			PeakCost = FMax(0.94 * PeakCost, Step);
		}
		Step = FMax(TickCost * 1.3, PeakCost);
		LastDilation = FClamp(Remaining / Step, 0.006, FMin(NativeSpeed, 0.013 / Step));
		PP.Level.TimeDilation = LastDilation;
		LastTickTime = Now;
		ClockStage = 1;
		return;
	}
	PP.Level.TimeDilation = 0.00001;
	ClockStage = 0;
	FlushTicks = 2;
	Log2("frame=" $ Frame $ "|time=" $ (Now - FlightStart) $ "|target=" $ (Target - FlightStart));
	PP.ConsoleCommand("shot");
	Shots++;
	Frame++;
}

defaultproperties
{
	KDT=0.1
	FPS=60
	LastFrame=-1
	PreviewSeconds=6
	BlackSeconds=5
}
