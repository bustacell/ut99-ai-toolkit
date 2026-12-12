//=============================================================================
// SoccerBot - 11v11 UT99 SHOCK SOCCER AI Pawn!
//   - Every player carries a visible ASMD Shock Rifle (Botpack.ShockRifle)
//   - Goalkeepers are ALWAYS invincible Xan Kriegor (Boss mesh + Gold/Red armor)
//   - Football-first AI + opportunistic Shock Rifle beams & Shock Combos
//   - Permanent elimination (dead bodies, gibs & blood pools stay all match!)
//   - Dynamic formation rebalancing as teammates fall
//   - Pitch powerups: Shield Belt (survives Xan!), UDamage (175 km/h rockets!), Jump Boots
//=============================================================================
class SoccerBot extends TMale2Bot;

var SoccerGame SGame;
var SoccerBall Ball;
var int TeamNum;          // 0 = Home, 1 = Away
var int RoleIndex;        // 0=GK, 1..10=Outfield
var string RoleTag;
var int SquadNumber;
var string DisplayName;
var Texture PortraitTex;
var class<ChallengeVoicePack> SoccerVoice;   // the legend's own UT voice (taunts during the match)
var int CharSlot;         // SoccerKits character table index + 1 (set by the game before ConfigurePlayer; 0 = legend id)
var int GoalsScored;
var int Assists;
var int SavesMade;
var int YellowCards;
var int Frags;
var float MatchRating;

// Shock Soccer combat, survival & powerup state
var bool bIsInvincibleGK;
var bool bEliminated;
var int SoccerHP;
var int ShieldArmor;
var float UDamageTimer;
var float JumpBootsTimer;
var bool bHasBounty;      // True when 2+ goals scored -> glowing high-priority target!
var float ShockCooldown;
var float DamageFlashTimer;
var vector LastDeathLoc;
var float RespawnTimer;

// Normalized home formation coordinates (dynamically updated as teammates fall!)
var float BaseX;
var float BaseY;

// Tactical & animation state
var int PressRank;
var float DecisionTimer;
var float KickFreezeTimer;
var float LastFragTime;      // multi-kill window (UT: 3 s)
var int MultiLevel;
var int SpreeCount;
var name IdleAnim;           // per-player UT idle loop (Breath1L / Breath2L)
var float IdleRate;
var float SaveCooldown;
var bool bIsRunningAnim;
var bool bIsCelebrating;
var bool bWonGoal;
var bool bFleeingXan;
var bool bWasOffsideAtPass;

// Visual jump arc & GK lateral dive
var float HopZ;
var float JumpVelZ;
var float DiveTimer;
var vector DiveVel;
var vector CelebTarget;

// In-engine 20 Hz circular replay buffer (120 frames = 6.0s -> captures Goal + Xan Revenge Combo!)
var vector ReplayPos[120];
var rotator ReplayRot[120];
var byte ReplayAlive[120];

function PostBeginPlay()
{
	Super.PostBeginPlay();
	Enemy = None;
	bCanJump = true;
	Health = 9999;
	SoccerHP = 100;
}

function TakeDamage(int Damage, Pawn instigatedBy, vector hitlocation, vector momentum, name damageType) {}
function Died(Pawn Killer, name damageType, vector HitLocation) {}
function AddDefaultInventory() {}

function EquipShockRifle()
{
	local Weapon W;

	if (Weapon != None && Weapon.IsA('ShockRifle'))
		return;
	W = Spawn(class'Botpack.ShockRifle', Self, , Location, Rotation);
	if (W != None)
	{
		W.RespawnTime = 0.0;
		W.GiveTo(Self);
		W.bHeldItem = true;
		W.GiveAmmo(Self);
		W.AmbientGlow = 0;
		W.SetSwitchPriority(Self);
		Weapon = W;
		PendingWeapon = None;
		W.BringUp();
	}
}

function ConfigurePlayer(SoccerGame G, SoccerBall B, int InTeam, int InRole, int InNum, int LegendId, string InTag, float InBX, float InBY, string ClubCode)
{
	local string LegendName;

	SGame = G;
	Ball = B;
	TeamNum = InTeam;
	RoleIndex = InRole;
	SquadNumber = InNum;
	RoleTag = InTag;
	BaseX = InBX;
	BaseY = InBY;
	GoalsScored = 0;
	Assists = 0;
	SavesMade = 0;
	YellowCards = 0;
	Frags = 0;
	MatchRating = 6.0;

	bIsInvincibleGK = (InRole == 0);
	bEliminated = false;
	RespawnTimer = 0.0;
	SoccerHP = 100;
	ShieldArmor = 0;
	UDamageTimer = 0.0;
	JumpBootsTimer = 0.0;
	bHasBounty = false;
	ShockCooldown = 4.5 + FRand() * 6.5;

	// Keepers wear a team colour neither side plays in (gold / green against RED v BLU), like a real keeper kit
	if (InRole == 0 && G != None && G.KeeperCode[InTeam] != "")
		ClubCode = G.KeeperCode[InTeam];
	if (CharSlot > 0)
		LegendName = class'UTSoccer.SoccerKits'.static.ApplyCharacter(Self, CharSlot - 1, InTeam, ClubCode, PortraitTex);
	else
		LegendName = class'UTSoccer.SoccerKits'.static.ApplyLegendById(Self, LegendId, InTeam, ClubCode, PortraitTex);
	if (InRole == 0)
		DrawScale *= 1.08;
	DisplayName = LegendName;
	IdleRate = 0.32 + FRand() * 0.22;
	if (FRand() < 0.5 && HasAnim('Breath2L'))
		IdleAnim = 'Breath2L';
	else if (HasAnim('Breath1L'))
		IdleAnim = 'Breath1L';
	else if (HasAnim('Breath1'))
		IdleAnim = 'Breath1';
	else
		IdleAnim = 'StillLgFr';

	if (PlayerReplicationInfo != None)
	{
		PlayerReplicationInfo.PlayerName = DisplayName;
		PlayerReplicationInfo.Team = InTeam;
	}

	// Visible ASMD Shock Rifle for all 22 players!
	EquipShockRifle();

	if (RoleIndex == 0)
		GroundSpeed = 405.0;
	else if (RoleIndex == 8 || RoleIndex == 9 || RoleIndex == 10)
		GroundSpeed = 408.0;
	else
		GroundSpeed = 388.0;

	AccelRate = 2400.0;
}

function float AttackDir()
{
	local float D;
	if (TeamNum == 0)
		D = 1.0;
	else
		D = -1.0;
	if (SGame != None && SGame.bSidesSwapped)
		D = -D;
	return D;
}

function UpdateAuraVisuals()
{
	if (bEliminated)
	{
		LightType = LT_None;
		AmbientGlow = 0;
		return;
	}
	if (UDamageTimer > 0.0)
	{
		// Blazing purple UDamage aura!
		LightType = LT_Steady;
		LightBrightness = 220;
		LightHue = 198;
		LightSaturation = 40;
		LightRadius = 8;
		AmbientGlow = 140;
	}
	else if (ShieldArmor > 0)
	{
		// Golden Shield Belt aura!
		LightType = LT_Steady;
		LightBrightness = 200;
		LightHue = 38;
		LightSaturation = 55;
		LightRadius = 7;
		AmbientGlow = 120;
	}
	else if (bHasBounty)
	{
		// Scorer Bounty golden-orange target glow!
		LightType = LT_Steady;
		LightBrightness = 175;
		LightHue = 22;
		LightSaturation = 65;
		LightRadius = 7;
		AmbientGlow = 96;
	}
	else if (JumpBootsTimer > 0.0)
	{
		LightType = LT_Steady;
		LightBrightness = 150;
		LightHue = 140;
		LightSaturation = 70;
		LightRadius = 6;
		AmbientGlow = 72;
	}
	else
	{
		LightType = LT_None;
		AmbientGlow = 0;
	}
}

function ApplyPowerup(int PType)
{
	if (PType == 0)
	{
		ShieldArmor = 150;
		PlaySound(Sound'Botpack.AmpPickup', SLOT_Misc, 2.0, false, 2800);
	}
	else if (PType == 1)
	{
		UDamageTimer = 18.0;
		PlaySound(Sound'Botpack.AmpPickup', SLOT_Misc, 2.2, false, 3000, 1.15);
	}
	else
	{
		JumpBootsTimer = 22.0;
		PlaySound(Sound'Botpack.BootSnd', SLOT_Misc, 2.0, false, 2800);
	}
	MatchRating = FMin(9.9, MatchRating + 0.25);
	UpdateAuraVisuals();
}

