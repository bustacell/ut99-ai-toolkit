//=============================================================================
// SoccerBall - Custom 3D sphere football with smooth dribbling, passing,
// shooting, aerial curl/Magnus bend, power-shot sparks, ground shadow,
// post/crossbar clangs, goal detection, and real out-of-bounds triggers.
//=============================================================================
class SoccerBall extends Actor;

#exec MESH IMPORT MESH=SoccerBallM ANIVFILE=MODELS\soccerball_a.3d DATAFILE=MODELS\soccerball_d.3d X=0 Y=0 Z=0
#exec MESH ORIGIN MESH=SoccerBallM X=0 Y=0 Z=0
#exec MESH SEQUENCE MESH=SoccerBallM SEQ=All STARTFRAME=0 NUMFRAMES=1
#exec TEXTURE IMPORT NAME=SoccerBallTex FILE=TEXTURES\soccerball.bmp GROUP=Skins
#exec MESHMAP NEW MESHMAP=SoccerBallM MESH=SoccerBallM
#exec MESHMAP SCALE MESHMAP=SoccerBallM X=0.0225 Y=0.0225 Z=0.045
#exec MESHMAP SETTEXTURE MESHMAP=SoccerBallM NUM=1 TEXTURE=SoccerBallTex

var SoccerGame SGame;
var SoccerBallShadow Shadow;
var SoccerBot Holder;
var SoccerBot LastToucher;
var SoccerBot AssistToucher;
var SoccerBot LastKicker;
var int LastTouchTeam;
var int LastShotSpeedKmh;

var vector BallVel;
var float BallRadius;
var float KickCooldown;
var float TackleCooldown;
var float HoldTime;
var float StuckTimer;
var vector StuckRefPos;
var bool bInGoalNet;
var int GoalScoredSide;   // -1 = West goal, +1 = East goal, 0 = none
var bool bIsShot;         // True when struck hard toward a goal
var bool bIsCross;        // True on lofted corners/crosses (encourages headers!)
var vector LastKickPos;      // where the last kick was struck (replay angle for long shots)
var bool bWasHeaderShot;  // True when struck by a jumping header!
var float CurveSpin;      // Lateral Magnus bend rate (positive bends left, negative bends right)
var float TrailTimer;

// Pitch geometry constants (shared with SOC-PitchArena)
var float PitchHalfX;
var float PitchHalfY;
var float GoalHalfY;
var float GoalHeight;
var float GoalDepth;

var Sound KickSound;
var Sound PostSound;
var Sound TackleSound;
var class<Actor> SparkClass;

function PostBeginPlay()
{
	Super.PostBeginPlay();
	LastTouchTeam = -1;
	StuckRefPos = Location;
	Shadow = Spawn(class'UTSoccer.SoccerBallShadow', Self, , vect(0, 0, 2), rot(0, 0, 0));
	KickSound = Sound'UTSoccer.BallKick';
	PostSound = Sound'UTSoccer.PostClang';
	TackleSound = Sound(DynamicLoadObject("UnrealShare.Footstep1", class'Sound'));
	SparkClass = class<Actor>(DynamicLoadObject("Botpack.UT_Sparks", class'Class'));
}

function PlaceAt(vector Pos)
{
	Holder = None;
	LastKicker = None;
	AssistToucher = None;
	LastShotSpeedKmh = 0;
	BallVel = vect(0, 0, 0);
	KickCooldown = 0.0;
	TackleCooldown = 0.0;
	HoldTime = 0.0;
	StuckTimer = 0.0;
	bInGoalNet = false;
	GoalScoredSide = 0;
	bIsShot = false;
	bIsCross = false;
	bWasHeaderShot = false;
	CurveSpin = 0.0;
	Pos.Z = FMax(Pos.Z, BallRadius);
	SetLocation(Pos);
	StuckRefPos = Pos;
	if (Shadow != None)
		Shadow.UpdateFromBall(Pos);
}

