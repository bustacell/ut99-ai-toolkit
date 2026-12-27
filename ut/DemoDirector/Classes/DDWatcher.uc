//=============================================================================
// DDWatcher - client-side actor living in the demo level.
//  * periodic playback state (STATE)
//  * score / death deltas per player, death context (DEATH)
//  * rich scan mode (bRich): player positions (POS), shock balls (BALLEND),
//    combo explosions (COMBO), shots (SHOT), flag bases (FLAGBASE), player ids (PID)
//  * gore filter (bNoGore): hides gibs, carcasses and blood effects
//  * clean HUD swap (Con.bCleanHud) and class census (bCensus)
// Player names can contain any character, so rich lines use PlayerIDs; PID lines map
// id -> name (name is always the LAST field of a PID line).
//=============================================================================
class DDWatcher extends Info;

var DDConsole Con;
var float Accum;
var float ReportInterval;

// per player slots (indexed like KPRI)
var PlayerReplicationInfo KPRI[64];
var float KScore[64];
var float KDeaths[64];
var vector KLoc[64];
var vector KVel[64];
var int KPhys[64];         // height above ground (uu), measured with a trace
var int KFlag[64];        // team of the flag carried, -1 none
var int KTeam[64];        // last logged team (for PID lines), -2 = never logged
var string KName[64];     // last logged name
var int KCount;

var HUD OrigHUD;
var DDBlankHUD BlankHUD;
var DDCineHUD CineHUD;
var DDCam Cam;
var DDTake Take;
var DDBullet Bullet;
var DDMindView MindView;

// kill probe ("ddprobe k=<id> v=<id>"): logs both pawns every tick and new carcasses, to find the exact demo time
// and positions of a kill
var bool bProbe;
var int ProbeK, ProbeV;
var Actor ProbeSeen[32];
var int ProbePos;
var vector ProbeVLoc;

// class census (discovery of mod classes): logs each new actor class once
var bool bCensus;
var float CensusAccum;
var string SeenClass[512];
var int SeenCount;

// rich scan mode
var bool bRich;
var bool bBasesLogged;
var float PosAccum;
var float PosInterval;
var Projectile BallA[64];
var float BallT0[64];
var vector BallLoc0[64];
var vector BallLast[64];
var vector BallShooter0[64];
var int BallBy[64];
var int BallN;
var int BallSeq;
var Actor RingSeen[32];
var int RingPos;
var Actor BeamSeen[64];
var int BeamPos;

// beam log ("ddbeams 1"): every shock beam actor once, with everything needed to tell duplicates apart
var bool bBeamLog;
var Actor BeamLogSeen[128];
var string BeamLogSig[128];
var int BeamLogPos;

// ZeroPing beam fix (on by default, "ddbeamfix 0" turns it off), see BeamFix()
var bool bBeamFix;
var float LastAimed;               // when a stray beam was last repaired (BeamFix)

// gore filter
var bool bNoGore;

// ghost flag fix (on by default, "ddflagfix 0" turns it off), see FlagFix()
var bool bFlagFix;
// solid players ("ddsolid 1"): some servers (BunnyTrack) draw every player translucent so racers do not hide each
// other; in third-person shots the player then looks like a ghost. Forces the normal render style back each tick.
var bool bSolid;

// empty map ("ddempty 1"): hides everything players bring into the level (players, weapons, shots, effects, bodies, and
// the flags with flags=1), so the same camera path can be recorded with and without them. "ddempty ids=3,7 dur=0.8" fades
// single players out instead (they stay away until "ddempty 0").
var bool bEmpty;
var bool bEmptyFlags;
var Actor EmptyA[512];
var byte EmptyLight[512];
var int EmptyN;
var Pawn GoneP[32];
var int GoneId[32];
var float GoneT0[32];
var float GoneDur[32];
var int GoneN;
var bool bFlagLog;
var int FlagCount[2];
var Actor FlagLogA[16];
var string FlagLogS[16];
var CTFFlag FlagHid[8];
var float FlagBad[8];
var CTFFlag FlagSeen[8];
// who has which flag since when, and who is without it while a frame is drawn, see HoldFix()
var PlayerReplicationInfo HoldP[64];
var CTFFlag HoldF[64];
var int HoldT[64];
var CTFFlag HoldDoubt[64];
var int HoldClock;
var PlayerReplicationInfo OffP[32];
var CTFFlag OffF[32];
var int OffN, OffLast;

// speed ramp: keyframes in demo time, exponential speed interpolation between them ("ddramp t:s,t:s,...")
var float RampT[8];
var float RampS[8];
var int RampN;
var float RampLastSet;

function DemoPlaybackSpec Spec()
{
	if (Con != None && Con.Viewport != None)
		return DemoPlaybackSpec(Con.Viewport.Actor);
	return None;
}

function string ActorName(Actor A)
{
	if (A == None)
		return "";
	if (Pawn(A) != None && Pawn(A).PlayerReplicationInfo != None)
		return Pawn(A).PlayerReplicationInfo.PlayerName;
	return string(A.Class.Name);
}

function string V(vector X)
{
	return int(X.X) $ "," $ int(X.Y) $ "," $ int(X.Z);
}

function float DemoTime()
{
	local DemoPlaybackSpec S;
	S = Spec();
	if (S != None && S.Driver != None)
		return S.Driver.GetCurrentTime();
	return -1;
}

// --- speed ramp ---------------------------------------------------------------------
function SetRamp(string S)
{
	local int i;
	local string Pair, Orig;
	Orig = S;
	RampN = 0;
	RampLastSet = 0;
	S = S $ ",";
	while (RampN < 8)
	{
		i = InStr(S, ",");
		if (i < 0) break;
		Pair = Left(S, i);
		S = Mid(S, i + 1);
		if (InStr(Pair, ":") >= 0)
		{
			RampT[RampN] = float(Left(Pair, InStr(Pair, ":")));
			RampS[RampN] = FMax(float(Mid(Pair, InStr(Pair, ":") + 1)), 0.001);
			if (RampN == 0 || RampT[RampN] > RampT[RampN - 1])   // keyframes must ascend
				RampN++;
		}
	}
	Con.DDLog("RAMP", "n=" $ RampN $ "|args=" $ Orig);
	ApplyRamp(true);
}

