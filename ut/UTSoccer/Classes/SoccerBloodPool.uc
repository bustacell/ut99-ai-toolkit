//=============================================================================
// SoccerBloodPool - Persistent STY_Masked crimson blood splatter left on
// the mowed pitch grass for the entire match!
//=============================================================================
class SoccerBloodPool extends Actor;

#exec MESH IMPORT MESH=BloodPoolM ANIVFILE=MODELS\ballshadow_a.3d DATAFILE=MODELS\ballshadow_d.3d X=0 Y=0 Z=0
#exec MESH ORIGIN MESH=BloodPoolM X=0 Y=0 Z=0
#exec MESH SEQUENCE MESH=BloodPoolM SEQ=All STARTFRAME=0 NUMFRAMES=1
#exec TEXTURE IMPORT NAME=BloodPoolTex FILE=TEXTURES\bloodpool.bmp GROUP=Skins FLAGS=2
#exec MESHMAP NEW MESHMAP=BloodPoolM MESH=BloodPoolM
#exec MESHMAP SCALE MESHMAP=BloodPoolM X=0.042 Y=0.042 Z=0.064
#exec MESHMAP SETTEXTURE MESHMAP=BloodPoolM NUM=1 TEXTURE=BloodPoolTex

var float SpawnTime;

function InitPool(vector Pos, float Sc)
{
	local rotator R;

	SpawnTime = Level.TimeSeconds;
	Pos.Z = 1.6 + FRand() * 0.4;
	SetLocation(Pos);
	R.Yaw = Rand(65536);
	R.Pitch = 0;
	R.Roll = 0;
	SetRotation(R);
	DrawScale = Sc;
}

defaultproperties
{
	DrawType=DT_Mesh
	Mesh=Mesh'UTSoccer.BloodPoolM'
	Texture=Texture'UTSoccer.BloodPoolTex'
	Skin=Texture'UTSoccer.BloodPoolTex'
	MultiSkins(0)=Texture'UTSoccer.BloodPoolTex'
	MultiSkins(1)=Texture'UTSoccer.BloodPoolTex'
	Style=STY_Masked
	bUnlit=True
	bCollideActors=False
	bCollideWorld=False
	bBlockActors=False
	bBlockPlayers=False
	bAlwaysRelevant=True
	Physics=PHYS_None
	LifeSpan=0.0
}
