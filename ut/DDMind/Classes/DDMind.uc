//=============================================================================
// DDMind - server-side mutator that logs what every bot is "thinking".
// Add it to a live (offline) bot match: ?Mutator=DDMind.DDMind
// Lines go to UnrealTournament.log as "DDMind: MIND|<TAG>|t=<Level.TimeSeconds>|...":
//   BOT    once per bot: id, team, personality (skill, aggressiveness, ...); name is the LAST field
//   S      sample every Interval s: state, orders, enemy, attitude, relative strength, line of sight,
//          location, view rotation, destination, focal point, move target, last seen enemy position, weapon
//   STATE  state change (from -> to), polled every tick
//   ENEMY  enemy change
//   ORDERS orders change
//   VOICE  a new voice message (type + id), as the bot's own repeat filter sees it
//   GOAL   GoalString change (Epic's own debug text, rarely set)
//   COMBO  the bot's shock rifle entered its ComboMove state (a shock combo attempt)
//   KILL   killer and victim (to align the log with a demo recorded at the same time)
//   DMG    every hit on a pawn: attacker, victim, damage after the game's own scaling, damage type, victim health
//          before the hit, hit height (0 = feet, 1 = top of the collision cylinder). A sniper headshot is
//          type=Decapitated (the head comes off); a combo hit comes from the blast right after a BOOM line
//   BOOM   a shock combo really detonated (an ut_ComboRing appeared): instigator and location. COMBO above is only the
//          attempt; many attempts never detonate
// Ids are PlayerReplicationInfo.PlayerID ("p<n>"), other actors by object name.
// The mutator is hidden and not replicated, so a demo recorded alongside does not need it.
//=============================================================================
class DDMind extends Mutator;

var() float Interval;
var float Accum;

var Bot KBot[64];
var name KState[64];
var Pawn KEnemy[64];
var name KOrders[64];
var name KMsgType[64];
var int KMsgID[64];
var string KGoal[64];
var float KSkill[64];      // personality as last logged: the game sets it after the bot spawns, so BOT is logged again
var float KAggr[64];
var byte KTeam[64];
var byte KCombo[64];       // 1 = weapon was in ComboMove last tick (bool arrays are not allowed)

function PostBeginPlay()
{
	Super.PostBeginPlay();
	Level.Game.RegisterDamageMutator(self);
	Log("MIND|HELLO|t=" $ Level.TimeSeconds $ "|game=" $ Level.Game.Class $ "|map=" $ Level.GetURLMap(), 'DDMind');
}

function string V(vector A)
{
	return int(A.X) $ "," $ int(A.Y) $ "," $ int(A.Z);
}

function string AId(Actor A)
{
	if (A == None)
		return "-";
	if (Pawn(A) != None && Pawn(A).PlayerReplicationInfo != None)
		return "p" $ Pawn(A).PlayerReplicationInfo.PlayerID;
	return string(A.Name);
}

function string Pre(string Tag, Bot B)
{
	return "MIND|" $ Tag $ "|t=" $ Level.TimeSeconds $ "|id=" $ AId(B);
}

function int Slot(Bot B)
{
	local int i, Free;

	Free = -1;
	for (i = 0; i < 64; i++)
	{
		if (KBot[i] == B)
			return i;
		if (Free < 0 && KBot[i] == None)
			Free = i;
	}
	if (Free < 0)
		return -1;
	KBot[Free] = B;
	KState[Free] = '';
	KEnemy[Free] = None;
	KOrders[Free] = '';
	KMsgType[Free] = B.OldMessageType;
	KMsgID[Free] = B.OldMessageID;
	KGoal[Free] = B.GoalString;
	KCombo[Free] = 0;
	LogBot(B, Free);
	return Free;
}

// personality line; the last BOT line of a bot holds its final values
function LogBot(Bot B, int i)
{
	KSkill[i] = B.Skill;
	KAggr[i] = B.Aggressiveness;
	KTeam[i] = B.PlayerReplicationInfo.Team;
	Log(Pre("BOT", B) $ "|team=" $ B.PlayerReplicationInfo.Team $ "|skill=" $ B.Skill
		$ "|aggr=" $ B.Aggressiveness $ "|style=" $ B.CombatStyle $ "|acc=" $ B.Accuracy
		$ "|strafe=" $ B.StrafingAbility $ "|camp=" $ B.CampingRate $ "|jumpy=" $ B.bJumpy
		$ "|fav=" $ B.FavoriteWeapon $ "|class=" $ B.Class $ "|name=" $ B.PlayerReplicationInfo.PlayerName, 'DDMind');
}