function float SpeedAt(float T)
{
	local int i;
	local float U;
	if (RampN == 0) return 1;
	if (T <= RampT[0]) return RampS[0];
	for (i = 0; i < RampN - 1; i++)
		if (T < RampT[i + 1])
		{
			U = (T - RampT[i]) / (RampT[i + 1] - RampT[i]);
			return RampS[i] * Exp(U * Loge(RampS[i + 1] / RampS[i]));
		}
	return RampS[RampN - 1];
}

// wall seconds of playback for demo interval [A, B] under the ramp (integral of 1/speed)
function float SegWall(float A, float B, float T0, float T1, float S0, float S1)
{
	local float L, LR, UA, UB;
	if (B <= A) return 0;
	L = T1 - T0;
	LR = Loge(S1 / S0);
	if (Abs(LR) < 0.0001) return (B - A) / S0;
	UA = (A - T0) / L; UB = (B - T0) / L;
	return L / (S0 * LR) * (Exp(-UA * LR) - Exp(-UB * LR));
}

function float WallBetween(float A, float B)
{
	local int i;
	local float W;
	if (B <= A) return 0;
	if (RampN == 0) return B - A;
	if (A < RampT[0]) W += (FMin(B, RampT[0]) - A) / RampS[0];
	for (i = 0; i < RampN - 1; i++)
		W += SegWall(FMax(A, RampT[i]), FMin(B, RampT[i + 1]), RampT[i], RampT[i + 1], RampS[i], RampS[i + 1]);
	if (B > RampT[RampN - 1]) W += (B - FMax(A, RampT[RampN - 1])) / RampS[RampN - 1];
	return W;
}

function ApplyRamp(bool bForce)
{
	local DemoPlaybackSpec S;
	local float Want;
	S = Spec();
	if (RampN == 0 || S == None || S.Driver == None || S.bSeeking)
		return;
	Want = SpeedAt(DemoTime());
	if (bForce || RampLastSet <= 0 || Abs(Want / RampLastSet - 1) > 0.003)
	{
		S.Driver.SetSpeed(Want);
		RampLastSet = Want;
	}
}

function ReportState(string Tag)
{
	local DemoPlaybackSpec S;
	local DemoInterface D;
	local string Txt;
	S = Spec();
	if (S == None || S.Driver == None)
		return;
	D = S.Driver;
	Txt = "total=" $ D.GetTotalTime()
		$ "|frame=" $ D.GetCurrentFrame()
		$ "|speed=" $ D.mySpeed
		$ "|paused=" $ D.IsPaused()
		$ "|seeking=" $ S.bSeeking
		$ "|view=" $ ActorName(S.ViewTarget)
		$ "|behind=" $ S.bBehindView
		$ "|linked=" $ ActorName(S.PlayerLinked)
		$ "|lts=" $ Level.TimeSeconds;
	if (Level.Game == None && S.GameReplicationInfo != None)
		Txt = Txt $ "|remain=" $ S.GameReplicationInfo.RemainingTime;
	Con.DDLog(Tag, Txt);
}

function ReportPlayers()
{
	local PlayerReplicationInfo P;
	foreach AllActors(class'PlayerReplicationInfo', P)
		Con.DDLog("PLAYER", "name=" $ P.PlayerName $ "|id=" $ P.PlayerID $ "|team=" $ P.Team
			$ "|score=" $ int(P.Score) $ "|deaths=" $ int(P.Deaths) $ "|spec=" $ P.bIsSpectator
			$ "|bot=" $ P.bIsABot);
	Con.DDLog("PLAYERS_END", "");
}

// Returns the slot of P (creating it if needed); bNew is true for a new slot.
function int Slot(PlayerReplicationInfo P, out int bNew)
{
	local int i;
	bNew = 0;
	for (i = 0; i < KCount; i++)
		if (KPRI[i] == P)
			return i;
	if (KCount >= 64)
		return -1;
	KPRI[KCount] = P;
	KScore[KCount] = P.Score;
	KDeaths[KCount] = P.Deaths;
	KFlag[KCount] = -1;
	KPhys[KCount] = 0;
	KTeam[KCount] = -2;
	KName[KCount] = "";
	bNew = 1;
	KCount++;
	return KCount - 1;
}

function ScanScores()
{
	local PlayerReplicationInfo P;
	local int i, bNew;
	local DemoPlaybackSpec S;
	S = Spec();
	if (S != None && S.bSeeking)
		return;
	foreach AllActors(class'PlayerReplicationInfo', P)
	{
		i = Slot(P, bNew);
		if (i < 0 || bNew == 1)
			continue;
		if (P.Score != KScore[i])
		{
			Con.DDLog("SCORE", "name=" $ P.PlayerName $ "|from=" $ int(KScore[i]) $ "|to=" $ int(P.Score));
			KScore[i] = P.Score;
		}
		if (P.Deaths != KDeaths[i])
		{
			// last known state of the victim (cached from previous ticks)
			Con.DDLog("DEATH", "id=" $ P.PlayerID $ "|loc=" $ V(KLoc[i]) $ "|vel=" $ V(KVel[i]) $ "|h=" $ KPhys[i]
				$ "|flag=" $ KFlag[i] $ "|from=" $ int(KDeaths[i]) $ "|to=" $ int(P.Deaths) $ "|name=" $ P.PlayerName);
			KDeaths[i] = P.Deaths;
		}
	}
}

// Cache position / velocity / physics / carried flag of every player pawn.
function UpdatePawnCache()
{
	local Pawn P;
	local int i, bNew;
	foreach AllActors(class'Pawn', P)
	{
		if (P.PlayerReplicationInfo == None || P.IsA('Spectator') || P.IsA('DemoPlaybackSpec') || P.Health <= 0)
			continue;
		i = Slot(P.PlayerReplicationInfo, bNew);
		if (i < 0)
			continue;
		KLoc[i] = P.Location;
		KVel[i] = P.Velocity;
		KPhys[i] = Height(P);
		if (CTFFlag(P.PlayerReplicationInfo.HasFlag) != None)
			KFlag[i] = CTFFlag(P.PlayerReplicationInfo.HasFlag).Team;
		else
			KFlag[i] = -1;
	}
}

// Height of the pawn's feet above the floor below it (pawn physics is not replicated in demos).
function int Height(Pawn P)
{
	local vector HL, HN;
	if (Trace(HL, HN, P.Location - vect(0,0,4000), P.Location, false) == None)
		return 4000;
	return int(P.Location.Z - HL.Z - P.CollisionHeight);
}