// Shock Rifle / Shock Combo / Red-Card Smite damage & permanent elimination!
function TakeShockDamage(int Dmg, SoccerBot Attacker, vector HitOrigin, bool bForceGib, bool bGoalieRevenge)
{
	local int LeftDmg;
	local vector PushDir;
	local class<Actor> HitFX;

	if (bEliminated || bIsInvincibleGK)
		return;

	DamageFlashTimer = 0.25;
	PushDir = Location - HitOrigin;
	PushDir.Z = 0.0;
	if (VSize(PushDir) > 1.0)
		PushDir = Normal(PushDir);
	else
		PushDir = vect(1, 0, 0);

	// 1. Shield Belt absorbs normal hits. The keeper's revenge combo goes straight through it: a scorer walking
	// away from a full hit looked like a bug.
	if (bGoalieRevenge && ShieldArmor > 0)
	{
		ShieldArmor = 0;
		UpdateAuraVisuals();
	}
	if (ShieldArmor > 0)
	{
		if (ShieldArmor >= Dmg)
		{
			ShieldArmor -= Dmg;
			Dmg = 0;
		}
		else
		{
			LeftDmg = Dmg - ShieldArmor;
			ShieldArmor = 0;
			Dmg = LeftDmg;
		}
		UpdateAuraVisuals();
	}

	// Blood hit splash on grass even on non-lethal hits!
	if (Dmg > 0)
	{
		HitFX = class<Actor>(DynamicLoadObject("Botpack.UT_BloodPuff", class'Class'));
		if (HitFX != None)
			Spawn(HitFX, Self, , Location + vect(0, 0, 10), rotator(PushDir));
		SoccerHP -= Dmg;
	}

	if (SoccerHP <= 0)
		DieOnPitch(Attacker, bForceGib || (Dmg >= 75), PushDir, bGoalieRevenge);
}

function DieOnPitch(SoccerBot Killer, bool bGib, vector HitDir, bool bGoalieRevenge)
{
	local int i;
	local SoccerCorpse C;
	local SoccerBloodPool Pool;
	local class<Actor> BurstC, PuffC;
	local vector GibV, DeathLoc;

	if (bEliminated)
		return;

	SpreeCount = 0;
	MultiLevel = 0;
	DeathLoc = Location;
	LastDeathLoc = DeathLoc;
	bEliminated = true;
	bFleeingXan = false;
	bIsCelebrating = false;
	ShieldArmor = 0;
	UDamageTimer = 0.0;
	JumpBootsTimer = 0.0;
	UpdateAuraVisuals();

	// Drop the ball if we were carrying it!
	if (Ball != None && Ball.Holder == Self)
	{
		Ball.Holder = None;
		Ball.BallVel = HitDir * 240.0 + vect(0, 0, 120);
	}

	// ?Gore=0: players still fall, but no blood, pools or gibs (gore is a per-film choice)
	if (SGame != None && SGame.bNoGore)
		bGib = false;

	// Persistent blood pools on the pitch (stay all match)
	for (i = 0; i < 2 && (SGame == None || !SGame.bNoGore); i++)
	{
		Pool = Spawn(class'UTSoccer.SoccerBloodPool', SGame, , DeathLoc, rot(0, 0, 0));
		if (Pool != None)
			Pool.InitPool(DeathLoc + vect(1, 0, 0) * ((FRand() - 0.5) * 48.0) + vect(0, 1, 0) * ((FRand() - 0.5) * 48.0), 1.15 + FRand() * 0.75);
	}

	if (bGib)
	{
		// Full UT99 gib explosion + 5 persistent flying/resting body chunks + blood burst!
		BurstC = class<Actor>(DynamicLoadObject("Botpack.UT_BloodBurst", class'Class'));
		PuffC  = class<Actor>(DynamicLoadObject("Botpack.UT_BigBloodPuff", class'Class'));
		if (BurstC != None) Spawn(BurstC, Self, , DeathLoc + vect(0, 0, 12), rot(0, 0, 0));
		if (PuffC  != None) Spawn(PuffC,  Self, , DeathLoc + vect(0, 0, 16), rot(0, 0, 0));
		PlaySound(Sound'Botpack.NewGib', SLOT_Misc, 2.6, false, 3600);

		for (i = 0; i < 5; i++)
		{
			C = Spawn(class'UTSoccer.SoccerCorpse', SGame, , DeathLoc + vect(0, 0, 16), rot(0, 0, 0));
			if (C != None)
			{
				GibV = HitDir * (240.0 + FRand() * 260.0)
					+ vect(1, 0, 0) * ((FRand() - 0.5) * 320.0)
					+ vect(0, 1, 0) * ((FRand() - 0.5) * 320.0)
					+ vect(0, 0, 1) * (260.0 + FRand() * 260.0);
				C.InitGib(DeathLoc + vect(0, 0, 16), GibV, i % 4, Self);
			}
		}
	}
	else
	{
		// Persistent fallen body wearing their exact numbered club jersey!
		if (SGame == None || !SGame.bNoGore)
		{
			PuffC = class<Actor>(DynamicLoadObject("Botpack.UT_BigBloodHit", class'Class'));
			if (PuffC != None) Spawn(PuffC, Self, , DeathLoc + vect(0, 0, 10), rot(0, 0, 0));
		}
		PlaySound(Sound'Botpack.NewGib', SLOT_Misc, 1.5, false, 2400, 1.25);

		C = Spawn(class'UTSoccer.SoccerCorpse', SGame, , DeathLoc, Rotation);
		if (C != None)
			C.InitBody(Self, HitDir);
	}

	// Move live pawn off-pitch until match-scaled respawn timer completes (corpse/gibs/blood stay permanently!)
	bHidden = true;
	if (Weapon != None)
		Weapon.bHidden = true;
	Velocity = vect(0, 0, 0);
	SetLocation(vect(0, 0, -600));
	if (SGame != None)
	{
		RespawnTimer = SGame.GetRespawnDelay();
		SGame.OnPlayerEliminated(Self, Killer, bGib, bGoalieRevenge);
	}
}

function RespawnOnPitch()
{
	local vector SpawnPos;
	local float AD, SideY;
	local class<Actor> TeleFX;

	if (!bEliminated || SGame == None)
		return;

	AD = AttackDir();
	if (FRand() < 0.5) SideY = -1040.0;
	else SideY = 1040.0;
	SpawnPos = vect(1, 0, 0) * (-AD * (320.0 + FRand() * 750.0)) + vect(0, 1, 0) * SideY + vect(0, 0, 42);

	bEliminated = false;
	RespawnTimer = 0.0;
	SoccerHP = 100;
	ShieldArmor = 0;
	UDamageTimer = 0.0;
	JumpBootsTimer = 0.0;
	ShockCooldown = 4.0 + FRand() * 4.0;
	bHidden = false;
	if (Weapon != None)
	{
		Weapon.bHeldItem = true;
		Weapon.bHidden = false;
	}
	UpdateAuraVisuals();
	WarpToSpot(SpawnPos, vect(0, 0, 42));

	TeleFX = class<Actor>(DynamicLoadObject("Botpack.UTTeleportEffect", class'Class'));
	if (TeleFX != None)
		Spawn(TeleFX, Self, , SpawnPos, rot(0, 0, 0));
	PlaySound(Sound'Botpack.AmpPickup', SLOT_Misc, 1.5, false, 2600, 1.35);

	SGame.OnPlayerRespawned(Self);
}

function StartJump(float UpVel)
{
	if (HopZ <= 2.0)
	{
		if (JumpBootsTimer > 0.0)
		{
			UpVel *= 1.65;
			PlaySound(Sound'Botpack.BootSnd', SLOT_Misc, 1.6, false, 2200);
		}
		JumpVelZ = UpVel;
		if (HasAnim('JumpLg'))
			PlayAnim('JumpLg', 1.1, 0.06);
		else if (HasAnim('JumpLgFr'))
			PlayAnim('JumpLgFr', 1.1, 0.06);
		else if (HasAnim('JumpSm'))
			PlayAnim('JumpSm', 1.1, 0.06);
		else if (HasAnim('Jumping'))
			PlayAnim('Jumping', 1.1, 0.06);
	}
}

