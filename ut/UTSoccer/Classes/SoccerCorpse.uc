//=============================================================================
// SoccerCorpse - Persistent fallen footballer corpse OR flying/resting gib
// piece that stays on the pitch grass for the entire match!
//=============================================================================
class SoccerCorpse extends Actor;

var bool bIsGib;
var bool bResting;
var vector GibVel;
var rotator GibSpin;
var float DropTrailTimer;
var int Bounces;
var float SpawnTime;

function InitBody(SoccerBot DeadBot, vector HitDir)
{
	local int i, Pick;
	local rotator R;
	local name DAnim;

	SpawnTime = Level.TimeSeconds;
	bIsGib = false;
	bResting = true;
	Mesh = DeadBot.Mesh;
	DrawScale = DeadBot.DrawScale;
	for (i = 0; i < 4; i++)
		MultiSkins[i] = DeadBot.MultiSkins[i];

	SetLocation(vect(1, 0, 0) * DeadBot.Location.X + vect(0, 1, 0) * DeadBot.Location.Y + vect(0, 0, 14));
	if (VSize(HitDir) > 1.0)
		R = rotator(HitDir);
	else
		R = DeadBot.Rotation;
	R.Pitch = 0;
	R.Roll = 0;
	SetRotation(R);

	Pick = Rand(4);
	if (Pick == 0 && HasAnim('Dead1')) DAnim = 'Dead1';
	else if (Pick == 1 && HasAnim('Dead2')) DAnim = 'Dead2';
	else if (Pick == 2 && HasAnim('Dead3')) DAnim = 'Dead3';
	else if (HasAnim('Dead4')) DAnim = 'Dead4';
	else DAnim = 'Dead1';

	PlayAnim(DAnim, 1.4, 0.05);
}

function InitGib(vector StartPos, vector LaunchVel, int PieceIdx, SoccerBot SourceBot)
{
	local Mesh M;

	SpawnTime = Level.TimeSeconds;
	bIsGib = true;
	bResting = false;
	Bounces = 0;
	GibVel = LaunchVel;
	GibSpin.Pitch = (Rand(2) * 2 - 1) * (24000 + Rand(24000));
	GibSpin.Yaw   = (Rand(2) * 2 - 1) * (24000 + Rand(24000));
	GibSpin.Roll  = (Rand(2) * 2 - 1) * (24000 + Rand(24000));

	if (PieceIdx == 0)
		M = Mesh(DynamicLoadObject("Botpack.maletorsom", class'Mesh'));
	else if (PieceIdx == 1)
		M = Mesh(DynamicLoadObject("Botpack.headmalem", class'Mesh'));
	else if (PieceIdx == 2)
		M = Mesh(DynamicLoadObject("Botpack.malearmm", class'Mesh'));
	else
		M = Mesh(DynamicLoadObject("Botpack.chunk2M", class'Mesh'));

	if (M != None)
		Mesh = M;
	DrawScale = 0.85 + FRand() * 0.35;
	if (SourceBot != None && PieceIdx == 0)
		MultiSkins[0] = SourceBot.MultiSkins[0];
	SetLocation(StartPos);
}

function Tick(float DeltaTime)
{
	local float dt;
	local vector NextP;
	local rotator R;
	local SoccerBloodPool Pool;

	if (!bIsGib || bResting)
		return;

	dt = FMin(DeltaTime, 0.05);
	GibVel.Z -= 980.0 * dt;
	NextP = Location + GibVel * dt;
	NextP.X = FClamp(NextP.X, -1840.0, 1840.0);
	NextP.Y = FClamp(NextP.Y, -1180.0, 1180.0);

	if (NextP.Z <= 8.0)
	{
		NextP.Z = 8.0;
		Bounces++;
		// Leave a fresh crimson blood pool on each bounce!
		if (Bounces <= 2)
		{
			Pool = Spawn(class'UTSoccer.SoccerBloodPool', Owner, , NextP, rot(0, 0, 0));
			if (Pool != None)
				Pool.InitPool(NextP, 0.65 + FRand() * 0.55);
		}
		if (Bounces >= 2 || Abs(GibVel.Z) < 110.0)
		{
			GibVel = vect(0, 0, 0);
			bResting = true;
			SetLocation(NextP);
			return;
		}
		GibVel.Z = -GibVel.Z * 0.42;
		GibVel.X *= 0.55;
		GibVel.Y *= 0.55;
	}

	SetLocation(NextP);
	R = Rotation;
	R.Pitch = (R.Pitch + int(GibSpin.Pitch * dt)) & 65535;
	R.Yaw   = (R.Yaw   + int(GibSpin.Yaw   * dt)) & 65535;
	R.Roll  = (R.Roll  + int(GibSpin.Roll  * dt)) & 65535;
	SetRotation(R);
}

defaultproperties
{
	DrawType=DT_Mesh
	Style=STY_Normal
	bCollideActors=False
	bCollideWorld=False
	bBlockActors=False
	bBlockPlayers=False
	bAlwaysRelevant=True
	Physics=PHYS_None
	LifeSpan=0.0
}