function vector PawnLocById(int Id)
{
	local int i;
	for (i = 0; i < KCount; i++)
		if (KPRI[i] != None && KPRI[i].PlayerID == Id)
			return KLoc[i];
	return vect(0,0,0);
}

// (Re)log id -> team/name for players whose team or name changed (or were never logged).
function LogPids()
{
	local int i;
	for (i = 0; i < KCount; i++)
	{
		if (KPRI[i] == None)
			continue;
		if (KTeam[i] != KPRI[i].Team || KName[i] != KPRI[i].PlayerName)
		{
			KTeam[i] = KPRI[i].Team;
			KName[i] = KPRI[i].PlayerName;
			Con.DDLog("PID", "id=" $ KPRI[i].PlayerID $ "|team=" $ KPRI[i].Team $ "|spec=" $ KPRI[i].bIsSpectator $ "|name=" $ KPRI[i].PlayerName);
		}
	}
}

function LogPositions()
{
	local Pawn P;
	local CTFFlag F;
	local string S, FS;
	foreach AllActors(class'Pawn', P)
	{
		if (P.PlayerReplicationInfo == None || P.IsA('Spectator') || P.IsA('DemoPlaybackSpec') || P.Health <= 0)
			continue;
		S = S $ P.PlayerReplicationInfo.PlayerID $ ":" $ V(P.Location) $ ":" $ Height(P) $ ":" $ V(P.Velocity) $ ";";
	}
	foreach AllActors(class'CTFFlag', F)
	{
		FS = FS $ F.Team $ ":" $ V(F.Location) $ ":";
		if (F.Holder != None && F.Holder.PlayerReplicationInfo != None)
			FS = FS $ F.Holder.PlayerReplicationInfo.PlayerID;
		else
			FS = FS $ "-1";
		FS = FS $ ":" $ F.bHome $ ";";
	}
	Con.DDLog("POS", "p=" $ S $ "|f=" $ FS);
}

function LogBases()
{
	local FlagBase B;
	foreach AllActors(class'FlagBase', B)
		Con.DDLog("FLAGBASE", "team=" $ B.Team $ "|loc=" $ V(B.Location));
	bBasesLogged = true;
}

function bool InRing(Actor A)
{
	local int i;
	for (i = 0; i < 32; i++)
		if (RingSeen[i] == A)
			return true;
	return false;
}

function bool InBeams(Actor A)
{
	local int i;
	for (i = 0; i < 64; i++)
		if (BeamSeen[i] == A)
			return true;
	return false;
}

function bool IsGore(Actor A)
{
	if (A.IsA('UTCreatureChunks') || A.IsA('Carcass'))
		return true;
	return InStr(Caps(string(A.Class.Name)), "BLOOD") >= 0;
}

// One pass over all actors: track balls, combos, shots; filter gore.
function ActorPass()
{
	local Actor A;
	local Projectile PR;
	local int i, id;
	local bool bKnown;
	foreach AllActors(class'Actor', A)
	{
		if (bNoGore && IsGore(A))
		{
			if (A.Role == ROLE_Authority)
				A.Destroy();
			else
			{
				A.bHidden = true;
				A.DrawType = DT_None;
			}
			continue;
		}
		if (!bRich)
			continue;
		PR = Projectile(A);
		if (PR != None)
		{
			if (PR.IsA('UTChunk') || PR.Instigator == None || PR.Instigator.PlayerReplicationInfo == None)
				continue;
			bKnown = false;
			for (i = 0; i < BallN; i++)
				if (BallA[i] == PR) { bKnown = true; BallLast[i] = PR.Location; break; }
			if (!bKnown && BallN < 64)
			{
				BallA[BallN] = PR;
				BallT0[BallN] = DemoTime();
				BallLoc0[BallN] = PR.Location;
				BallLast[BallN] = PR.Location;
				BallShooter0[BallN] = PR.Instigator.Location;
				BallBy[BallN] = PR.Instigator.PlayerReplicationInfo.PlayerID;
				BallN++;
			}
			continue;
		}
		if (A.IsA('UT_ComboRing') && !InRing(A))
		{
			RingSeen[RingPos] = A;
			RingPos = (RingPos + 1) % 32;
			Con.DDLog("COMBO", "at=" $ V(A.Location));
			continue;
		}
		if (A.IsA('Effects') && Pawn(A.Owner) != None && Pawn(A.Owner).PlayerReplicationInfo != None
			&& InStr(string(A.Class.Name), "ShockBeam") >= 0 && !InBeams(A))
		{
			BeamSeen[BeamPos] = A;
			BeamPos = (BeamPos + 1) % 64;
			id = Pawn(A.Owner).PlayerReplicationInfo.PlayerID;
			Con.DDLog("SHOT", "by=" $ id $ "|from=" $ V(A.Owner.Location) $ "|at=" $ V(A.Location));
		}
	}
	if (!bRich)
		return;
	// balls that disappeared this tick
	for (i = 0; i < BallN; i++)
	{
		if (BallA[i] == None || BallA[i].bDeleteMe)
		{
			BallSeq++;
			Con.DDLog("BALLEND", "seq=" $ BallSeq $ "|by=" $ BallBy[i] $ "|t0=" $ BallT0[i] $ "|start=" $ V(BallLoc0[i])
				$ "|end=" $ V(BallLast[i]) $ "|s0=" $ V(BallShooter0[i]) $ "|s1=" $ V(PawnLocById(BallBy[i])));
			BallN--;
			BallA[i] = BallA[BallN]; BallT0[i] = BallT0[BallN]; BallLoc0[i] = BallLoc0[BallN];
			BallLast[i] = BallLast[BallN]; BallShooter0[i] = BallShooter0[BallN]; BallBy[i] = BallBy[BallN];
			BallA[BallN] = None;
			i--;
		}
	}
}

// HUD modes: 0 original, 1 cinematic (DDCineHUD), 2 blank (DDBlankHUD), 3 DDCineHUD without messages.
function UpdateHud()
{
	local PlayerPawn P;
	local HUD Want;
	if (Con.Viewport == None)
		return;
	P = Con.Viewport.Actor;
	if (P == None)
		return;
	// remember the original HUD (anything that is not ours)
	if (P.myHUD != None && P.myHUD != BlankHUD && P.myHUD != CineHUD)
		OrigHUD = P.myHUD;
	if (Con.HudMode == 2)
	{
		if (BlankHUD == None)
		{
			BlankHUD = Spawn(class'DDBlankHUD', P);
			if (BlankHUD != None)
				BlankHUD.Con = Con;
		}
		Want = BlankHUD;
	}
	else if (Con.HudMode == 1 || Con.HudMode == 3)
	{
		if (CineHUD == None)
		{
			CineHUD = Spawn(class'DDCineHUD', P);
			if (CineHUD != None)
				CineHUD.Con = Con;
		}
		Want = CineHUD;
	}
	else
		Want = OrigHUD;
	if (Want != None && P.myHUD != Want)
		P.myHUD = Want;
}