function StartDive(vector Dir, float Speed, float Dur)
{
	DiveVel = Dir;
	DiveVel.Z = 0.0;
	if (VSize(DiveVel) > 0.01)
		DiveVel = Normal(DiveVel) * Speed;
	DiveTimer = Dur;
	if (DiveVel.Y >= 0.0 && HasAnim('DodgeR'))
		PlayAnim('DodgeR', 1.1, 0.05);
	else if (HasAnim('DodgeL'))
		PlayAnim('DodgeL', 1.1, 0.05);
}

function WarpToSpot(vector Pos, vector FaceTarget)
{
	local vector Diff;
	local rotator R;

	if (bEliminated)
		return;

	Pos.X = FClamp(Pos.X, -1890.0, 1890.0);
	Pos.Y = FClamp(Pos.Y, -1220.0, 1220.0);
	Pos.Z = 42.0;

	Velocity = vect(0, 0, 0);
	Acceleration = vect(0, 0, 0);
	HopZ = 0.0;
	JumpVelZ = 0.0;
	DiveTimer = 0.0;
	bIsCelebrating = false;
	bWonGoal = false;
	bFleeingXan = false;
	bWasOffsideAtPass = false;
	SetPhysics(PHYS_None);
	SetLocation(Pos);

	Diff = FaceTarget - Pos;
	Diff.Z = 0.0;
	if (VSize(Diff) > 2.0)
		R = rotator(Diff);
	else if (AttackDir() > 0)
		R = rot(0, 0, 0);
	else
		R = rot(0, 32768, 0);
	R.Pitch = 0;
	R.Roll = 0;
	SetRotation(R);
	ViewRotation = R;
	DesiredRotation = R;
	PlayIdlePose();
}

function vector GetKickoffPos(bool bTeamHasKickoff)
{
	local float AD, X, Y;
	AD = AttackDir();

	if (RoleIndex == 0)
	{
		X = -AD * 1680.0;
		Y = 0.0;
	}
	else if (RoleTag == "ST" && bTeamHasKickoff)
	{
		X = -AD * 55.0;
		Y = 0.0;
	}
	else if (RoleTag == "ST")
	{
		X = -AD * 360.0;
		Y = 0.0;
	}
	else
	{
		X = -AD * FClamp((0.88 - BaseX) * 780.0, 160.0, 1450.0);
		Y = BaseY * 920.0;
	}
	return vect(1, 0, 0) * X + vect(0, 1, 0) * Y + vect(0, 0, 42);
}

function WarpToKickoff(bool bTeamHasKickoff)
{
	local vector P, Face;
	if (bEliminated)
		return;
	P = GetKickoffPos(bTeamHasKickoff);
	Face = vect(0, 0, 42);
	if (VSize(Face - P) < 80.0)
		Face = P + vect(1, 0, 0) * (AttackDir() * 200.0);
	WarpToSpot(P, Face);
	KickFreezeTimer = 0.0;
	DecisionTimer = 0.1 + FRand() * 0.15;
}

function PlayRunPose(float Rate)
{
	if (HopZ > 4.0 || DiveTimer > 0.0)
		return;
	if (!bIsRunningAnim || AnimSequence == IdleAnim || AnimSequence == 'Breath1' || AnimSequence == 'StillSmFr' || AnimSequence == 'StillLgFr')
	{
		if (HasAnim('RunLg'))
			LoopAnim('RunLg', Rate, 0.12);
		else if (HasAnim('RunLgFr'))
			LoopAnim('RunLgFr', Rate, 0.12);
		else if (HasAnim('RunSm'))
			LoopAnim('RunSm', Rate, 0.12);
		else if (HasAnim('Run'))
			LoopAnim('Run', Rate, 0.12);
		bIsRunningAnim = true;
	}
}

function PlayIdlePose()
{
	if (HopZ > 4.0 || DiveTimer > 0.0)
		return;
	// UT's own weapon-holding idle (Breath1L/2L), at a per-player rate so 22 players never breathe in sync.
	// (StillLgFr, used before, is the frozen aiming pose: a pitch full of statues.)
	if (bIsRunningAnim || !IsAnimating() || AnimSequence == 'StillLgFr' || AnimSequence == 'Breath1')
	{
		if (AnimSequence != IdleAnim && HasAnim(IdleAnim))
			LoopAnim(IdleAnim, IdleRate, 0.25);
		bIsRunningAnim = false;
	}
}

function StartCelebration(bool bScorerTeam, vector GoalPos, bool bIsScorer)
{
	local float CornerY;

	if (bEliminated)
		return;

	bWonGoal = bScorerTeam;
	bIsCelebrating = bScorerTeam;
	bFleeingXan = bIsScorer;
	bIsRunningAnim = false;
	Velocity = vect(0, 0, 0);
	Acceleration = vect(0, 0, 0);

	if (Location.Y >= 0)
		CornerY = 980.0;
	else
		CornerY = -980.0;

	if (bScorerTeam)
	{
		if (bIsScorer)
		{
			// Scorer frantically sprints/dodges away from Xan's incoming Shock Combo!!
			CelebTarget = vect(1, 0, 0) * FClamp(GoalPos.X * 0.45, -900.0, 900.0) + vect(0, 1, 0) * CornerY + vect(0, 0, 42);
			StartJump(210.0);
		}
		else if (VSize((GoalPos - Location) * vect(1, 1, 0)) < 950.0)
		{
			CelebTarget = vect(1, 0, 0) * FClamp(GoalPos.X * 0.80, -1500.0, 1500.0) + vect(0, 1, 0) * (CornerY * 0.72) + vect(0, 0, 42);
		}
		else
		{
			CelebTarget = Location;
			if (FRand() < 0.5 && HasAnim('Victory1'))
				LoopAnim('Victory1', 1.0, 0.1);
			else if (HasAnim('Wave'))
				LoopAnim('Wave', 1.0, 0.1);
		}
	}
	else
	{
		CelebTarget = Location;
		if (HasAnim(IdleAnim))
			LoopAnim(IdleAnim, IdleRate, 0.2);
	}
}

function ApplyReplayPose(vector NewPos, rotator NewRot, float MoveDist, bool bAliveAtFrame)
{
	if (!bAliveAtFrame)
	{
		bHidden = true;
		if (Weapon != None) Weapon.bHidden = true;
		SetLocation(vect(0, 0, -600));
		return;
	}
	bHidden = false;
	if (Weapon != None)
	{
		Weapon.bHeldItem = true;
		Weapon.bHidden = false;
	}
	SetLocation(NewPos);
	NewRot.Pitch = 0;
	NewRot.Roll = 0;
	SetRotation(NewRot);
	ViewRotation = NewRot;
	DesiredRotation = NewRot;
	if (MoveDist > 2.2)
	{
		if (AnimSequence != 'RunLg' && AnimSequence != 'RunLgFr' && AnimSequence != 'RunSm' && AnimSequence != 'Run')
		{
			if (HasAnim('RunLg'))
				LoopAnim('RunLg', 0.65, 0.10);
			else if (HasAnim('RunLgFr'))
				LoopAnim('RunLgFr', 0.65, 0.10);
			else if (HasAnim('RunSm'))
				LoopAnim('RunSm', 0.65, 0.10);
			else if (HasAnim('Run'))
				LoopAnim('Run', 0.65, 0.10);
		}
	}
	else if (AnimSequence != IdleAnim && HasAnim(IdleAnim))
		LoopAnim(IdleAnim, IdleRate, 0.14);
}

function RecordReplayFrame(int Slot)
{
	ReplayPos[Slot] = Location;
	ReplayRot[Slot] = Rotation;
	if (bEliminated)
		ReplayAlive[Slot] = 0;
	else
		ReplayAlive[Slot] = 1;
}

