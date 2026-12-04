//=============================================================================
// DDGhost - a frozen, see-through copy of a player's model at a given spot. Used to show where a bot BELIEVES its
// enemy is (Bot.LastSeenPos, logged by the DDMind mutator) while the real one has moved on (docs/INSIDE-THE-MIND.md).
//
//   ddghost id=<PlayerID> p=x,y,z [yaw=<deg>] [glow=1.2] [fat=0] [slot=0..3] [shell=<texture>]   copies mesh, skins
//                                                    and the current animation frame of that player, frozen, translucent;
//                                                    shell= draws the model as a glowing shell instead (shield belt look)
//                                                    from= / until= demo times it shows (fading over fade= 0.25 s)
//   ddghost off                                      removes all ghosts
// The copy is taken when the command runs (the player must be alive and in the demo then). The spot is a pawn
// Location (the collision centre), as logged. Logs DD|GHOST.
//=============================================================================
class DDGhost extends Actor;

var DDConsole Con;
var int Slot;
var float FromT, UntilT, Glow0;   // from= / until= demo times (until <= 0: stays); fades in/out over Fade demo s
var float Fade;

event Tick(float DeltaTime)
{
	local float TD, A;

	if (Con == None || Con.Watcher == None)
		return;
	TD = Con.Watcher.DemoTime();
	A = 1;
	if (TD < FromT)
		A = 0;
	else if (Fade > 0 && TD < FromT + Fade)
		A = (TD - FromT) / Fade;
	if (UntilT > 0 && TD >= UntilT)
		A = FMax(0, 1 - (TD - UntilT) / FMax(Fade, 0.001));
	bHidden = A <= 0.01;
	ScaleGlow = Glow0 * A;
}

function vector ParseVec(string S)
{
	local vector V;
	local int i;
	i = InStr(S, ","); V.X = float(Left(S, i)); S = Mid(S, i + 1);
	i = InStr(S, ","); V.Y = float(Left(S, i)); V.Z = float(Mid(S, i + 1));
	return V;
}

function string Arg(string S, string Key)
{
	local int i, j;
	S = " " $ S $ " ";
	i = InStr(S, " " $ Key $ "=");
	if (i < 0)
		return "";
	S = Mid(S, i + Len(Key) + 2);
	j = InStr(S, " ");
	return Left(S, j);
}

function float FArg(string S, string Key, float Def)
{
	local string V;
	V = Arg(S, Key);
	if (V == "")
		return Def;
	return float(V);
}

function Pawn FindPawn(int Id)
{
	local Pawn P;
	if (Id < 0)
		return None;
	foreach AllActors(class'Pawn', P)
		if (P.PlayerReplicationInfo != None && P.PlayerReplicationInfo.PlayerID == Id && P.Health > 0
			&& !P.IsA('Spectator') && !P.IsA('DemoPlaybackSpec'))
			return P;
	return None;
}

// copy the look of pawn P, place the copy at Loc facing Yaw (deg; < -999 = P's own yaw)
// Shell = "" keeps the player's skins (a see-through copy); otherwise the name of a texture drawn as an environment
// map over the whole model, like UT's shield belt (UnrealShare.Belt_fx.ShieldBelt.N_Shield / BlueShield / RedShield)
function bool CopyFrom(Pawn P, vector Loc, float Yaw, float Glow, int Fat, optional string Shell)
{
	local int i;
	local rotator R;
	local Texture T;

	if (P == None || P.Mesh == None)
		return false;
	Mesh = P.Mesh;
	if (Shell != "")
		T = Texture(DynamicLoadObject(Shell, class'Texture'));
	if (T != None)
	{
		Skin = None;
		Texture = T;
		for (i = 0; i < 8; i++)
			MultiSkins[i] = None;
		bMeshEnviroMap = true;
	}
	else
	{
		Skin = P.Skin;
		Texture = P.Texture;
		for (i = 0; i < 8; i++)
			MultiSkins[i] = P.MultiSkins[i];
	}
	DrawScale = P.DrawScale;
	PrePivot = P.PrePivot;
	Fatness = Clamp(P.Fatness + Fat, 0, 255);
	AnimSequence = P.AnimSequence;
	AnimFrame = P.AnimFrame;
	AnimRate = 0;
	bAnimLoop = false;
	ScaleGlow = Glow;
	Glow0 = Glow;
	R = P.Rotation;
	R.Pitch = 0;
	R.Roll = 0;
	if (Yaw > -999)
		R.Yaw = int(Yaw * 65536.0 / 360.0);
	SetLocation(Loc);
	SetRotation(R);
	return true;
}

defaultproperties
{
	DrawType=DT_Mesh
	Style=STY_Translucent
	bUnlit=False
	ScaleGlow=1.2
	AmbientGlow=64
	Physics=PHYS_None
	bCollideActors=False
	bCollideWorld=False
	bBlockActors=False
	bBlockPlayers=False
	RemoteRole=ROLE_None
	bAlwaysRelevant=True
}
