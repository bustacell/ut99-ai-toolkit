// DDStageFigure - a placed figure: a player model without a mind, moved by DDStageConsole. Nothing collides with it.
class DDStageFigure extends Pawn;

function PostBeginPlay()
{
	SetCollision(false, false, false);
	bCollideWorld = false;
	SetPhysics(PHYS_None);
}
function TakeDamage(int Damage, Pawn InstigatedBy, Vector HitLocation, Vector Momentum, name DamageType) {}
function PlayTakeHit(float TweenTime, vector HitLoc, int Damage) {}

defaultproperties
{
	DrawType=DT_Mesh
	bCollideActors=False
	bCollideWorld=False
	bBlockActors=False
	bBlockPlayers=False
	bProjTarget=False
	bIsPlayer=False
	bStasis=False
	bGameRelevant=True
	RemoteRole=ROLE_None
	CollisionRadius=1
	CollisionHeight=1
}