function Census()
{
	local Actor A;
	local string N;
	local int i;
	local bool bFound;
	foreach AllActors(class'Actor', A)
	{
		N = string(A.Class);
		bFound = false;
		for (i = 0; i < SeenCount; i++)
			if (SeenClass[i] == N) { bFound = true; break; }
		if (bFound || SeenCount >= 512)
			continue;
		SeenClass[SeenCount++] = N;
		Con.DDLog("CLASS", "name=" $ N $ "|proj=" $ A.IsA('Projectile') $ "|fx=" $ A.IsA('Effects') $ "|owner=" $ ActorName(A.Owner)
			$ "|instigator=" $ ActorName(A.Instigator) $ "|role=" $ A.Role);
	}
}

function string VF(vector X)
{
	return X.X $ "," $ X.Y $ "," $ X.Z;
}

// ZeroPing (zp_ShockRifle, also the ComboGib rifle) draws the recorder's own beam twice in a client demo, and both
// copies are broken in playback:
//  * the locally predicted beam is recorded with its location only (no rotation, MoveAmount or NumPuffs): one stray
//    segment along the world X axis, wherever the player aimed;
//  * the server's copy (Owner = shooter, bOwnerNoSee) has the right data, but zp_ShockBeam.Timer does not continue the
//    chain while the owner is the autonomous proxy (= the recorder in his own demo), and uDemo hides it in first person.
// Some servers (LCWeapons) do not send the recorder his own beam at all: then the stray is all there is.
// Fix: aim the stray along the recorder's view (AimStray) and drop the server's copy of the same shot. A server's copy
// without a stray is taken away from its owner before its first Timer, so the mod's own code draws the whole beam and
// no view hides it. Must run after ActorPass (SHOT lines need the owner).
function bool BeamOfRecorder(Actor A)
{
	return A.bOwnerNoSee && Pawn(A.Owner) != None && A.Owner.Role == ROLE_AutonomousProxy;
}

function BeamFixLog(string What, Actor A)
{
	if (bBeamLog)
		Con.DDLog("BEAMFIX", What $ "=" $ A.Name $ "|loc=" $ V(A.Location));
}

function HideStray(Actor A)
{
	A.bHidden = true;
	A.DrawType = DT_None;
	BeamFixLog("hide", A);
}

// Where the recorder's shot went: along his recorded view to the first thing a shot hits, or to a shock ball close to
// that line, or to the explosion of one (the ball is often gone in the frame the beam arrives).
function bool RecorderAim(out vector HitLoc)
{
	local PlayerPawn P;
	local Projectile Ball;
	local UT_ComboRing Ring;
	local Actor A;
	local vector Eye, Dir, N, HL;
	local float Best;
	if (Spec() == None)
		return false;
	P = Spec().PlayerLinked;
	if (P == None || P.Health <= 0)
		return false;
	Eye = P.Location + vect(0,0,1) * P.EyeHeight;
	Dir = vector(P.ViewRotation);
	HitLoc = Eye + 10000 * Dir;
	foreach P.TraceActors(class'Actor', A, HL, N, HitLoc, Eye)
		if (A != P && (A == Level || A.bProjTarget || (A.bBlockActors && A.bBlockPlayers)))
		{
			HitLoc = HL;
			break;
		}
	Best = VSize(HitLoc - Eye) + 60;
	foreach AllActors(class'Projectile', Ball)
		if (!Ball.bHidden && (Ball.IsA('ShockProj') || InStr(Caps(string(Ball.Class.Name)), "SHOCK") >= 0))
			NearAim(Ball, Eye, Dir, Best, HitLoc);
	foreach AllActors(class'UT_ComboRing', Ring)     // the ball he just hit: only its explosion is left
		if (Ring.LifeSpan > Ring.Default.LifeSpan - 0.06)
			NearAim(Ring, Eye, Dir, Best, HitLoc);
	return true;
}

function NearAim(Actor A, vector Eye, vector Dir, out float Best, out vector HitLoc)
{
	local float Along;
	Along = (A.Location - Eye) dot Dir;
	if (Along > 40 && Along < Best && VSize(A.Location - Eye - Along * Dir) < 60)
	{
		Best = Along;
		HitLoc = A.Location;
	}
}

// The stray has the right start and moment, only no direction: give it the one it had on the recorder's screen, before
// its first Timer, so the mod's own code draws the whole chain. Same numbers as ShockRifle.SpawnEffect.
function bool AimStray(Actor A, out vector Move, out int Puffs)
{
	local vector D, HitLoc;
	local rotator R;
	local int N;
	if (Spec() == None || Spec().bSeeking || !RecorderAim(HitLoc))
		return false;
	D = HitLoc - A.Location;
	N = VSize(D) / 135.0;
	if (N < 1)
		return false;
	R = rotator(D);
	R.Roll = A.Rotation.Roll;
	A.SetRotation(R);
	Move = D / N;
	Puffs = N - 1;
	LastAimed = Level.TimeSeconds;
	if (bBeamLog)
		Con.DDLog("BEAMFIX", "aim=" $ A.Name $ "|loc=" $ V(A.Location) $ "|to=" $ V(HitLoc) $ "|rot=" $ (R.Pitch & 65535) $ "," $ (R.Yaw & 65535)
			$ "|puffs=" $ Puffs);
	return true;
}

// The strays, called from DDLate: after the level's update (also after a frame-locked recorder's own demo step) and
// before the frame is drawn.
function StrayFix()
{
	local ShockBeam B;
	local SuperShockBeam SB;
	foreach AllActors(class'ShockBeam', B)
		if (B.Role != ROLE_Authority && B.Owner == None && !B.bHidden && B.NumPuffs == 0 && B.MoveAmount == vect(0,0,0)
			&& B.Rotation.Pitch == 0 && B.Rotation.Yaw == 0 && !AimStray(B, B.MoveAmount, B.NumPuffs))
			HideStray(B);
	foreach AllActors(class'SuperShockBeam', SB)
		if (SB.Role != ROLE_Authority && SB.Owner == None && !SB.bHidden && SB.NumPuffs == 0 && SB.MoveAmount == vect(0,0,0)
			&& SB.Rotation.Pitch == 0 && SB.Rotation.Yaw == 0 && !AimStray(SB, SB.MoveAmount, SB.NumPuffs))
			HideStray(SB);
}