function ApplyReplayLerp(int Slot0, int Slot1, float Alpha)
{
	local vector P0, P1, NewP;
	local rotator R;
	local int Yaw0, Yaw1, Diff;
	local bool bAlive;

	bAlive = (ReplayAlive[Slot0] != 0 && ReplayAlive[Slot1] != 0);
	if (!bAlive)
	{
		ApplyReplayPose(vect(0, 0, -600), rot(0, 0, 0), 0.0, false);
		return;
	}
	P0 = ReplayPos[Slot0];
	P1 = ReplayPos[Slot1];
	NewP = P0 + (P1 - P0) * Alpha;

	// Smooth shortest-angle yaw interpolation in slow-mo!
	Yaw0 = ReplayRot[Slot0].Yaw & 65535;
	Yaw1 = ReplayRot[Slot1].Yaw & 65535;
	Diff = Yaw1 - Yaw0;
	if (Diff > 32768) Diff -= 65536;
	else if (Diff < -32768) Diff += 65536;
	R.Yaw = (Yaw0 + int(float(Diff) * Alpha)) & 65535;
	R.Pitch = 0;
	R.Roll = 0;

	ApplyReplayPose(NewP, R, VSize((P1 - P0) * vect(1, 1, 0)), true);
}

function UpdateJumpAndDive(float dt)
{
	local vector P;

	if (UDamageTimer > 0.0)
	{
		UDamageTimer = FMax(0.0, UDamageTimer - dt);
		if (UDamageTimer <= 0.0)
			UpdateAuraVisuals();
	}
	if (JumpBootsTimer > 0.0)
	{
		JumpBootsTimer = FMax(0.0, JumpBootsTimer - dt);
		if (JumpBootsTimer <= 0.0)
			UpdateAuraVisuals();
	}

	if (HopZ > 0.0 || JumpVelZ > 0.0)
	{
		HopZ += JumpVelZ * dt;
		JumpVelZ -= 950.0 * dt;
		if (HopZ <= 0.0)
		{
			HopZ = 0.0;
			JumpVelZ = 0.0;
			bIsRunningAnim = false;
		}
	}

	if (DiveTimer > 0.0)
	{
		DiveTimer = FMax(0.0, DiveTimer - dt);
		P = Location + DiveVel * dt;
		P.X = FClamp(P.X, -1860.0, 1860.0);
		P.Y = FClamp(P.Y, -1180.0, 1180.0);
		P.Z = 42.0 + HopZ;
		SetLocation(P);
		DiveVel *= FMax(0.0, 1.0 - 2.6 * dt);
		if (DiveTimer <= 0.0)
			bIsRunningAnim = false;
	}
}

function SteerToward(vector TargetPos, float MaxSpd, vector LookAtPos, float dt)
{
	local vector ToTarget, Sep, Diff, DesiredVel, CurVel, Dir, NextLoc;
	local float Dist, Spd, OtherDist;
	local rotator TargetRot;
	local int i;
	local SoccerBot Other;

	if (DiveTimer > 0.0 || bEliminated)
		return;

	TargetPos.Z = 42.0;
	ToTarget = TargetPos - Location;
	ToTarget.Z = 0.0;
	Dist = VSize(ToTarget);

	Sep = vect(0, 0, 0);
	if (SGame != None)
	{
		for (i = 0; i < SGame.SoccerBotCount; i++)
		{
			Other = SGame.AllBots[i];
			if (Other == None || Other == Self || Other.bEliminated)
				continue;
			Diff = Location - Other.Location;
			Diff.Z = 0.0;
			OtherDist = VSize(Diff);
			if (OtherDist > 1.0 && OtherDist < 60.0)
				Sep += Normal(Diff) * ((60.0 - OtherDist) / 60.0) * 240.0;
		}
	}

	if (Dist > 20.0)
	{
		Dir = Normal(ToTarget);
		Spd = FMin(MaxSpd, FMax(130.0, Dist * 3.8));
		DesiredVel = Dir * Spd + Sep;
		if (VSize(DesiredVel) > MaxSpd)
			DesiredVel = Normal(DesiredVel) * MaxSpd;
	}
	else
	{
		DesiredVel = Sep * 0.4;
	}

	if (Physics != PHYS_None)
		SetPhysics(PHYS_None);

	CurVel = Velocity;
	CurVel.Z = 0.0;
	CurVel = CurVel + (DesiredVel - CurVel) * FMin(1.0, dt * 10.0);
	Velocity.X = CurVel.X;
	Velocity.Y = CurVel.Y;
	Velocity.Z = 0.0;

	NextLoc = Location + CurVel * dt;
	NextLoc.X = FClamp(NextLoc.X, -1890.0, 1890.0);
	NextLoc.Y = FClamp(NextLoc.Y, -1220.0, 1220.0);
	NextLoc.Z = 42.0 + HopZ;
	SetLocation(NextLoc);

	Spd = VSize(CurVel);
	if (Spd > 55.0)
	{
		TargetRot = rotator(CurVel);
		PlayRunPose(FClamp(Spd / 340.0, 0.72, 1.38));
	}
	else
	{
		Diff = LookAtPos - Location;
		Diff.Z = 0.0;
		if (VSize(Diff) > 4.0)
			TargetRot = rotator(Diff);
		else
			TargetRot = Rotation;
		PlayIdlePose();
	}
	TargetRot.Pitch = 0;
	TargetRot.Roll = 0;
	SetRotation(TargetRot);
	DesiredRotation = TargetRot;
	ViewRotation = TargetRot;
}

// ============================================================================
// Opportunistic ASMD Shock Rifle Combat & Ball-Blasting ("Football First!")
// ============================================================================
function ThinkShockCombat(float dt)
{
	local int i, Dmg, VictimAlive;
	local float BestScore, Score, Dist, BallDist, HitChance;
	local SoccerBot Other, BestTarget;
	local SoccerShockCore Core;
	local vector AimPt, MuzzlePos, BlastDir;

	if (bEliminated || bIsInvincibleGK || SGame == None || SGame.MatchPhase != 2)
		return;

	ShockCooldown -= dt;
	if (ShockCooldown > 0.0)
		return;

	// Don't interrupt your own dribble unless someone is right in your face
	if (Ball != None && Ball.Holder == Self && FRand() < 0.72)
	{
		ShockCooldown = 0.9;
		return;
	}

	MuzzlePos = Location + vect(0, 0, 16);

	// Field players only beam the opposing ball carrier, close up and rarely: no combos, no shots that launch the
	// ball (those read as random explosions right before goals). Keepers keep the post-goal revenge combo.
	BestTarget = None;
	if (Ball != None && Ball.Holder != None && Ball.Holder.TeamNum != TeamNum && !Ball.Holder.bEliminated
		&& !Ball.Holder.bIsInvincibleGK)
	{
		Dist = VSize((Ball.Holder.Location - Location) * vect(1, 1, 0));
		if (Dist < 520.0)
			BestTarget = Ball.Holder;
	}
	if (BestTarget == None)
	{
		ShockCooldown = 0.8 + FRand() * 0.6;
		return;
	}
	ShockCooldown = 14.0 + FRand() * 10.0;
	if (UDamageTimer > 0.0)
		ShockCooldown *= 0.65;

	// Count target's surviving squad so depleted teams dodge slightly tighter for late-game drama
	VictimAlive = SGame.GetAliveCount(BestTarget.TeamNum);
	if (VictimAlive <= 5)
		HitChance = 0.22;
	else
		HitChance = 0.30;

	// 92% chance: crisp ASMD Primary Shock Beam!
	if (FRand() < HitChance)
	{
		// Clean hit!
		AimPt = BestTarget.Location + vect(0, 0, 12);
		SGame.SpawnShockBeamFX(MuzzlePos, AimPt, UDamageTimer > 0.0);
		if (UDamageTimer > 0.0)
		{
			Dmg = 45;
			PlaySound(Sound'Botpack.AmpFire', SLOT_Misc, 2.2, false, 3200);
		}
		else
		{
			Dmg = 34;
			PlaySound(Sound'Botpack.TazerFire', SLOT_Misc, 1.8, false, 2800);
		}
		BestTarget.TakeShockDamage(Dmg, Self, Location, UDamageTimer > 0.0, false);
	}
	else
	{
		// Dramatic near-miss beam zipping past!
		AimPt = BestTarget.Location + vect(1, 0, 0) * ((FRand() - 0.5) * 140.0) + vect(0, 1, 0) * ((FRand() - 0.5) * 140.0) + vect(0, 0, 20);
		SGame.SpawnShockBeamFX(MuzzlePos, AimPt, UDamageTimer > 0.0);
		PlaySound(Sound'Botpack.TazerFire', SLOT_Misc, 1.5, false, 2400);
	}
}