function Sample(Bot B)
{
	local string S;
	local Pawn E;

	E = B.Enemy;
	S = Pre("S", B) $ "|st=" $ B.GetStateName() $ "|ord=" $ B.Orders $ "|oo=" $ AId(B.OrderObject)
		$ "|hp=" $ B.Health $ "|loc=" $ V(B.Location) $ "|rot=" $ (B.ViewRotation.Yaw & 65535) $ "," $ B.ViewRotation.Pitch
		$ "|dest=" $ V(B.Destination) $ "|face=" $ AId(B.FaceTarget) $ "|mt=" $ AId(B.MoveTarget);
	if (B.MoveTarget != None)
		S = S $ "@" $ V(B.MoveTarget.Location);
	S = S $ "|en=" $ AId(E);
	if (E != None)
	{
		S = S $ "|enloc=" $ V(E.Location) $ "|ls=" $ V(B.LastSeenPos) $ "|lst=" $ B.LastSeenTime
			$ "|los=" $ B.LineOfSightTo(E) $ "|att=" $ int(B.AttitudeTo(E)) $ "|rs=" $ B.RelativeStrength(E);
	}
	if (B.Weapon != None)
		S = S $ "|wp=" $ B.Weapon.Class.Name $ "|ws=" $ B.Weapon.GetStateName();
	Log(S, 'DDMind');
}

function Tick(float DeltaTime)
{
	local ut_ComboRing R;
	local Pawn P;
	local Bot B;
	local int i;
	local bool bSample, bCombo;
	local name N;

	foreach AllActors(class'ut_ComboRing', R)
		if (R.Tag != 'DDSeen')
		{
			R.Tag = 'DDSeen';
			Log("MIND|BOOM|t=" $ Level.TimeSeconds $ "|id=" $ AId(R.Instigator) $ "|loc=" $ V(R.Location), 'DDMind');
		}
	Accum += DeltaTime;
	if (Accum >= Interval)
	{
		bSample = true;
		Accum -= Interval;
		if (Accum > Interval)
			Accum = 0;
	}
	for (P = Level.PawnList; P != None; P = P.NextPawn)
	{
		B = Bot(P);
		if (B == None || B.PlayerReplicationInfo == None)
			continue;
		i = Slot(B);
		if (i < 0)
			continue;
		if (B.Skill != KSkill[i] || B.Aggressiveness != KAggr[i] || B.PlayerReplicationInfo.Team != KTeam[i])
			LogBot(B, i);
		N = B.GetStateName();
		if (N != KState[i])
		{
			Log(Pre("STATE", B) $ "|from=" $ KState[i] $ "|to=" $ N, 'DDMind');
			KState[i] = N;
		}
		if (B.Enemy != KEnemy[i])
		{
			Log(Pre("ENEMY", B) $ "|from=" $ AId(KEnemy[i]) $ "|to=" $ AId(B.Enemy), 'DDMind');
			KEnemy[i] = B.Enemy;
		}
		if (B.Orders != KOrders[i])
		{
			Log(Pre("ORDERS", B) $ "|from=" $ KOrders[i] $ "|to=" $ B.Orders $ "|oo=" $ AId(B.OrderObject), 'DDMind');
			KOrders[i] = B.Orders;
		}
		if (B.OldMessageType != KMsgType[i] || B.OldMessageID != KMsgID[i])
		{
			Log(Pre("VOICE", B) $ "|type=" $ B.OldMessageType $ "|msg=" $ B.OldMessageID, 'DDMind');
			KMsgType[i] = B.OldMessageType;
			KMsgID[i] = B.OldMessageID;
		}
		if (B.GoalString != KGoal[i])
		{
			Log(Pre("GOAL", B) $ "|" $ B.GoalString, 'DDMind');
			KGoal[i] = B.GoalString;
		}
		bCombo = B.Weapon != None && B.Weapon.IsInState('ComboMove');
		if (bCombo && KCombo[i] == 0)
			Log(Pre("COMBO", B) $ "|en=" $ AId(B.Enemy) $ "|skill=" $ B.Skill, 'DDMind');
		KCombo[i] = byte(bCombo);
		if (bSample)
			Sample(B);
	}
}

function MutatorTakeDamage(out int ActualDamage, Pawn Victim, Pawn InstigatedBy, out Vector HitLocation,
	out Vector Momentum, name DamageType)
{
	local float H;

	if (Victim != None && Victim.PlayerReplicationInfo != None)
	{
		H = 0.5 + 0.5 * (HitLocation.Z - Victim.Location.Z) / FMax(Victim.CollisionHeight, 1);
		Log("MIND|DMG|t=" $ Level.TimeSeconds $ "|by=" $ AId(InstigatedBy) $ "|to=" $ AId(Victim) $ "|dmg=" $ ActualDamage
			$ "|type=" $ DamageType $ "|hp=" $ Victim.Health $ "|h=" $ H, 'DDMind');
	}
	Super.MutatorTakeDamage(ActualDamage, Victim, InstigatedBy, HitLocation, Momentum, DamageType);
}

function ScoreKill(Pawn Killer, Pawn Other)
{
	Log("MIND|KILL|t=" $ Level.TimeSeconds $ "|killer=" $ AId(Killer) $ "|victim=" $ AId(Other), 'DDMind');
	Super.ScoreKill(Killer, Other);
}

defaultproperties
{
	Interval=0.1
	RemoteRole=ROLE_None
}
