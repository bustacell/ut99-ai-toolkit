//=============================================================================
// SoccerShockCore - Flying ASMD Shock Core that detonates into a genuine UT99
// purple Shock Combo (beam -> ShockExplo + UT_ComboRing + ShockrifleWave),
// gibbing unshielded players and rocket-blasting the soccer ball if nearby!
//=============================================================================
class SoccerShockCore extends Actor;

var SoccerGame SGame;
var SoccerBot Shooter;
var SoccerBot TargetBot;
var vector CoreVel;
var vector TargetPos;
var float FuseTimer;
var bool bIsGoalieRevenge;
var bool bDetonated;
var bool bReplayGhost;   // replay copy: moved by the game, no damage, no own flight

function PostBeginPlay()
{
	// the Shock Rifle's own alt-fire ball (ShockProj) look
	DrawType = class'Botpack.ShockProj'.default.DrawType;
	Texture = class'Botpack.ShockProj'.default.Texture;
	Mesh = class'Botpack.ShockProj'.default.Mesh;
	DrawScale = class'Botpack.ShockProj'.default.DrawScale;
	Skin = class'Botpack.ShockProj'.default.Skin;
	Style = class'Botpack.ShockProj'.default.Style;
}

function LaunchCore(SoccerGame G, SoccerBot InShooter, vector StartPos, vector InTargetPos, SoccerBot InTargetBot, float Speed, float InFuse, bool bRevenge)
{
	local vector Dir;

	SGame = G;
	Shooter = InShooter;
	TargetPos = InTargetPos;
	TargetBot = InTargetBot;
	bIsGoalieRevenge = bRevenge;
	FuseTimer = InFuse;
	bDetonated = false;

	SetLocation(StartPos);
	Dir = InTargetPos - StartPos;
	if (VSize(Dir) > 1.0)
		CoreVel = Normal(Dir) * Speed;
	else
		CoreVel = vect(1, 0, 0) * Speed;

	PlaySound(Sound'Botpack.TazerAltFire', SLOT_Misc, 2.2, false, 3200);
}

function DetonateCombo()
{
	local int i;
	local SoccerBot B;
	local float Dist, Radius;
	local vector PushDir;
	local class<Actor> RingC, WaveC, ExploC;

	if (bDetonated)
		return;
	bDetonated = true;

	// Visual: Shoot primary Shock Beam from Shooter into the core right as it detonates!
	if (Shooter != None && SGame != None)
		SGame.SpawnShockBeamFX(Shooter.Location + vect(0, 0, 14), Location, false, 1.5);

	// Classic UT99 Purple Shock Combo visual & audio explosion!
	RingC  = class<Actor>(DynamicLoadObject("Botpack.UT_ComboRing", class'Class'));
	WaveC  = class<Actor>(DynamicLoadObject("Botpack.ShockrifleWave", class'Class'));
	ExploC = class<Actor>(DynamicLoadObject("Botpack.ShockExplo", class'Class'));
	if (RingC != None)  Spawn(RingC,  Self, , Location, rot(0, 0, 0));
	if (WaveC != None)  Spawn(WaveC,  Self, , Location, rot(0, 0, 0));
	if (ExploC != None) Spawn(ExploC, Self, , Location, rot(0, 0, 0));
	PlaySound(Sound'Botpack.AmpFire', SLOT_Misc, 2.8, false, 4000, 0.85);

	if (SGame == None)
	{
		Destroy();
		return;
	}

	// 1. ASMD Ball-Blasting: Shock Combo near the ball launches it like a 165 KM/H plasma cannonball!
	if (!bIsGoalieRevenge && SGame.Ball != None && SGame.MatchPhase == 2)
	{
		Dist = VSize((SGame.Ball.Location - Location) * vect(1, 1, 0));
		if (Dist < 290.0)
		{
			PushDir = SGame.Ball.Location - Location;
			PushDir.Z = 0.0;
			if (VSize(PushDir) < 5.0 && Shooter != None)
				PushDir = vect(1, 0, 0) * Shooter.AttackDir();
			SGame.Ball.KickBall(Shooter, PushDir, 1520.0 + FRand() * 280.0, 240.0 + FRand() * 140.0, true, false, (FRand() - 0.5) * 200.0);
			SGame.LogEvent("SHOCK_BALL_BLAST|shooter=" $ Shooter.DisplayName);
		}
	}

	if (bIsGoalieRevenge)
		SGame.NoteRevengeDetonation(Location);

	// 2. Goalie Revenge Execution directly hits TargetBot (unless protected by Shield Belt!)
	if (bIsGoalieRevenge && TargetBot != None && !TargetBot.bEliminated
		&& VSize(TargetBot.Location - Location) < 190.0)
	{
		TargetBot.TakeShockDamage(180, Shooter, Location, true, true);
		Destroy();
		return;
	}

	// 3. Open-play AoE Shock Combo damage (wounds full-HP targets, instant-gibs wounded players!)
	Radius = 125.0;
	for (i = 0; i < SGame.SoccerBotCount; i++)
	{
		B = SGame.AllBots[i];
		if (B == None || B.bEliminated || B.bIsInvincibleGK || B == Shooter)
			continue;
		if (Shooter != None && B.TeamNum == Shooter.TeamNum)
			continue;  // No friendly-fire teamkills
		Dist = VSize((B.Location - Location) * vect(1, 1, 0));
		if (Dist < Radius)
			B.TakeShockDamage(72, Shooter, Location, true, false);
	}

	Destroy();
}

function Tick(float DeltaTime)
{
	local float dt, Dist;
	local vector Aim, NextP;

	if (bDetonated || bReplayGhost)
		return;

	dt = FMin(DeltaTime, 0.05);
	FuseTimer -= dt;

	// Straight flight like a real shock ball (aimed with lead at launch); the keeper's beam detonates it when it
	// reaches the aim point or passes close to the scorer. No homing: a curving core looked like it was lost.
	if (bIsGoalieRevenge && TargetBot != None && !TargetBot.bEliminated)
	{
		Dist = VSize(TargetBot.Location + vect(0, 0, 10) - Location);
		if (Dist < 110.0 || FuseTimer <= 0.0 || VSize(TargetPos - Location) < 60.0)
		{
			DetonateCombo();
			return;
		}
	}
	else if (FuseTimer <= 0.0 || VSize(TargetPos - Location) < 75.0)
	{
		DetonateCombo();
		return;
	}

	NextP = Location + CoreVel * dt;
	SetLocation(NextP);
}

defaultproperties
{
	Style=STY_Translucent
	bUnlit=True
	AmbientGlow=255
	LightType=LT_Steady
	LightEffect=LE_NonIncidence
	LightBrightness=220
	LightHue=195
	LightSaturation=60
	LightRadius=10
	bCollideActors=False
	bCollideWorld=False
	bBlockActors=False
	bBlockPlayers=False
	bAlwaysRelevant=True
	Physics=PHYS_None
}