function vector GetDynamicAnchor()
{
	local float AD, BallNormX, BallNormY, ShiftX, TargetX, TargetY, DefLineX;
	local bool bWeHaveBall;

	AD = AttackDir();
	BallNormX = (Ball.Location.X / 1800.0) * AD;
	BallNormY = Ball.Location.Y / 1150.0;
	bWeHaveBall = (Ball.Holder != None && Ball.Holder.TeamNum == TeamNum) || (Ball.Holder == None && Ball.LastTouchTeam == TeamNum);

	if (bWeHaveBall)
		ShiftX = 0.24;
	else
		ShiftX = -0.18;

	TargetX = (BaseX * 0.68 + BallNormX * 0.42 + ShiftX) * 1620.0 * AD;
	TargetX = FClamp(TargetX, -1660.0, 1660.0);

	if (BaseX < -0.35)
	{
		if (AD > 0)
			TargetX = FMin(TargetX, 720.0);
		else
			TargetX = FMax(TargetX, -720.0);
	}
	else if (BaseX > 0.30)
	{
		DefLineX = SGame.GetOffsideLineX(TeamNum);
		if (AD > 0)
			TargetX = FClamp(TargetX, -480.0, FMax(Ball.Location.X, DefLineX) + 82.0);
		else
			TargetX = FClamp(TargetX, FMin(Ball.Location.X, DefLineX) - 82.0, 480.0);
	}

	TargetY = (BaseY * 0.78 + BallNormY * 0.36) * 1080.0;
	TargetY = FClamp(TargetY, -1100.0, 1100.0);

	return vect(1, 0, 0) * TargetX + vect(0, 1, 0) * TargetY + vect(0, 0, 42);
}

function float NearestOpponentDist(vector P)
{
	local int i;
	local float Best, D;
	local SoccerBot Other;

	Best = 9999.0;
	for (i = 0; i < SGame.SoccerBotCount; i++)
	{
		Other = SGame.AllBots[i];
		if (Other == None || Other.bEliminated || Other.TeamNum == TeamNum)
			continue;
		D = VSize((Other.Location - P) * vect(1, 1, 0));
		if (D < Best)
			Best = D;
	}
	return Best;
}

function bool IsPassLaneBlocked(vector A, vector B)
{
	local int i;
	local vector AB, AP, Closest;
	local float LenSq, T, Dist;
	local SoccerBot Other;

	AB = B - A;
	AB.Z = 0.0;
	LenSq = AB dot AB;
	if (LenSq < 100.0)
		return false;

	for (i = 0; i < SGame.SoccerBotCount; i++)
	{
		Other = SGame.AllBots[i];
		if (Other == None || Other.bEliminated || Other.TeamNum == TeamNum)
			continue;
		AP = Other.Location - A;
		AP.Z = 0.0;
		T = FClamp((AP dot AB) / LenSq, 0.0, 1.0);
		if (T < 0.12 || T > 0.92)
			continue;
		Closest = A + AB * T;
		Dist = VSize((Other.Location - Closest) * vect(1, 1, 0));
		if (Dist < 95.0)
			return true;
	}
	return false;
}

function ExecuteSetPieceKick(int SPType)
{
	local float AD, EnemyGoalX, DistGoal, ShotY, Curve, PassSpd, CornerSideY;
	local vector AimPos, PassLead;
	local SoccerBot Mate, BestMate, EnemyGK;
	local int i;
	local float BestScore, Score, MDist;

	AD = AttackDir();
	EnemyGoalX = AD * 1800.0;
	KickFreezeTimer = 0.28;

	if (SPType == 5)
	{
		if (SGame.MatchPhase == 9 || SGame.MatchPhase == 10)
			EnemyGoalX = -1800.0;

		if (FRand() < 0.08)
		{
			if (FRand() < 0.5) ShotY = -245.0;
			else ShotY = 245.0;
		}
		else if (FRand() < 0.46)
			ShotY = -165.0 + (FRand() - 0.5) * 45.0;
		else if (FRand() < 0.88)
			ShotY = 165.0 + (FRand() - 0.5) * 45.0;
		else
			ShotY = (FRand() - 0.5) * 40.0;

		AimPos = vect(1, 0, 0) * EnemyGoalX + vect(0, 1, 0) * ShotY;
		Ball.KickBall(Self, AimPos - Ball.Location, 1280.0 + FRand() * 200.0, 70.0 + FRand() * 145.0, true, false, (FRand() - 0.5) * 90.0);
		if (SGame.MatchPhase != 9 && SGame.MatchPhase != 10)
			SGame.OnShotTaken(Self);
		EnemyGK = SGame.GetTeamGK(1 - TeamNum);
		if (EnemyGK != None)
			EnemyGK.ReactToPenalty(ShotY);
		return;
	}

	if (SPType == 2)
	{
		if (Ball.Location.Y > 0) CornerSideY = 1.0;
		else CornerSideY = -1.0;
		AimPos = vect(1, 0, 0) * (AD * (1520.0 + FRand() * 140.0)) + vect(0, 1, 0) * ((FRand() - 0.5) * 320.0);
		Curve = -CornerSideY * AD * (210.0 + FRand() * 110.0);
		Ball.KickBall(Self, AimPos - Ball.Location, 920.0 + FRand() * 160.0, 310.0 + FRand() * 80.0, false, true, Curve);
		return;
	}

	if (SPType == 3)
	{
		if (FRand() < 0.65)
			Ball.KickBall(Self, vect(1, 0, 0) * AD + vect(0, 1, 0) * ((FRand() - 0.5) * 0.72), 1180.0 + FRand() * 180.0, 340.0 + FRand() * 80.0, false, false, 0.0);
		else
		{
			AimPos = vect(1, 0, 0) * (-AD * 880.0) + vect(0, 1, 0) * ((FRand() - 0.5) * 1400.0);
			Ball.KickBall(Self, AimPos - Ball.Location, 880.0, 140.0, false, false, 0.0);
		}
		return;
	}

	if (SPType == 4)
	{
		DistGoal = VSize((vect(1, 0, 0) * EnemyGoalX - Ball.Location) * vect(1, 1, 0));
		if (DistGoal < 1180.0 && (Ball.Location.X * AD) > 450.0)
		{
			EnemyGK = SGame.GetTeamGK(1 - TeamNum);
			if (EnemyGK != None && EnemyGK.Location.Y > 0) ShotY = -155.0 + (FRand() - 0.5) * 70.0;
			else ShotY = 155.0 + (FRand() - 0.5) * 70.0;
			AimPos = vect(1, 0, 0) * EnemyGoalX + vect(0, 1, 0) * ShotY;
			if (ShotY > 0) Curve = -AD * 240.0;
			else Curve = AD * 240.0;
			Ball.KickBall(Self, AimPos - Ball.Location, 1180.0 + FRand() * 180.0, 215.0 + FRand() * 110.0, true, false, Curve);
			SGame.OnShotTaken(Self);
			return;
		}
	}

	if (SPType == 1 && HasAnim('Wave'))
		PlayAnim('Wave', 1.4, 0.05);

	BestScore = -9999.0;
	BestMate = None;
	for (i = 0; i < SGame.SoccerBotCount; i++)
	{
		Mate = SGame.AllBots[i];
		if (Mate == None || Mate == Self || Mate.bEliminated || Mate.TeamNum != TeamNum || Mate.RoleIndex == 0)
			continue;
		MDist = VSize((Mate.Location - Ball.Location) * vect(1, 1, 0));
		if (MDist < 140.0 || MDist > 1050.0)
			continue;
		Score = NearestOpponentDist(Mate.Location) * 1.2 + ((Mate.Location.X - Ball.Location.X) * AD) * 0.45 + FRand() * 140.0;
		if (Score > BestScore)
		{
			BestScore = Score;
			BestMate = Mate;
		}
	}
	if (BestMate != None)
	{
		PassLead = BestMate.Location + vect(1, 0, 0) * (AD * 40.0);
		PassSpd = FClamp(VSize((PassLead - Ball.Location) * vect(1, 1, 0)) * 1.15 + 220.0, 560.0, 960.0);
		Ball.KickBall(Self, PassLead - Ball.Location, PassSpd, 155.0, false, false, 0.0);
	}
	else
	{
		Ball.KickBall(Self, vect(1, 0, 0) * AD + vect(0, 1, 0) * (-Location.Y * 0.0006), 720.0, 170.0, false, false, 0.0);
	}
}