function ResetToCenter()
{
	PlaceAt(vect(0, 0, 22));
	SetRotation(rot(0, 0, 0));
}

function ClaimBall(SoccerBot NewHolder, optional bool bFromTackle)
{
	if (NewHolder == None)
		return;

	// Check offside before handing possession!
	if (SGame != None && SGame.CheckOffsideOnReceive(NewHolder))
		return;

	// Track assist chain when a teammate receives a pass!
	if (LastToucher != None && LastToucher != NewHolder)
	{
		if (LastToucher.TeamNum == NewHolder.TeamNum)
			AssistToucher = LastToucher;
		else
			AssistToucher = None;
	}
	Holder = NewHolder;
	LastToucher = NewHolder;
	LastTouchTeam = NewHolder.TeamNum;
	HoldTime = 0.0;
	bIsShot = false;
	bIsCross = false;
	bWasHeaderShot = false;
	CurveSpin = 0.0;
	BallVel = NewHolder.Velocity;
	if (bFromTackle)
	{
		AssistToucher = None;
		NewHolder.MatchRating = FMin(9.9, NewHolder.MatchRating + 0.16);
		TackleCooldown = 0.58;
		if (TackleSound != None)
			PlaySound(TackleSound, SLOT_Misc, 1.3, false, 1600);
	}
	else
	{
		TackleCooldown = 0.25;
	}
}

function KickBall(SoccerBot Kicker, vector Dir, float Speed, float Loft, optional bool bShot, optional bool bCross, optional float InCurve)
{
	local vector Horiz;

	if (Kicker != None && LastToucher != None && LastToucher != Kicker)
	{
		if (LastToucher.TeamNum == Kicker.TeamNum)
			AssistToucher = LastToucher;
		else
			AssistToucher = None;
	}
	Holder = None;
	LastToucher = Kicker;
	LastKicker = Kicker;
	if (Kicker != None)
		LastTouchTeam = Kicker.TeamNum;
	HoldTime = 0.0;
	KickCooldown = 0.20;
	TackleCooldown = 0.24;
	bIsShot = bShot;
	bIsCross = bCross;
	LastKickPos = Location;
	if (bShot && SGame != None)
		SGame.OnShotStruck(Kicker, Dir);
	bWasHeaderShot = false;
	CurveSpin = InCurve;
	if (bShot)
		LastShotSpeedKmh = Clamp(int(Speed * 0.082), 62, 134);

	// Snapshot offside line whenever an outfield pass/cross is played in open play
	if (SGame != None && Kicker != None && !bShot)
		SGame.SnapshotOffside(Kicker);
	else if (SGame != None)
		SGame.ClearOffside();

	Horiz = Dir;
	Horiz.Z = 0.0;
	if (VSize(Horiz) > 0.001)
		Horiz = Normal(Horiz);
	else
		Horiz = vect(1, 0, 0);

	BallVel = Horiz * Speed;
	BallVel.Z = Loft;

	if (Location.Z < BallRadius + 2.0)
		SetLocation(Location + vect(0, 0, 4));

	if (KickSound != None)
	{
		if (bShot)
			PlaySound(KickSound, SLOT_Misc, 2.2, false, 3200, 1.12);
		else if (bCross)
			PlaySound(KickSound, SLOT_Misc, 1.6, false, 2600, 1.25);
		else
			PlaySound(KickSound, SLOT_Misc, 1.25, false, 2400, 1.38);
	}
}

function ApplySpin(vector MoveVel, float dt)
{
	local rotator R;
	local float Spd;

	Spd = VSize(MoveVel);
	if (Spd < 12.0)
		return;

	R = Rotation;
	R.Pitch = (R.Pitch - int(MoveVel.X * dt * 115.0)) & 65535;
	R.Roll  = (R.Roll  + int(MoveVel.Y * dt * 115.0)) & 65535;
	R.Yaw   = (R.Yaw   + int((MoveVel.X * 0.25 - MoveVel.Y * 0.25 + CurveSpin * 0.4) * dt * 35.0)) & 65535;
	SetRotation(R);
}