// The recorder's own combo ring has the same fault as his beam: drawn first by his own client, so it is in the demo
// with its place only and lies along the world X axis (seen edge-on). ShockProj.SuperExplosion turns it to the
// shooter's view: do the same, for the ring and the second one it spawned.
function RingFix()
{
	local UT_ComboRing Ring;
	local PlayerPawn P;
	local rotator R;
	if (Spec() == None || Spec().bSeeking || Spec().PlayerLinked == None)
		return;
	P = Spec().PlayerLinked;
	R = P.ViewRotation;
	if ((R.Pitch & 65535) == 0 && (R.Yaw & 65535) == 0)
		return;
	foreach AllActors(class'UT_ComboRing', Ring)
	{
		if (Ring.Role == ROLE_Authority || Ring.Rotation.Pitch != 0 || Ring.Rotation.Yaw != 0)
			continue;
		Ring.SetRotation(R);
		if (bBeamLog)
			Con.DDLog("RINGFIX", "ring=" $ Ring.Name $ "|loc=" $ V(Ring.Location) $ "|rot=" $ (R.Pitch & 65535) $ "," $ (R.Yaw & 65535));
	}
	foreach AllActors(class'UT_ComboRing', Ring)      // UT_RingExplosion4: takes its owner's direction, a frame late
		if (Ring.Role == ROLE_Authority && UT_ComboRing(Ring.Owner) != None && Ring.Rotation != Ring.Owner.Rotation)
			Ring.SetRotation(Ring.Owner.Rotation);
}

// The server's copies. One that follows a repaired stray is the same shot a ping later: hidden, chain cut.
function BeamFix()
{
	local ShockBeam B;
	local SuperShockBeam SB;
	local bool bSame;
	bSame = Level.TimeSeconds - LastAimed < 0.4 && Level.TimeSeconds >= LastAimed;
	foreach AllActors(class'ShockBeam', B)
		if (B.Role != ROLE_Authority && B.Owner != None && !B.bHidden && BeamOfRecorder(B))
		{
			if (bSame)
			{
				B.NumPuffs = 0;
				HideStray(B);
				LastAimed = -100;
				bSame = false;
			}
			else
			{
				BeamFixLog("free", B);
				B.SetOwner(None);
			}
		}
	foreach AllActors(class'SuperShockBeam', SB)   // instagib
		if (SB.Role != ROLE_Authority && SB.Owner != None && !SB.bHidden && BeamOfRecorder(SB))
		{
			if (bSame)
			{
				SB.NumPuffs = 0;
				HideStray(SB);
				LastAimed = -100;
				bSame = false;
			}
			else
			{
				BeamFixLog("free", SB);
				SB.SetOwner(None);
			}
		}
}

// Ghost flags: in demo playback a flag can stay attached to its last carrier after its updates stop (it left the
// recorder's relevancy while held), so a player runs around with a flag he does not have while the real one sits at
// its base. PlayerReplicationInfo.HasFlag is always replicated: a flag based on a pawn that no player holds is stale
// and is hidden until the data agrees again (mismatch must last 0.15 s: the reference can resolve a tick late).
function bool FlagHeld(CTFFlag F)
{
	local PlayerReplicationInfo P;
	foreach AllActors(class'PlayerReplicationInfo', P)
		if (P.HasFlag == F)
			return true;
	return false;
}

function int FlagSlot(CTFFlag F)
{
	local int i, Free;
	Free = -1;
	for (i = 0; i < 8; i++)
	{
		if (FlagSeen[i] == F)
			return i;
		if (Free < 0 && (FlagSeen[i] == None || FlagSeen[i].bDeleteMe))
			Free = i;
	}
	if (Free >= 0)
	{
		FlagSeen[Free] = F;
		FlagHid[Free] = None;
		FlagBad[Free] = 0;
	}
	return Free;
}

function SolidFix()
{
	local Pawn P;
	foreach AllActors(class'Pawn', P)
		if (P.PlayerReplicationInfo != None && !P.IsA('Spectator'))
		{
			if (P.Style == STY_Translucent)
				P.Style = STY_Normal;
			if (P.Weapon != None && P.Weapon.Style == STY_Translucent)
				P.Weapon.Style = STY_Normal;
		}
}

// "ddempty": is this something players bring into the level?
function bool OfPlayers(Actor A)
{
	local Pawn P;
	if (A.bStatic || A.IsA('Spectator') || A.IsA('DemoPlaybackSpec') || A.IsA('Decal'))
		return false;
	P = Pawn(A);
	if (P != None)
		return P.PlayerReplicationInfo != None;
	if (A.IsA('CTFFlag'))
		return bEmptyFlags;
	return A.IsA('Projectile') || A.IsA('Effects') || A.IsA('Carcass') || A.IsA('Weapon') || A.IsA('Fragment');
}

function EmptyTick()
{
	local Actor A;
	local int i;
	foreach AllActors(class'Actor', A)
	{
		if (A.IsA('Decal'))
		{
			A.Destroy();        // blood and scorch marks: nobody was ever here
			continue;
		}
		if ((A.bHidden && A.LightType == LT_None) || !OfPlayers(A))
			continue;
		for (i = 0; i < EmptyN; i++)
			if (EmptyA[i] == A)
				break;
		if (i == EmptyN && EmptyN < 512 && (Pawn(A) != None || A.IsA('CTFFlag')))
		{
			// players and flags come back with "ddempty 0"; shots and effects are gone by then
			EmptyA[EmptyN] = A;
			EmptyLight[EmptyN] = A.LightType;
			EmptyN++;
		}
		A.bHidden = true;
		A.LightType = LT_None;
	}
}

function EmptyOff()
{
	local int i;
	for (i = 0; i < EmptyN; i++)
	{
		if (EmptyA[i] != None && !EmptyA[i].bDeleteMe)
		{
			EmptyA[i].bHidden = false;
			SetLight(EmptyA[i], EmptyLight[i]);
		}
		EmptyA[i] = None;
	}
	EmptyN = 0;
	for (i = 0; i < GoneN; i++)
	{
		if (GoneP[i] != None && !GoneP[i].bDeleteMe)
		{
			GoneP[i].bHidden = false;
			GoneP[i].Style = STY_Normal;
			GoneP[i].ScaleGlow = 1.0;
		}
		GoneP[i] = None;
	}
	GoneN = 0;
}