function ReactToPenalty(float ActualShotY)
{
	local float DiveY;
	if (FRand() < 0.48) DiveY = ActualShotY;
	else DiveY = -ActualShotY;

	if (DiveY >= 0) StartDive(vect(0, 1, 0), 460.0, 0.55);
	else StartDive(vect(0, -1, 0), 460.0, 0.55);
}

function ThinkGoalkeeper(float dt)
{
	local float AD, OwnGoalX, DistBall, BallSpeed, TimeToGoal, PredY, TargetX, TargetY, SaveChance;
	local vector TargetPos, PassTarget, ToBall, DiveDir;
	local SoccerBot BestMate, Mate;
	local int i;
	local float BestScore, Score;

	AD = AttackDir();
	OwnGoalX = -AD * 1800.0;
	if (SGame.MatchPhase == 10)
	{
		OwnGoalX = -1800.0;
		AD = 1.0;
	}

	if (SaveCooldown > 0.0)
		SaveCooldown = FMax(0.0, SaveCooldown - dt);

	if (Ball.Holder == Self)
	{
		if (Ball.HoldTime < 0.42)
		{
			SteerToward(vect(1, 0, 0) * (-AD * 1650.0) + vect(0, 1, 0) * FClamp(Location.Y, -180.0, 180.0) + vect(0, 0, 42),
				160.0, vect(0, 0, 42), dt);
			return;
		}
		BestScore = -9999.0;
		BestMate = None;
		for (i = 0; i < SGame.SoccerBotCount; i++)
		{
			Mate = SGame.AllBots[i];
			if (Mate == None || Mate == Self || Mate.bEliminated || Mate.TeamNum != TeamNum)
				continue;
			Score = NearestOpponentDist(Mate.Location) * 1.4 + (Mate.Location.X * AD) * 0.35 + FRand() * 120.0;
			if (Score > BestScore)
			{
				BestScore = Score;
				BestMate = Mate;
			}
		}
		if (BestMate != None && FRand() < 0.72)
		{
			PassTarget = BestMate.Location + BestMate.Velocity * 0.32;
			Ball.KickBall(Self, PassTarget - Location, FClamp(VSize(PassTarget - Location) * 1.05, 760.0, 1180.0), 160.0 + FRand() * 140.0, false);
		}
		else
		{
			Ball.KickBall(Self, vect(1, 0, 0) * AD + vect(0, 1, 0) * ((FRand() - 0.5) * 0.65), 1180.0 + FRand() * 160.0, 340.0 + FRand() * 80.0, false);
		}
		KickFreezeTimer = 0.25;
		return;
	}

	DistBall = VSize((Ball.Location - Location) * vect(1, 1, 0));
	BallSpeed = VSize(Ball.BallVel * vect(1, 1, 0));

	if (Ball.Holder == None && (Ball.BallVel.X * (-AD)) > 240.0 && Abs(Ball.Location.X - OwnGoalX) < 1180.0)
	{
		TimeToGoal = Abs(Ball.Location.X - (OwnGoalX + AD * 72.0)) / FMax(120.0, Abs(Ball.BallVel.X));
		PredY = FClamp(Ball.Location.Y + Ball.BallVel.Y * TimeToGoal, -205.0, 205.0);
		TargetPos = vect(1, 0, 0) * (OwnGoalX + AD * 72.0) + vect(0, 1, 0) * PredY + vect(0, 0, 42);
		SteerToward(TargetPos, 435.0, Ball.Location, dt);

		if (SaveCooldown <= 0.0 && DistBall < 126.0 && Ball.Location.Z < 152.0)
		{
			SaveChance = FClamp(0.92 - (BallSpeed - 820.0) * 0.00038 - (Ball.Location.Z * 0.0015), 0.45, 0.92);
			if (SGame.MatchPhase == 7 || SGame.MatchPhase == 10)
				SaveChance = 0.36;

			if (FRand() < SaveChance)
			{
				DiveDir = vect(0, 1, 0) * (Ball.Location.Y - Location.Y);
				if (VSize(DiveDir) < 5.0) DiveDir = vect(0, 1, 0);
				StartDive(DiveDir, 410.0, 0.36);
				SaveCooldown = 0.58;
				if (BallSpeed > 920.0 && FRand() < 0.52)
				{
					if (FRand() < 0.55)
					{
						if (FRand() < 0.5)
							Ball.KickBall(Self, vect(1, 0, 0) * (-AD * 0.45) + vect(0, 1, 0) * (-1.4), 680.0 + FRand() * 200.0, 180.0, false);
						else
							Ball.KickBall(Self, vect(1, 0, 0) * (-AD * 0.45) + vect(0, 1, 0) * 1.4, 680.0 + FRand() * 200.0, 180.0, false);
					}
					else
						Ball.KickBall(Self, vect(1, 0, 0) * (AD * 0.55) + vect(0, 1, 0) * ((FRand() - 0.5) * 1.9), 580.0 + FRand() * 240.0, 170.0, false);
				}
				else
				{
					Ball.ClaimBall(Self, false);
				}
				SGame.OnGoalkeeperSave(Self);
				return;
			}
			else
			{
				SaveCooldown = 0.52;
			}
		}
		return;
	}

	if (SGame.MatchPhase == 2 && Ball.Holder == None && Abs(Ball.Location.X - OwnGoalX) < 420.0 && Abs(Ball.Location.Y) < 460.0 && Ball.Location.Z < 85.0)
	{
		SteerToward(Ball.Location, 405.0, Ball.Location, dt);
		if (DistBall < 54.0 && Ball.KickCooldown <= 0.0)
			Ball.ClaimBall(Self, false);
		return;
	}

	TargetX = OwnGoalX + AD * FClamp(85.0 + (1800.0 - Abs(Ball.Location.X - OwnGoalX)) * 0.06, 80.0, 210.0);
	TargetY = FClamp(Ball.Location.Y * 0.28, -175.0, 175.0);
	TargetPos = vect(1, 0, 0) * TargetX + vect(0, 1, 0) * TargetY + vect(0, 0, 42);
	SteerToward(TargetPos, 365.0, Ball.Location, dt);

	ToBall = Ball.Location - Location;
	if (SGame.MatchPhase == 2 && Ball.Holder == None && Ball.KickCooldown <= 0.0 && VSize(ToBall * vect(1, 1, 0)) < 50.0 && Ball.Location.Z < 75.0)
		Ball.ClaimBall(Self, false);
}

