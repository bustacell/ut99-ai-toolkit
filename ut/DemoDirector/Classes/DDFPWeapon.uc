//=============================================================================
// DDFPWeapon - a bot's weapon drawn in FIRST person, the way UT draws a player's own gun (Inventory.CalcDrawOffset,
// UT 436 method, right hand). Demos only carry other pawns' third-person weapons, so DDMindView (ddmv fpweapon) keeps
// one of these in front of the eye camera (ddcam mode=eye), switches its mesh with the bot's weapon class and plays
// the weapon's own Fire animation whenever the replicated FlashCount changes.
//=============================================================================
class DDFPWeapon extends Actor;

var class<Weapon> Cls;
var byte LastFlash;
var float FireTime;

function SetFrom(Weapon W)
{
	local int i;
	if (W.Class == Cls)
		return;
	Cls = W.Class;
	Mesh = W.default.PlayerViewMesh;
	DrawScale = W.default.PlayerViewScale;
	Skin = W.default.Skin;
	Texture = W.default.Texture;
	for (i = 0; i < 8; i++)
		MultiSkins[i] = W.default.MultiSkins[i];
	LastFlash = W.FlashCount;
	if (HasAnim('Still'))
		PlayAnim('Still', 1.0, 0.0);
}

// UT 436: DrawOffset = (0.9 / FOV * PlayerViewOffset * 100) >> ViewRotation, right hand mirrors Y
function Place(vector Eye, rotator R, float FOV, Weapon W)
{
	local vector Off;
	Off = W.default.PlayerViewOffset;
	Off.Y = -Off.Y;
	Off *= 100;
	SetLocation(Eye + ((0.9 / FOV * Off) >> R));
	SetRotation(R);
	if (W.FlashCount != LastFlash)
	{
		LastFlash = W.FlashCount;
		FireTime = Level.TimeSeconds;
		// weapons name their fire animation differently (minigun: Shoot1, most: Fire)
		if (HasAnim('Fire')) PlayAnim('Fire', 1.0, 0.02);
		else if (HasAnim('Shoot1')) PlayAnim('Shoot1', 1.6, 0.02);
		else if (HasAnim('Shoot')) PlayAnim('Shoot', 1.0, 0.02);
	}
	else if (!IsAnimating() && HasAnim('Still'))
		PlayAnim('Still', 1.0, 0.05);
}

// the muzzle flash sprite exactly like Weapon.RenderOverlays (UT 436 method, right hand), shortly after each shot
function DrawFlash(Canvas C, Weapon W)
{
	local float S;
	if (Level.TimeSeconds - FireTime > 0.05 || W.default.MFTexture == None || !W.default.bDrawMuzzleFlash)
		return;
	S = W.default.MuzzleScale * C.ClipX / 640.0;
	C.Style = 3;
	C.DrawColor.R = 255; C.DrawColor.G = 255; C.DrawColor.B = 255;
	C.SetPos(C.ClipX / 2 - 0.5 * S * W.default.FlashS + C.ClipX * (-1 * W.default.FireOffset.Y * W.default.FlashO),
		C.ClipY / 2 - 0.5 * S * W.default.FlashS + C.ClipY * W.default.FlashY);
	C.DrawIcon(W.default.MFTexture, S);
	C.Style = 1;
}

defaultproperties
{
	DrawType=DT_Mesh
	Style=STY_Normal
	bHidden=True
	bUnlit=False
	AmbientGlow=24
	RemoteRole=ROLE_None
	bCollideActors=False
	bCollideWorld=False
	Physics=PHYS_None
}