function SetLight(Actor A, byte B)
{
	if (B == 1) A.LightType = LT_Steady;
	else if (B != 0) A.LightType = LT_Pulse;
}

// Player Id leaves the picture: fades out over Dur seconds of demo time and stays hidden.
function PlayerGone(int Id, float Dur)
{
	local Pawn P;
	foreach AllActors(class'Pawn', P)
		if (P.PlayerReplicationInfo != None && P.PlayerReplicationInfo.PlayerID == Id && !P.IsA('Spectator') && GoneN < 32)
		{
			GoneP[GoneN] = P;
			GoneId[GoneN] = Id;
			GoneT0[GoneN] = DemoTime();
			GoneDur[GoneN] = FMax(Dur, 0.01);
			GoneN++;
			Con.DDLog("GONE", "id=" $ Id $ "|name=" $ P.PlayerReplicationInfo.PlayerName);
			return;
		}
}

function GoneTick()
{
	local int i;
	local float G;
	local Actor A;
	for (i = 0; i < GoneN; i++)
	{
		if (GoneP[i] == None || GoneP[i].bDeleteMe)
			continue;
		G = 1.0 - (DemoTime() - GoneT0[i]) / GoneDur[i];
		if (G <= 0)
		{
			GoneP[i].bHidden = true;
			GoneP[i].LightType = LT_None;
		}
		else
		{
			GoneP[i].Style = STY_Translucent;
			GoneP[i].ScaleGlow = G;
			if (GoneP[i].Weapon != None)
			{
				GoneP[i].Weapon.Style = STY_Translucent;
				GoneP[i].Weapon.ScaleGlow = G;
			}
		}
	}
	// their shots and beams go with them
	foreach AllActors(class'Actor', A)
		if ((A.IsA('Projectile') || A.IsA('Effects')) && !A.bHidden)
			for (i = 0; i < GoneN; i++)
				if (GoneP[i] != None && (A.Owner == GoneP[i] || A.Instigator == GoneP[i]))
				{
					A.bHidden = true;
					A.LightType = LT_None;
				}
}

function FlagFix(float DeltaTime)
{
	local CTFFlag F;
	local Pawn Carrier;
	local int i;
	foreach AllActors(class'CTFFlag', F)
	{
		if (F.Role == ROLE_Authority)
			continue;
		i = FlagSlot(F);
		if (i < 0)
			continue;
		Carrier = Pawn(F.Base);
		if (Carrier == None)
			Carrier = F.Holder;
		if (Carrier != None && !FlagHeld(F))
		{
			FlagBad[i] += DeltaTime;
			if (FlagBad[i] >= 0.15 && FlagHid[i] == None)
			{
				FlagHid[i] = F;
				F.DrawType = DT_None;   // not bHidden: a held or home flag is hidden by the server, showing it again put a second one on screen
				Con.DDLog("FLAGFIX", "hide=" $ F.Name $ "|team=" $ F.Team $ "|on=" $ ActorName(Carrier) $ "|t=" $ DemoTime());
			}
		}
		else
		{
			FlagBad[i] = 0;
			if (FlagHid[i] == F)
			{
				FlagHid[i] = None;
				F.DrawType = DT_Mesh;
				Con.DDLog("FLAGFIX", "show=" $ F.Name $ "|team=" $ F.Team $ "|t=" $ DemoTime());
			}
		}
	}
}

// Called by PreRender of DDBlankHUD / DDCineHUD (HUD modes 1-3), right before a frame is drawn. The demo driver and the game spawn heads, chunks and
// blood after this actor's tick: they were on screen for one or two frames before the next ActorPass removed them.
function BeforeFrame()
{
	local Actor A;
	local DemoPlaybackSpec S;
	S = Spec();
	if (S != None && S.bSeeking)
		return;
	if (bNoGore)
		foreach AllActors(class'Actor', A)
			if (A.DrawType != DT_None && IsGore(A))
			{
				A.bHidden = true;
				A.DrawType = DT_None;
			}
	if (bFlagFix)
	{
		HoldFix();
		BaseFix();
	}
}

// The frame is done (EndFrame), the demo gets its data back.
function AfterFrame()
{
	local int i;
	for (i = 0; i < OffN; i++)
	{
		if (OffP[i] != None && !OffP[i].bDeleteMe && OffP[i].HasFlag == None)
			OffP[i].HasFlag = OffF[i];
		OffP[i] = None;
		OffF[i] = None;
	}
	OffN = 0;
}

// Notes since when a player has the flag the demo says he has.
function HoldTrack()
{
	local PlayerReplicationInfo P;
	local int i, Free;
	AfterFrame();
	HoldClock++;
	foreach AllActors(class'PlayerReplicationInfo', P)
	{
		Free = -1;
		for (i = 0; i < 64; i++)
		{
			if (HoldP[i] == P)
				break;
			if (Free < 0 && (HoldP[i] == None || HoldP[i].bDeleteMe))
				Free = i;
		}
		if (i == 64)
		{
			if (Free < 0)
				continue;
			i = Free;
			HoldP[i] = P;
			HoldF[i] = None;
			HoldDoubt[i] = None;
		}
		if (HoldF[i] != CTFFlag(P.HasFlag))
		{
			if (P.HasFlag == None)
				Dropped(i);
			HoldF[i] = CTFFlag(P.HasFlag);
			HoldT[i] = HoldClock;
			if (HoldF[i] != None)
			{
				if (HoldF[i] == HoldDoubt[i])
					HoldT[i] = 0;
				HoldDoubt[i] = None;
			}
		}
	}
}

// The demo has just taken this player's flag away. The demo player keeps a list of its own of who carried a flag in the
// last frame (DemoPlaybackSpec.FI) and writes it back into HasFlag before every frame (RestoreFlagArray in PreRender,
// after the HUD's). When a drop and the next pickup fall into one long tick (fast-forward, busy computer) the old
// carrier gets the flag back and keeps it: two flags of one team, for minutes. So the drop counts when the flag is seen
// elsewhere: on another player, at home or on the ground. Otherwise he keeps it, but anybody else goes first (HoldT 0).
function Dropped(int i)
{
	local CTFFlag F;
	local PlayerReplicationInfo P;
	local DemoPlaybackSpec S;
	local bool bElsewhere;
	F = HoldF[i];
	S = Spec();
	if (S == None || F.bDeleteMe)
		return;
	bElsewhere = F.bHome || (!F.bHeld && !F.bHidden);
	if (!bElsewhere)
		foreach AllActors(class'PlayerReplicationInfo', P)
			if (P != HoldP[i] && P.HasFlag == F)
				bElsewhere = true;
	if (bElsewhere)
		S.FlagDrop(HoldP[i]);
	else
		HoldDoubt[i] = F;
	Con.DDLog("FLAGDROP", "id=" $ HoldP[i].PlayerID $ "|flag=" $ F.Name $ "|elsewhere=" $ bElsewhere);
}