function ThinkBallCarrier(float dt)
{
	local float AD, EnemyGoalX, DistToGoal, PressureDist, BestPassScore, Score, MateDist, OpenDist, Progress;
	local float ShotY, ShotPower, ShotLoft, PassSpd, CrossY, Curve;
	local vector GoalPos, AimPos, DribbleTarget, AvoidVec, Diff, PassLead;
	local SoccerBot Mate, BestMate, EnemyGK, Other;
	local int i;

	AD = AttackDir();
	EnemyGoalX = AD * 1800.0;
	GoalPos = vect(1, 0, 0) * EnemyGoalX;
	DistToGoal = VSize((GoalPos - Location) * vect(1, 1, 0));
	PressureDist = NearestOpponentDist(Location);

	DecisionTimer -= dt;
	if (DecisionTimer <= 0.0 && Ball.HoldTime > 0.22)
	{
		DecisionTimer = 0.15 + FRand() * 0.10;

		// 1. SHOOT CHECK (UDamage unleashes a 175 KM/H purple plasma rocket!!)
		if (DistToGoal < 720.0 && (Location.X * AD) > 960.0 && Abs(Location.Y) < 600.0)
		{
			EnemyGK = SGame.GetTeamGK(1 - TeamNum);
			if (EnemyGK != None && EnemyGK.Location.Y > 15.0)
				ShotY = -145.0 + (FRand() - 0.5) * 145.0;
			else if (EnemyGK != None && EnemyGK.Location.Y < -15.0)
				ShotY = 145.0 + (FRand() - 0.5) * 145.0;
			else if (FRand() < 0.5)
				ShotY = 145.0 + (FRand() - 0.5) * 140.0;
			else
				ShotY = -145.0 + (FRand() - 0.5) * 140.0;

			ShotY += (FRand() - 0.5) * (DistToGoal * 0.60);
			if (PressureDist < 205.0)
				ShotY += (FRand() - 0.5) * 280.0;

			if (DistToGoal < 380.0 || (PressureDist < 160.0 && FRand() < 0.30) || FRand() < 0.20 || UDamageTimer > 0.0)
			{
				AimPos = vect(1, 0, 0) * EnemyGoalX + vect(0, 1, 0) * ShotY;
				ShotPower = FClamp(950.0 + DistToGoal * 0.42 + FRand() * 260.0, 960.0, 1440.0);
				if (UDamageTimer > 0.0)
				{
					// UDAMAGE PLASMA ROCKET!!
					ShotPower = 1980.0;
					SGame.SpawnShockBeamFX(Location + vect(0, 0, 16), Ball.Location, true);
					PlaySound(Sound'Botpack.AmpFire', SLOT_Misc, 2.5, false, 3600);
				}
				ShotLoft = 65.0 + FRand() * 310.0;
				Curve = (FRand() - 0.5) * 170.0;
				Ball.KickBall(Self, AimPos - Location, ShotPower, ShotLoft, true, false, Curve);
				SGame.OnShotTaken(Self);
				KickFreezeTimer = 0.28;
				return;
			}
		}

		// 2. CROSS CHECK
		if ((Location.X * AD) > 1140.0 && Abs(Location.Y) > 610.0 && Ball.HoldTime > 0.32)
		{
			CrossY = (FRand() - 0.5) * 320.0;
			AimPos = vect(1, 0, 0) * (AD * (1470.0 + FRand() * 140.0)) + vect(0, 1, 0) * CrossY;
			Curve = -FClamp(Location.Y, -1.0, 1.0) * AD * 140.0;
			Ball.KickBall(Self, AimPos - Location, 860.0 + FRand() * 180.0, 275.0 + FRand() * 90.0, false, true, Curve);
			KickFreezeTimer = 0.24;
			return;
		}

		// 3. PASS / THROUGH-BALL CHECK
		BestPassScore = -9999.0;
		BestMate = None;
		for (i = 0; i < SGame.SoccerBotCount; i++)
		{
			Mate = SGame.AllBots[i];
			if (Mate == None || Mate == Self || Mate.bEliminated || Mate.TeamNum != TeamNum || Mate.RoleIndex == 0)
				continue;
			MateDist = VSize((Mate.Location - Location) * vect(1, 1, 0));
			if (MateDist < 230.0 || MateDist > 1360.0)
				continue;
			Progress = (Mate.Location.X - Location.X) * AD;
			OpenDist = FMin(NearestOpponentDist(Mate.Location), 420.0);

			Score = Progress * 0.74 + OpenDist * 1.15 - Abs(MateDist - 640.0) * 0.22 + FRand() * 135.0;
			if (IsPassLaneBlocked(Location, Mate.Location))
				Score -= 420.0;

			if (Score > BestPassScore)
			{
				BestPassScore = Score;
				BestMate = Mate;
			}
		}

		if (BestMate != None)
		{
			if ((PressureDist < 195.0 && BestPassScore > 120.0) || (Ball.HoldTime > 0.62 && BestPassScore > 250.0) || (Ball.HoldTime > 1.40 && BestPassScore > 40.0))
			{
				PassLead = BestMate.Location + BestMate.Velocity * 0.30 + vect(1, 0, 0) * (AD * 65.0);
				PassLead.X = FClamp(PassLead.X, -1720.0, 1720.0);
				PassLead.Y = FClamp(PassLead.Y, -1080.0, 1080.0);
				PassSpd = FClamp(VSize((PassLead - Location) * vect(1, 1, 0)) * 1.18 + 260.0, 680.0, 1180.0);
				if (VSize(PassLead - Location) > 880.0) ShotLoft = 180.0 + FRand() * 90.0;
				else ShotLoft = 28.0 + FRand() * 35.0;

				Ball.KickBall(Self, PassLead - Location, PassSpd, ShotLoft, false, false, 0.0);
				KickFreezeTimer = 0.22;
				return;
			}
		}

		if ((Location.X * AD) < -1150.0 && PressureDist < 170.0)
		{
			Ball.KickBall(Self, vect(1, 0, 0) * (AD * 0.7) + vect(0, 1, 0) * ((FRand() - 0.5) * 1.8), 1150.0, 290.0, false, false, 0.0);
			KickFreezeTimer = 0.25;
			return;
		}
	}

	AvoidVec = vect(0, 0, 0);
	for (i = 0; i < SGame.SoccerBotCount; i++)
	{
		Other = SGame.AllBots[i];
		if (Other == None || Other.bEliminated || Other.TeamNum == TeamNum)
			continue;
		Diff = Location - Other.Location;
		Diff.Z = 0.0;
		if (VSize(Diff) < 220.0 && VSize(Diff) > 1.0)
			AvoidVec += Normal(Diff) * (220.0 - VSize(Diff)) * 1.6;
	}

	DribbleTarget = vect(1, 0, 0) * (Location.X + AD * 360.0) + vect(0, 1, 0) * (Location.Y * 0.82) + AvoidVec;
	DribbleTarget.X = FClamp(DribbleTarget.X, -1720.0, 1720.0);
	DribbleTarget.Y = FClamp(DribbleTarget.Y, -1060.0, 1060.0);
	SteerToward(DribbleTarget, GroundSpeed * 0.88, DribbleTarget, dt);
}

function ThinkOffBall(float dt)
{
	local float DistBall, AD, Roll, MaxHeadZ;
	local vector TargetPos, InterceptPos, AimPos;
	local bool bTeammateHasBall;

	AD = AttackDir();
	DistBall = VSize((Ball.Location - Location) * vect(1, 1, 0));
	bTeammateHasBall = (Ball.Holder != None && Ball.Holder.TeamNum == TeamNum);

	// 1. Aerial HEADER contest (Jump Boots reaches sky-high crosses up to Z=215!!)
	MaxHeadZ = 145.0;
	if (JumpBootsTimer > 0.0) MaxHeadZ = 215.0;
	if (KickFreezeTimer <= 0.0 && Ball.Holder == None && Ball.KickCooldown <= 0.0 && DistBall < 80.0 && Ball.Location.Z >= 62.0 && Ball.Location.Z <= MaxHeadZ)
	{
		StartJump(245.0);
		KickFreezeTimer = 0.30;
		if ((Location.X * AD) > 1100.0 && Abs(Location.Y) < 520.0)
		{
			AimPos = vect(1, 0, 0) * (AD * 1800.0) + vect(0, 1, 0) * ((FRand() - 0.5) * 380.0);
			Ball.KickBall(Self, AimPos - Location, 1020.0 + FRand() * 240.0, 90.0 + FRand() * 140.0, true, false, 0.0);
			Ball.bWasHeaderShot = true;
			SGame.OnShotTaken(Self);
			SGame.LogEvent("HEADER_SHOT|team=" $ TeamNum $ "|player=" $ DisplayName);
		}
		else
		{
			Ball.KickBall(Self, vect(1, 0, 0) * AD + vect(0, 1, 0) * ((FRand() - 0.5) * 1.1), 880.0 + FRand() * 180.0, 220.0, false, false, 0.0);
		}
		return;
	}

	// 1b. Defender SHOT BLOCK / DEFLECTION
	if (KickFreezeTimer <= 0.0 && Ball.Holder == None && Ball.bIsShot && Ball.LastTouchTeam != TeamNum && DistBall < 66.0 && Ball.Location.Z < 95.0)
	{
		if (FRand() < 0.55)
		{
			KickFreezeTimer = 0.35;
			if (HasAnim('DodgeL')) PlayAnim('DodgeL', 1.2, 0.05);
			Ball.KickBall(Self, vect(1, 0, 0) * (-AD * 0.4 + (FRand() - 0.5) * 0.8) + vect(0, 1, 0) * ((FRand() - 0.5) * 2.2), 620.0 + FRand() * 240.0, 150.0 + FRand() * 120.0, false, false, 0.0);
			return;
		}
	}

	// 2. Ground ball pickup or Tackle / Foul contest
	if (KickFreezeTimer <= 0.0 && DistBall < 58.0 && Ball.Location.Z < 76.0)
	{
		if (Ball.Holder == None && Ball.KickCooldown <= 0.0)
		{
			Ball.ClaimBall(Self, false);
			return;
		}
		else if (Ball.Holder != None && Ball.Holder.TeamNum != TeamNum && Ball.TackleCooldown <= 0.0)
		{
			Roll = FRand();
			if (Roll < 0.38)
			{
				if (Abs(Location.Y) > 960.0 && FRand() < 0.35)
					Ball.KickBall(Self, vect(0, 1, 0) * FClamp(Location.Y, -1.0, 1.0) + vect(1, 0, 0) * ((FRand() - 0.5) * 0.5), 620.0, 120.0, false, false, 0.0);
				else
					Ball.ClaimBall(Self, true);
				if (HasAnim('DodgeR')) PlayAnim('DodgeR', 1.3, 0.05);
				return;
			}
			else if (Roll < 0.49)
			{
				Ball.TackleCooldown = 0.85;
				StartDive(Ball.Holder.Location - Location, 280.0, 0.30);
				SGame.OnFoulCommitted(Self, Ball.Holder);
				return;
			}
			else
			{
				Ball.TackleCooldown = 0.35;
			}
		}
	}

	// 3. Nearest 1-2 teammates press the ball (or veer slightly to grab a nearby UT99 powerup!)
	if (SGame.ActivePickup != None && VSize((SGame.ActivePickup.Location - Location) * vect(1, 1, 0)) < 320.0 && PressRank > 0)
	{
		SteerToward(SGame.ActivePickup.Location, GroundSpeed * 1.05, SGame.ActivePickup.Location, dt);
		return;
	}

	if (!bTeammateHasBall && (PressRank == 0 || (PressRank == 1 && DistBall < 520.0)))
	{
		InterceptPos = Ball.Location + Ball.BallVel * 0.22;
		InterceptPos.X = FClamp(InterceptPos.X, -1750.0, 1750.0);
		InterceptPos.Y = FClamp(InterceptPos.Y, -1100.0, 1100.0);
		if (PressRank == 0)
			SteerToward(InterceptPos, GroundSpeed * 1.07, Ball.Location, dt);
		else
			SteerToward(InterceptPos + vect(1, 0, 0) * (-AD * 140.0), GroundSpeed * 0.96, Ball.Location, dt);
		return;
	}

	// 4. Formation movement & attacking runs into space
	TargetPos = GetDynamicAnchor();
	if (bTeammateHasBall && BaseX > -0.15)
	{
		TargetPos.X = FClamp(TargetPos.X + AD * 195.0, -1680.0, 1680.0);
		TargetPos.Y = FClamp(TargetPos.Y + Sin(Level.TimeSeconds * 1.1 + RoleIndex * 1.7) * 140.0, -1040.0, 1040.0);
	}
	SteerToward(TargetPos, GroundSpeed * 0.94, Ball.Location, dt);
}

