//=============================================================================
// SoccerPickup - Floating glowing UT99 powerup spawning on the pitch!
//   0 = Shield Belt (Golden +150 armor — survives Xan's Goalie Shock Combo!!)
//   1 = UDamage     (Glowing purple amp — 2x Shock Rifle + 175 KM/H purple shots!)
//   2 = Jump Boots  (Sky-high leaping headers & aerial shock shots!)
//=============================================================================
class SoccerPickup extends Actor;

var SoccerGame SGame;
var int PickupType;   // 0=ShieldBelt, 1=UDamage, 2=JumpBoots
var float BaseZ;
var float Age;

function InitPickup(SoccerGame G, int InType, vector Pos)
{
	local Mesh M;

	SGame = G;
	PickupType = InType;
	BaseZ = 34.0;
	Age = 0.0;
	Pos.Z = BaseZ;
	SetLocation(Pos);

	if (PickupType == 0)
	{
		M = Mesh(DynamicLoadObject("Botpack.ShieldBeltMeshM", class'Mesh'));
		LightHue = 38;       // Golden glow!
		LightSaturation = 65;
		DrawScale = 1.55;
	}
	else if (PickupType == 1)
	{
		M = Mesh(DynamicLoadObject("Botpack.UDamage", class'Mesh'));
		LightHue = 198;      // Electric purple glow!
		LightSaturation = 55;
		DrawScale = 1.65;
	}
	else
	{
		M = Mesh(DynamicLoadObject("Botpack.jboot", class'Mesh'));
		LightHue = 140;      // Cyan glow!
		LightSaturation = 70;
		DrawScale = 1.60;
	}
	if (M != None)
		Mesh = M;
}

function Tick(float DeltaTime)
{
	local float dt, Dist;
	local rotator R;
	local int i;
	local SoccerBot B;

	dt = FMin(DeltaTime, 0.05);
	Age += dt;

	// Bob and spin like classic UT99 pickups!
	SetLocation(vect(1, 0, 0) * Location.X + vect(0, 1, 0) * Location.Y + vect(0, 0, 1) * (BaseZ + Sin(Age * 4.0) * 8.0));
	R = Rotation;
	R.Yaw = (R.Yaw + int(24000.0 * dt)) & 65535;
	SetRotation(R);

	if (SGame == None || SGame.MatchPhase != 2)
		return;

	// Check pickup by any live outfielder
	for (i = 0; i < SGame.SoccerBotCount; i++)
	{
		B = SGame.AllBots[i];
		if (B == None || B.bEliminated || B.bIsInvincibleGK)
			continue;
		Dist = VSize((B.Location - Location) * vect(1, 1, 0));
		if (Dist < 68.0)
		{
			B.ApplyPowerup(PickupType);
			SGame.OnPickupCollected(B, PickupType);
			Destroy();
			return;
		}
	}

	// Expire uncollected pickup after 28s
	if (Age > 28.0)
		Destroy();
}

defaultproperties
{
	DrawType=DT_Mesh
	Style=STY_Normal
	bUnlit=False
	AmbientGlow=96
	ScaleGlow=1.35
	LightType=LT_Steady
	LightBrightness=190
	LightRadius=9
	bCollideActors=False
	bCollideWorld=False
	bBlockActors=False
	bBlockPlayers=False
	bAlwaysRelevant=True
	Physics=PHYS_None
}