// Called by PostRender of DDBlankHUD / DDCineHUD, before they draw anything. HasFlag is now what was drawn in this frame.
function EndFrame()
{
	local DemoPlaybackSpec S;
	S = Spec();
	if (bFlagLog && (S == None || !S.bSeeking))
		FlagLog();
	AfterFrame();
}

// "This player has the flag" (HasFlag) can be stale in a demo, and the engine draws the flag on every player who has it,
// whatever the flag actor's own DrawType says. So a returned flag was at home and on a player's back, or two players
// carried the same one. Players without a right to it lose it for the time a frame is drawn, in HasFlag and in the demo
// player's list (AfterFrame gives it back, the demo's data must stay as it is): the flag is seen at home or on the
// ground, or another player got it later.
function HoldFix()
{
	local int i, j;
	local CTFFlag F;
	local FlagBase B;
	local bool bOff, bAtHome;
	local DemoPlaybackSpec S;
	HoldTrack();
	S = Spec();
	for (i = 0; i < 64; i++)
	{
		F = HoldF[i];
		if (HoldP[i] == None || HoldP[i].bDeleteMe || F == None || F.bDeleteMe)
			continue;
		bAtHome = false;
		if (F.bHome)
			foreach AllActors(class'FlagBase', B)
				if (B.Team == F.Team && !B.bHidden)
					bAtHome = true;
		bOff = bAtHome || (!F.bHome && !F.bHeld && !F.bHidden);
		for (j = 0; j < 64 && !bOff; j++)
			if (j != i && HoldF[j] == F && HoldP[j] != None && !HoldP[j].bDeleteMe)
				bOff = HoldT[j] > HoldT[i] || (HoldT[j] == HoldT[i] && F.Holder != None && F.Holder.PlayerReplicationInfo == HoldP[j]);
		if (bOff && OffN < 32)
		{
			OffP[OffN] = HoldP[i];
			OffF[OffN] = F;
			OffN++;
			HoldP[i].HasFlag = None;
			if (S != None)
				S.FlagDrop(HoldP[i]);
		}
	}
}

// A flag base draws a flag of its own while the real one is home. In a demo its "taken" update comes up to 0.2 s after
// the flag's, so one team had two flags on screen: while the real flag is seen away from home the base draws none.
// Only DrawType is changed, the demo's own data (bHidden) stays as it is. Players with a flag they do not have: HoldFix().
// "ddflaglog 1" reports what is left (FLAGCOUNT n=2).
function BaseFix()
{
	local FlagBase B;
	local CTFFlag F;
	local PlayerReplicationInfo P;
	local bool bAway;
	local int i;
	foreach AllActors(class'CTFFlag', F)
		foreach AllActors(class'FlagBase', B)
		{
			if (B.Team != F.Team)
				continue;
			i = FlagSlot(F);
			if (i >= 0 && FlagHid[i] != F)
			{
				if (F.bHome && !B.bHidden)
					F.DrawType = DT_None;
				else
					F.DrawType = DT_Mesh;
			}
			bAway = false;
			if (!F.bHome && F.DrawType != DT_None)
			{
				bAway = !F.bHidden;
				if (!bAway)
					foreach AllActors(class'PlayerReplicationInfo', P)
						if (P.HasFlag == F)
							bAway = true;
			}
			if (bAway)
				B.DrawType = DT_None;
			else
				B.DrawType = DT_Mesh;
		}
}

function FlagLog()
{
	local Actor A;
	local Pawn W;
	local FlagBase B;
	local CTFFlag F;
	local PlayerReplicationInfo P;
	local int i;
	local string Sig, Held;
	// flags drawn per team in this frame: on players, lying around, at the base ("more than one" is a fault)
	if (OffN != OffLast)
	{
		Held = "";
		for (i = 0; i < OffN; i++)
			Held = Held $ OffP[i].PlayerID $ ",";
		Con.DDLog("FLAGGHOST", "n=" $ OffN $ "|off=" $ Held);
		OffLast = OffN;
	}
	foreach AllActors(class'CTFFlag', F)
		if (F.Team < 2)
		{
			i = 0;
			Held = "";
			foreach AllActors(class'Pawn', W)
				if (W.PlayerReplicationInfo != None && CTFFlag(W.PlayerReplicationInfo.HasFlag) != None
					&& CTFFlag(W.PlayerReplicationInfo.HasFlag).Team == F.Team)
				{
					i++;
					Held = Held $ W.PlayerReplicationInfo.PlayerID $ ",";
				}
			if (!F.bHidden && F.DrawType != DT_None)
				i++;
			foreach AllActors(class'FlagBase', B)
				if (B.Team == F.Team && !B.bHidden && B.DrawType != DT_None)
					i++;
			if (i != FlagCount[F.Team])
				Con.DDLog("FLAGCOUNT", "team=" $ F.Team $ "|n=" $ i $ "|on=" $ Held);
			FlagCount[F.Team] = i;
		}
	foreach AllActors(class'Actor', A)
	{
		F = CTFFlag(A);
		if (F == None && InStr(Caps(string(A.Mesh)), "FLAG") < 0)
			continue;
		Held = "";
		if (F != None)
			foreach AllActors(class'PlayerReplicationInfo', P)
				if (P.HasFlag == F)
					Held = Held $ P.PlayerID $ ",";
		Sig = "class=" $ A.Class.Name $ "|name=" $ A.Name $ "|role=" $ int(A.Role) $ "|hid=" $ A.bHidden $ "|draw=" $ int(A.DrawType)
			$ "|mesh=" $ A.Mesh $ "|base=" $ ActorName(A.Base) $ "|held=" $ Held;
		if (F != None)
			Sig = Sig $ "|holder=" $ ActorName(F.Holder) $ "|home=" $ F.bHome $ "|bheld=" $ F.bHeld;
		for (i = 0; i < 16; i++)
			if (FlagLogA[i] == A || FlagLogA[i] == None)
				break;
		if (i == 16)
			continue;
		FlagLogA[i] = A;
		if (FlagLogS[i] != Sig)
			Con.DDLog("FLAGLOG", Sig $ "|loc=" $ V(A.Location) $ "|owner=" $ ActorName(A.Owner));
		FlagLogS[i] = Sig;
	}
}

