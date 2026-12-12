//=============================================================================
// SoccerBallShadow - STY_Modulated soft ground shadow disc tracking the ball
// at Z = 2.0 so aerial height reads clearly from the TV broadcast gantry.
//=============================================================================
class SoccerBallShadow extends Actor;

#exec MESH IMPORT MESH=BallShadowM ANIVFILE=MODELS\ballshadow_a.3d DATAFILE=MODELS\ballshadow_d.3d X=0 Y=0 Z=0
#exec MESH ORIGIN MESH=BallShadowM X=0 Y=0 Z=0
#exec MESH SEQUENCE MESH=BallShadowM SEQ=All STARTFRAME=0 NUMFRAMES=1
#exec TEXTURE IMPORT NAME=BallShadowTex FILE=TEXTURES\ballshadow.bmp GROUP=Skins
#exec MESHMAP NEW MESHMAP=BallShadowM MESH=BallShadowM
#exec MESHMAP SCALE MESHMAP=BallShadowM X=0.032 Y=0.032 Z=0.064
#exec MESHMAP SETTEXTURE MESHMAP=BallShadowM NUM=1 TEXTURE=BallShadowTex

function UpdateFromBall(vector BallLoc)
{
	local float H, Sc;

	SetLocation(vect(1, 0, 0) * BallLoc.X + vect(0, 1, 0) * BallLoc.Y + vect(0, 0, 2.0));
	H = FMax(0.0, BallLoc.Z - 18.0);
	// Shrink gently as the ball flies higher
	Sc = FClamp(1.0 - H * 0.0022, 0.45, 1.0);
	DrawScale = Sc;
}

defaultproperties
{
	DrawType=DT_Mesh
	Mesh=Mesh'UTSoccer.BallShadowM'
	Texture=Texture'UTSoccer.BallShadowTex'
	Skin=Texture'UTSoccer.BallShadowTex'
	Style=STY_Modulated
	bUnlit=True
	bCollideActors=False
	bCollideWorld=False
	bBlockActors=False
	bBlockPlayers=False
	bAlwaysRelevant=True
	Physics=PHYS_None
}