function StepPhysics(float dt)
{
	local vector Pos, NextPos, Fwd, Lat;
	local float Spd, Drag, PostDistL, PostDistR, BarDist;
	local int Side;

	if (KickCooldown > 0.0)
		KickCooldown = FMax(0.0, KickCooldown - dt);
	if (TackleCooldown > 0.0)
		TackleCooldown = FMax(0.0, TackleCooldown - dt);

	// 1. Controlled dribble by a bot
	if (Holder != None && !bInGoalNet)
	{
		HoldTime += dt;
		Fwd = vector(Holder.Rotation);
		Fwd.Z = 0.0;
		if (VSize(Fwd) > 0.01)
			Fwd = Normal(Fwd);
		else
			Fwd = vect(1, 0, 0);

		NextPos = Holder.Location + Fwd * 38.0;
		NextPos.Z = BallRadius + Abs(Sin(HoldTime * 12.0)) * 3.5;
		NextPos.X = FClamp(NextPos.X, -PitchHalfX + 18.0, PitchHalfX - 18.0);
		NextPos.Y = FClamp(NextPos.Y, -PitchHalfY + 18.0, PitchHalfY - 18.0);

		BallVel = Holder.Velocity;
		SetLocation(NextPos);
		ApplySpin(BallVel, dt);
		if (Shadow != None)
			Shadow.UpdateFromBall(NextPos);
		StuckTimer = 0.0;
		StuckRefPos = NextPos;
		return;
	}

	// 2. Free flight & rolling simulation
	Pos = Location;

	// Gravity & aerodynamic curve (Magnus bend on curled free kicks / crosses / screamers!)
	if (Pos.Z > BallRadius + 0.5 || BallVel.Z > 0.0)
	{
		BallVel.Z -= 950.0 * dt;
		if (Abs(CurveSpin) > 1.0 && VSize(BallVel * vect(1, 1, 0)) > 250.0)
		{
			Fwd = Normal(BallVel * vect(1, 1, 0));
			Lat.X = -Fwd.Y;
			Lat.Y = Fwd.X;
			Lat.Z = 0.0;
			BallVel += Lat * CurveSpin * dt;
			CurveSpin *= FMax(0.0, 1.0 - 0.55 * dt);
		}
		Drag = FMax(0.0, 1.0 - 0.14 * dt);
		BallVel.X *= Drag;
		BallVel.Y *= Drag;
	}
	else
	{
		// Grass rolling friction
		BallVel.Z = 0.0;
		Pos.Z = BallRadius;
		CurveSpin *= FMax(0.0, 1.0 - 2.5 * dt);
		Drag = FMax(0.0, 1.0 - 1.35 * dt);
		BallVel.X *= Drag;
		BallVel.Y *= Drag;
		if (VSize(BallVel) < 14.0)
		{
			BallVel = vect(0, 0, 0);
			bIsShot = false;
			bIsCross = false;
		}
	}

	// UT99 crossover flair: subtle speed sparks trailing rocket shots!
	if (bIsShot && VSize(BallVel) > 1220.0 && SparkClass != None)
	{
		TrailTimer -= dt;
		if (TrailTimer <= 0.0)
		{
			TrailTimer = 0.045;
			Spawn(SparkClass, Self, , Pos, rotator(-BallVel));
		}
	}

	NextPos = Pos + BallVel * dt;

	// Ground bounce
	if (NextPos.Z < BallRadius)
	{
		NextPos.Z = BallRadius;
		if (BallVel.Z < -120.0)
		{
			BallVel.Z = -BallVel.Z * 0.58;
			BallVel.X *= 0.90;
			BallVel.Y *= 0.90;
		}
		else
		{
			BallVel.Z = 0.0;
		}
	}

	// Goal-net containment once inside the goal
	if (bInGoalNet)
	{
		if (GoalScoredSide < 0)
		{
			if (NextPos.X < -(PitchHalfX + GoalDepth - 22.0))
			{
				NextPos.X = -(PitchHalfX + GoalDepth - 22.0);
				BallVel.X = Abs(BallVel.X) * 0.22;
				BallVel.Y *= 0.45;
			}
			if (NextPos.X > -PitchHalfX - 10.0)
			{
				NextPos.X = -PitchHalfX - 10.0;
				BallVel.X = -Abs(BallVel.X) * 0.2;
			}
		}
		else
		{
			if (NextPos.X > (PitchHalfX + GoalDepth - 22.0))
			{
				NextPos.X = (PitchHalfX + GoalDepth - 22.0);
				BallVel.X = -Abs(BallVel.X) * 0.22;
				BallVel.Y *= 0.45;
			}
			if (NextPos.X < PitchHalfX + 10.0)
			{
				NextPos.X = PitchHalfX + 10.0;
				BallVel.X = Abs(BallVel.X) * 0.2;
			}
		}
		if (Abs(NextPos.Y) > GoalHalfY - 16.0)
		{
			NextPos.Y = FClamp(NextPos.Y, -(GoalHalfY - 16.0), GoalHalfY - 16.0);
			BallVel.Y = -BallVel.Y * 0.3;
		}
		if (NextPos.Z > GoalHeight - 16.0)
		{
			NextPos.Z = GoalHeight - 16.0;
			BallVel.Z = -Abs(BallVel.Z) * 0.3;
		}
		SetLocation(NextPos);
		ApplySpin(BallVel, dt);
		if (Shadow != None)
			Shadow.UpdateFromBall(NextPos);
		return;
	}

	// Check Goal Lines (X = +-1800) & Goalposts/Crossbar FIRST (so goal/corner takes priority)
	if (Abs(NextPos.X) > PitchHalfX - BallRadius)
	{
		if (NextPos.X < 0)
			Side = -1;
		else
			Side = 1;

		PostDistL = Abs(NextPos.Y - (-GoalHalfY));
		PostDistR = Abs(NextPos.Y - (GoalHalfY));
		BarDist = Abs(NextPos.Z - GoalHeight);

		if (NextPos.Z <= GoalHeight + 14.0 && (PostDistL < 22.0 || PostDistR < 22.0))
		{
			NextPos.X = Side * (PitchHalfX - BallRadius - 2.0);
			BallVel.X = -Side * FMax(220.0, Abs(BallVel.X) * 0.72);
			BallVel.Y += (FRand() - 0.5) * 260.0;
			bIsShot = false;
			if (PostSound != None)
				PlaySound(PostSound, SLOT_Misc, 2.2, false, 3200, 1.4);
			if (SGame != None)
				SGame.OnWoodworkHit(Side, false);
		}
		else if (Abs(NextPos.Y) <= GoalHalfY + 12.0 && BarDist < 18.0 && Abs(NextPos.X) > PitchHalfX - 24.0)
		{
			NextPos.X = Side * (PitchHalfX - BallRadius - 2.0);
			BallVel.X = -Side * FMax(220.0, Abs(BallVel.X) * 0.68);
			BallVel.Z = FMax(140.0, Abs(BallVel.Z) * 0.65);
			bIsShot = false;
			if (PostSound != None)
				PlaySound(PostSound, SLOT_Misc, 2.2, false, 3200, 1.25);
			if (SGame != None)
				SGame.OnWoodworkHit(Side, true);
		}
		else if (Abs(NextPos.X) > PitchHalfX + 6.0 && Abs(NextPos.Y) < GoalHalfY - 12.0 && NextPos.Z < GoalHeight - 10.0)
		{
			// GOOOAL!!
			bInGoalNet = true;
			GoalScoredSide = Side;
			bIsShot = false;
			bIsCross = false;
			SetLocation(NextPos);
			ApplySpin(BallVel, dt);
			if (Shadow != None)
				Shadow.UpdateFromBall(NextPos);
			if (SGame != None)
				SGame.OnGoalScored(Side);
			return;
		}
		else if (Abs(NextPos.X) > PitchHalfX + 14.0 && (Abs(NextPos.Y) >= GoalHalfY - 12.0 || NextPos.Z >= GoalHeight - 10.0))
		{
			// Real Endline Out -> Corner Kick, Goal Kick, or Missed Shootout Penalty!
			SetLocation(NextPos);
			if (Shadow != None)
				Shadow.UpdateFromBall(NextPos);
			if (SGame != None && (SGame.MatchPhase == 2 || SGame.MatchPhase == 7 || SGame.MatchPhase == 10))
			{
				SGame.OnEndlineOut(Side, NextPos);
				return;
			}
			// Fallback bounce outside live play
			NextPos.X = Side * (PitchHalfX - BallRadius);
			BallVel.X = -Side * FMax(120.0, Abs(BallVel.X) * 0.5);
		}
	}

	// Check Touchlines (Y = +-1150) -> Real Throw-In!
	if (Abs(NextPos.Y) > PitchHalfY + 14.0)
	{
		SetLocation(NextPos);
		if (Shadow != None)
			Shadow.UpdateFromBall(NextPos);
		if (SGame != None && SGame.MatchPhase == 2)
		{
			SGame.OnTouchlineOut(NextPos);
			return;
		}
		NextPos.Y = FClamp(NextPos.Y, -(PitchHalfY - BallRadius), PitchHalfY - BallRadius);
		BallVel.Y = -BallVel.Y * 0.5;
	}

	SetLocation(NextPos);
	ApplySpin(BallVel, dt);
	if (Shadow != None)
		Shadow.UpdateFromBall(NextPos);

	// Anti-stuck watchdog during live play
	if (SGame != None && SGame.MatchPhase == 2)
	{
		Spd = VSize(NextPos - StuckRefPos);
		if (Spd < 24.0)
		{
			StuckTimer += dt;
			if (StuckTimer > 2.8)
			{
				BallVel = Normal(vect(0, 0, 0) - NextPos) * 340.0 + vect(0, 0, 140);
				StuckTimer = 0.0;
				StuckRefPos = NextPos;
			}
		}
		else
		{
			StuckTimer = 0.0;
			StuckRefPos = NextPos;
		}
	}
}

function AdvanceBall(float dt)
{
	if (SGame == None)
		return;
	if (SGame.MatchPhase != 2 && SGame.MatchPhase != 3 && SGame.MatchPhase != 7 && SGame.MatchPhase != 10)
		return;

	dt = FMin(dt, 0.05);
	StepPhysics(dt * 0.5);
	StepPhysics(dt * 0.5);
}

function Tick(float DeltaTime)
{
	// Driven by SoccerGame.StepMatch() in exact lockstep (supports ?SimSpeed=1..8)
}

defaultproperties
{
	DrawType=DT_Mesh
	Mesh=Mesh'UTSoccer.SoccerBallM'
	Texture=Texture'UTSoccer.SoccerBallTex'
	Skin=Texture'UTSoccer.SoccerBallTex'
	Style=STY_Normal
	bUnlit=False
	AmbientGlow=32
	ScaleGlow=1.15
	bCollideActors=False
	bCollideWorld=False
	bBlockActors=False
	bBlockPlayers=False
	bAlwaysRelevant=True
	Physics=PHYS_None
	BallRadius=18.0
	PitchHalfX=1800.0
	PitchHalfY=1150.0
	GoalHalfY=210.0
	GoalHeight=155.0
	GoalDepth=150.0
}