function ThinkSoccer(float dt)
{
	if (bEliminated || Ball == None || SGame == None)
		return;

	UpdateJumpAndDive(dt);

	if (KickFreezeTimer > 0.0)
		KickFreezeTimer = FMax(0.0, KickFreezeTimer - dt);

	// Goal celebration / Scorer fleeing GK's Shock Combo / GK turning & clearing LOS!
	if (SGame.MatchPhase == 3)
	{
		ThinkGoalCelebration(dt);
		return;
	}

	if (SGame.MatchPhase == 7 || SGame.MatchPhase == 10)
	{
		if (RoleIndex == 0 && (SGame.MatchPhase == 7 || TeamNum != SGame.ShootoutKickerTeam))
			ThinkGoalkeeper(dt);
		return;
	}

	if (SGame.MatchPhase != 2)
	{
		if (!bIsCelebrating)
		{
			Velocity = vect(0, 0, 0);
			Acceleration = vect(0, 0, 0);
			PlayIdlePose();
		}
		return;
	}

	if (RoleIndex == 0)
	{
		ThinkGoalkeeper(dt);
		return;
	}

	// Opportunistic ASMD Shock Rifle combat while playing football!
	ThinkShockCombat(dt);
	if (bEliminated)
		return;

	if (Ball.Holder == Self)
		ThinkBallCarrier(dt);
	else
		ThinkOffBall(dt);
}

function ThinkGoalCelebration(float dt)
{
	local vector Aim, Perp, LaneAB, LaneAP, Closest, StepPos;
	local float LenSq, T, LaneDist;
	local rotator R;
	local SoccerBot GK, Tgt;

	if (bWonGoal && bIsCelebrating)
	{
		if (bFleeingXan)
		{
			// Scorer sprints & weaves trying to escape the GK's revenge Shock Combo!
			SteerToward(CelebTarget, GroundSpeed * 1.12, CelebTarget, dt);
		}
		else if (VSize((CelebTarget - Location) * vect(1, 1, 0)) > 48.0)
			SteerToward(CelebTarget, GroundSpeed * 0.95, CelebTarget, dt);
		else if (HasAnim('Victory1') && AnimSequence != 'Victory1')
			LoopAnim('Victory1', 1.05, 0.1);
		return;
	}

	GK = SGame.GoalieRevengeGK;
	Tgt = SGame.GoalieRevengeTarget;

	// Conceding Goalkeeper: ACTIVELY TURN toward the fleeing scorer and sidestep into clear LOS!
	if (Self == GK && Tgt != None && !Tgt.bEliminated)
	{
		Aim = (Tgt.Location - Location) * vect(1, 1, 0);
		if (VSize(Aim) > 4.0)
		{
			R = rotator(Aim);
			R.Pitch = 0;
			R.Roll = 0;
			SetRotation(R);
			ViewRotation = R;
			DesiredRotation = R;
		}
		// If any teammate is obstructing the firing lane, sidestep cleanly into an open shot!
		if (SGame.IsRevengeLaneBlocked(Self, Tgt))
		{
			Perp = Normal(vect(1, 0, 0) * (-Aim.Y) + vect(0, 1, 0) * Aim.X);
			StepPos = Location + Perp * 180.0;
			SteerToward(StepPos, GroundSpeed * 1.05, Tgt.Location, dt);
			// Keep aiming dead-on at the scorer while strafing!
			if (VSize(Aim) > 4.0)
			{
				SetRotation(R);
				ViewRotation = R;
				DesiredRotation = R;
			}
		}
		else
		{
			Velocity = vect(0, 0, 0);
			if (HasAnim('StillLgFr') && AnimSequence != 'StillLgFr')
				LoopAnim('StillLgFr', 0.8, 0.1);
		}
		return;
	}

	// Conceding teammates: step aside from the GK -> Scorer firing corridor so GK NEVER shoots through them!
	if (GK != None && Tgt != None && !Tgt.bEliminated && TeamNum == GK.TeamNum)
	{
		LaneAB = (Tgt.Location - GK.Location) * vect(1, 1, 0);
		LenSq = LaneAB dot LaneAB;
		if (LenSq > 100.0)
		{
			LaneAP = (Location - GK.Location) * vect(1, 1, 0);
			T = FClamp((LaneAP dot LaneAB) / LenSq, 0.0, 1.0);
			if (T > 0.02 && T < 0.98)
			{
				Closest = GK.Location + LaneAB * T;
				LaneDist = VSize((Location - Closest) * vect(1, 1, 0));
				if (LaneDist < 120.0)
				{
					Perp = (Location - Closest) * vect(1, 1, 0);
					if (VSize(Perp) < 4.0)
						Perp = vect(1, 0, 0) * (-LaneAB.Y) + vect(0, 1, 0) * LaneAB.X;
					StepPos = Location + Normal(Perp) * 200.0;
					SteerToward(StepPos, GroundSpeed * 1.15, Tgt.Location, dt);
					return;
				}
			}
		}
	}

	Velocity = vect(0, 0, 0);
	if (AnimSequence != IdleAnim && HasAnim(IdleAnim))
		LoopAnim(IdleAnim, IdleRate, 0.2);
}

auto state SoccerPlay
{
	ignores SeePlayer, HearNoise, Bump, HitWall, EnemyNotVisible, TakeDamage, HeadZoneChange, Trigger, Falling;

	function BeginState()
	{
		SetPhysics(PHYS_None);
		bCollideWorld = false;
		Enemy = None;
		PlayIdlePose();
	}

Begin:
	Sleep(10.0);
	goto 'Begin';
}

defaultproperties
{
	GroundSpeed=390.0
	AccelRate=2400.0
	bCanJump=True
	bAutoActivate=False
	Health=9999
}