// Logs every Effects actor once (FX) and every shock beam again whenever its direction / chain data changes (BEAM).
function BeamLog()
{
	local Effects E;
	local ShockBeam B;
	local int i, Slot;
	local string Sig;
	foreach AllActors(class'Effects', E)
	{
		Slot = -1;
		for (i = 0; i < 128; i++)
			if (BeamLogSeen[i] == E) { Slot = i; break; }
		B = ShockBeam(E);
		if (B != None)
			Sig = (B.Rotation.Pitch & 65535) $ "," $ (B.Rotation.Yaw & 65535) $ "|move=" $ VF(B.MoveAmount) $ "|puffs=" $ B.NumPuffs
				$ "|hid=" $ B.bHidden;
		else
			Sig = "";
		if (Slot >= 0 && (B == None || BeamLogSig[Slot] == Sig))
			continue;
		if (Slot < 0)
		{
			Slot = BeamLogPos;
			BeamLogSeen[Slot] = E;
			BeamLogPos = (BeamLogPos + 1) % 128;
			Con.DDLog("FX", "class=" $ E.Class $ "|name=" $ E.Name $ "|role=" $ int(E.Role) $ "|rrole=" $ int(E.RemoteRole)
				$ "|owner=" $ ActorName(E.Owner) $ "|loc=" $ VF(E.Location)
				$ "|rot=" $ (E.Rotation.Pitch & 65535) $ "," $ (E.Rotation.Yaw & 65535)
				$ "|nosee=" $ E.bOwnerNoSee $ "|hid=" $ E.bHidden $ "|life=" $ E.LifeSpan);
		}
		BeamLogSig[Slot] = Sig;
		if (B != None)
			Con.DDLog("BEAM", "name=" $ B.Name $ "|rot=" $ Sig $ "|timer=" $ B.TimerRate $ "," $ B.TimerCounter
				$ "|life=" $ B.LifeSpan $ "|phys=" $ int(B.Physics));
	}
}

function bool ProbeKnown(Actor A)
{
	local int i;
	for (i = 0; i < 32; i++)
		if (ProbeSeen[i] == A)
			return true;
	return false;
}

function Probe()
{
	local Pawn P;
	local Carcass C;
	local int Id;
	foreach AllActors(class'Pawn', P)
	{
		if (P.PlayerReplicationInfo == None || P.IsA('Spectator') || P.IsA('DemoPlaybackSpec'))
			continue;
		Id = P.PlayerReplicationInfo.PlayerID;
		if (Id != ProbeK && Id != ProbeV)
			continue;
		if (Id == ProbeV)
			ProbeVLoc = P.Location;
		Con.DDLog("PROBE", "id=" $ Id $ "|loc=" $ VF(P.Location) $ "|vel=" $ VF(P.Velocity) $ "|rot=" $ P.Rotation.Pitch $ "," $ P.Rotation.Yaw
			$ "|vr=" $ P.ViewRotation.Pitch $ "," $ P.ViewRotation.Yaw $ "|hid=" $ P.bHidden $ "|hp=" $ P.Health
			$ "|ch=" $ P.CollisionHeight $ "|eye=" $ P.EyeHeight $ "|base=" $ P.BaseEyeHeight $ "|anim=" $ P.AnimSequence
			$ "|wep=" $ P.Weapon $ "|fov=" $ P.FOVAngle $ "|deaths=" $ int(P.PlayerReplicationInfo.Deaths));
	}
	foreach AllActors(class'Carcass', C)
		if (VSize(C.Location - ProbeVLoc) < 600 && !ProbeKnown(C))
		{
			ProbeSeen[ProbePos] = C;
			ProbePos = (ProbePos + 1) % 32;
			Con.DDLog("CARC", "class=" $ C.Class.Name $ "|loc=" $ VF(C.Location) $ "|vel=" $ VF(C.Velocity) $ "|anim=" $ C.AnimSequence
				$ "|mesh=" $ C.Mesh);
		}
}

event Tick(float DeltaTime)
{
	local DemoPlaybackSpec S;
	// (windows opened with bQuickKeyEnable leave bUWindowActive false: check the console state too)
	if (Con.bAutoClose && (Con.bUWindowActive || Con.IsInState('UWindow')))
	{
		Con.CloseUWindow();
		Con.DDLog("WIN", "closed a window opened by the demo");
	}
	ScanScores();
	UpdatePawnCache();
	UpdateHud();
	ApplyRamp(false);
	S = Spec();
	if (bProbe && (S == None || !S.bSeeking))
		Probe();
	if (bBeamLog && (S == None || !S.bSeeking))
		BeamLog();              // before BeamFix: logs the actors as the demo delivers them
	if ((bRich || bNoGore) && (S == None || !S.bSeeking))
		ActorPass();
	if (bBeamFix)
		BeamFix();
	if (bFlagFix)
		HoldTrack();
	if (bFlagFix && (S == None || !S.bSeeking))
		FlagFix(DeltaTime);
	if (bSolid && (S == None || !S.bSeeking))
		SolidFix();
	if (bEmpty && (S == None || !S.bSeeking))
		EmptyTick();
	if (GoneN > 0 && (S == None || !S.bSeeking))
		GoneTick();
	if (bRich && (S == None || !S.bSeeking))
	{
		if (!bBasesLogged)
			LogBases();
		PosAccum += DeltaTime;
		if (PosAccum >= PosInterval)
		{
			PosAccum = 0;
			LogPids();
			LogPositions();
		}
	}
	if (bCensus)
	{
		CensusAccum += DeltaTime;
		if (CensusAccum > 0.05) { CensusAccum = 0; Census(); }
	}
	Accum += DeltaTime;
	if (Accum >= ReportInterval)
	{
		Accum = 0;
		ReportState("STATE");
	}
}

defaultproperties
{
	ReportInterval=0.5
	PosInterval=0.25
	bBeamFix=True
	LastAimed=-100
	bFlagFix=True
	RemoteRole=ROLE_None
	bAlwaysTick=True
}
