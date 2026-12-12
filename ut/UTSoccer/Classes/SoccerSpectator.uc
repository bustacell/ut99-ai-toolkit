//=============================================================================
// SoccerSpectator - Pro TV Broadcast Camera Director!
//   Mode 0 = TV BROADCAST (Default Auto-Director):
//     - Silky-smooth lateral panning gantry rail so attacking goal + stands
//       are always framed cleanly when play enters either half!
//     - Instant Slow-Mo Goal Replay (MatchPhase == 8):
//         * Variant 0: Behind-the-Goal Net Cam (ball rockets toward lens!)
//         * Variant 1: Low Pitchside Corner Reverse Diagonal Cam!
//     - Over-the-shoulder Penalty Cam (MatchPhase == 6/7 Penalty)
//     - Sweeping Scorer Celebration Zoom (MatchPhase == 3)
//   Mode 1 = WIDE FULL-PITCH (BOTH goals + entire stadium visible at once!)
//   Mode 2 = SPIDERCAM (Low dynamic pitch-level action tracking)
//   Mode 3 = BEHIND GOAL (Classic end-to-end angle behind the active goal)
//   Mode 4 = FREE CAM (Fly freely around the stadium)
//=============================================================================
class SoccerSpectator extends CHSpectator;

var SoccerGame SGame;
var SoccerBall Ball;
var int CamMode;
var string CamModeLabel;
var float CamToastTimer;
var vector SmoothCamPos;
var vector SmoothLookAt;
var rotator SmoothCamRot;
var bool bCamInit;
var int PrevMatchPhase;
var bool bCleanHUD;
var vector LastScorerCamPos;
// Close-up director (TV mode): hard cuts to a tight shot of one player so the UT models are seen up close
var SoccerBot CloseTarget;
var float CloseTimer;
var float NextIsoTime;
var int CloseKind;          // 0 kick-off taker, 1 set-piece taker, 2 ball carrier (ISO cam)
var int ClosePhaseSeen;
var bool bWasShotCam;

function PostBeginPlay()
{
	Super.PostBeginPlay();
	bBehindView = false;
	bShowScores = false;
	FOVAngle = 74.0;
	CamMode = 0;
	CamModeLabel = "TV BROADCAST";
	NextIsoTime = 8.0;
	ClosePhaseSeen = -1;
	SmoothCamPos = vect(0, 1620, 710);
	SmoothLookAt = vect(0, -60, 40);
	SmoothCamRot = rotator(SmoothLookAt - SmoothCamPos);
	SmoothCamRot.Roll = 0;
	SetLocation(SmoothCamPos);
	ViewRotation = SmoothCamRot;
	SetRotation(SmoothCamRot);
}

function string GetModeName(int M)
{
	switch (M)
	{
		case 0:  return "TV BROADCAST";
		case 1:  return "WIDE FULL-PITCH";
		case 2:  return "SPIDERCAM";
		case 3:  return "BEHIND GOAL";
		default: return "FREE CAM";
	}
}

exec function Fire(optional float F)
{
	CamMode = (CamMode + 1) % 5;
	CamModeLabel = GetModeName(CamMode);
	CamToastTimer = 2.0;
}

exec function AltFire(optional float F)
{
	CamMode = 0;
	CamModeLabel = GetModeName(0);
	CamToastTimer = 2.0;
}

// Release a held pre-match flyover (?WaitGo=1), used by the recording script once OBS records
exec function SocGo()
{
	FindMatchActors();
	if (SGame != None)
		SGame.ReleaseIntro();
}

exec function ToggleHUD()
{
	bCleanHUD = !bCleanHUD;
}

// Photo mode: a fixed camera for screenshots and map review.
//   soccam X Y Z LookX LookY LookZ [FOV]   (soccam off -> back to the TV director)
exec function SocCam(string S)
{
	local string P[7];
	local int i, n;

	if (S ~= "off" || S == "")
	{
		CamMode = 0;
		CamModeLabel = GetModeName(0);
		return;
	}
	for (i = 0; i < 7; i++)
	{
		S = Trim(S);
		n = InStr(S, " ");
		if (n < 0) { P[i] = S; S = ""; }
		else { P[i] = Left(S, n); S = Mid(S, n + 1); }
	}
	SmoothCamPos.X = float(P[0]); SmoothCamPos.Y = float(P[1]); SmoothCamPos.Z = float(P[2]);
	SmoothLookAt.X = float(P[3]); SmoothLookAt.Y = float(P[4]); SmoothLookAt.Z = float(P[5]);
	FOVAngle = 90.0;
	if (P[6] != "")
		FOVAngle = FClamp(float(P[6]), 20.0, 140.0);
	DesiredFOV = FOVAngle;
	DefaultFOV = FOVAngle;
	SmoothCamRot = rotator(SmoothLookAt - SmoothCamPos);
	SmoothCamRot.Roll = 0;
	SetLocation(SmoothCamPos);
	ViewRotation = SmoothCamRot;
	SetRotation(SmoothCamRot);
	CamMode = 5;
	CamModeLabel = "PHOTO";
}

function string Trim(string S)
{
	while (Left(S, 1) == " ")
		S = Mid(S, 1);
	return S;
}

function FindMatchActors()
{
	if (SGame == None)
		SGame = SoccerGame(Level.Game);
	if (SGame != None && Ball == None)
		Ball = SGame.Ball;
}

event PlayerCalcView(out actor ViewActor, out vector CameraLocation, out rotator CameraRotation)
{
	if (CamMode == 4)
	{
		Super.PlayerCalcView(ViewActor, CameraLocation, CameraRotation);
		return;
	}
	ViewActor = Self;
	CameraLocation = SmoothCamPos;
	CameraRotation = SmoothCamRot;
}

// Nearest outfield-or-keeper bot of Team to Spot (Team -1 = any side)
function SoccerBot NearestBot(int Team, vector Spot)
{
	local int i;
	local float D, Best;
	local SoccerBot B, Pick;

	Best = 1000000.0;
	for (i = 0; i < SGame.SoccerBotCount; i++)
	{
		B = SGame.AllBots[i];
		if (B == None || B.bEliminated || B.bHidden || (Team >= 0 && B.TeamNum != Team))
			continue;
		D = VSize((B.Location - Spot) * vect(1, 1, 0));
		if (D < Best)
		{
			Best = D;
			Pick = B;
		}
	}
	return Pick;
}

// Decides when to cut to a close-up. Returns true on the frame a close-up starts or ends (a hard cut).
function bool UpdateCloseUp(float dt)
{
	local bool bWas, bCut;
	local int Ph;

	bWas = (CloseTarget != None && CloseTimer > 0.0);
	Ph = SGame.MatchPhase;
	if (CloseTimer > 0.0)
		CloseTimer -= dt;
	NextIsoTime -= dt;

	if (Ph != ClosePhaseSeen)
	{
		CloseTimer = 0.0;
		// kick-off: the taker in the centre circle, face on
		if (Ph == 1 && SGame.PhaseTimer >= 1.1)
		{
			CloseTarget = NearestBot(SGame.KickoffTeam, vect(0, 0, 0));
			CloseKind = 0;
			CloseTimer = FMin(1.7, SGame.PhaseTimer * 0.8);
		}
		// throw-in, goal kick, free kick, offside: whoever takes it (corners and penalties keep their wide shots)
		else if (Ph == 6 && (SGame.SetPieceType == 1 || SGame.SetPieceType == 3 || SGame.SetPieceType == 4))
		{
			CloseTarget = NearestBot(SGame.SetPieceTeam, SGame.SetPieceSpot);
			CloseKind = 1;
			CloseTimer = SGame.PhaseTimer * 0.85;
		}
		ClosePhaseSeen = Ph;
	}
	// live play: now and then an ISO cam on the player on the ball, away from the boxes (goals get replays)
	if (Ph == 2 && CloseTimer <= 0.0 && NextIsoTime <= 0.0 && Ball.Holder != None
		&& Abs(Ball.Location.X) < 1250.0 && VSize(Ball.Holder.Velocity) > 120.0)
	{
		CloseTarget = Ball.Holder;
		CloseKind = 2;
		CloseTimer = 2.4 + FRand() * 0.8;
		NextIsoTime = 11.0 + FRand() * 7.0;
	}
	if (CloseKind == 2 && CloseTimer > 0.0 && (Ph != 2 || Ball.Holder != CloseTarget || Abs(Ball.Location.X) > 1450.0))
		CloseTimer = 0.0;
	if (CloseTarget != None && (CloseTarget.bEliminated || CloseTarget.bHidden))
		CloseTimer = 0.0;

	bCut = (bWas != (CloseTarget != None && CloseTimer > 0.0));
	return bCut;
}

// A tight shot of CloseTarget from in front and slightly to the camera side, at chest height
function CloseUpShot(out vector TargetCam, out vector TargetLook, out float TargetFOV)
{
	local vector P, Fwd, Side;
	local float Dist;

	P = CloseTarget.Location;
	if (CloseKind == 2 && VSize(CloseTarget.Velocity * vect(1, 1, 0)) > 60.0)
		Fwd = Normal(CloseTarget.Velocity * vect(1, 1, 0));
	else
		Fwd = vector(CloseTarget.Rotation) * vect(1, 1, 0);
	if (VSize(Fwd) < 0.1)
		Fwd = vect(0, 1, 0);
	Fwd = Normal(Fwd);
	Side = Normal(vect(0, 0, 1) cross Fwd);
	if (Side.Y < 0.0)
		Side = -Side;            // lean toward the main-camera side, never into the far wall
	if (CloseKind == 2)
		Dist = 250.0;
	else
		Dist = 175.0;
	TargetCam = P + Fwd * Dist + Side * (Dist * 0.42) + vect(0, 0, 22);
	TargetCam.X = FClamp(TargetCam.X, -1760.0, 1760.0);   // stay over the pitch: boards stand close on some maps
	TargetCam.Y = FClamp(TargetCam.Y, -1120.0, 1120.0);
	TargetCam.Z = FMax(TargetCam.Z, 50.0);
	TargetLook = P + vect(0, 0, 18) + Fwd * 30.0;
	if (CloseKind == 2)
		TargetFOV = 54.0;
	else
		TargetFOV = 46.0;
}

// Driven every frame from SoccerGame.Tick (immune to PlayerPawn state CheatFlying shadowing!)
function UpdateBroadcastCam(float DeltaTime)
{
	local float dt, BallX, BallY, ZoomIn, TargetFOV, AD, BlendPos, BlendLook, GSide;
	local vector TargetCam, TargetLook, AimVec, CelebPos;
	local rotator AimRot;
	local bool bHardCut;

	FindMatchActors();

	dt = FMin(DeltaTime, 0.05);
	if (CamToastTimer > 0.0)
		CamToastTimer = FMax(0.0, CamToastTimer - dt);

	if (CamMode >= 4 || Ball == None || SGame == None)
		return;

	BallX = Ball.Location.X;
	BallY = Ball.Location.Y;
	BlendPos = 3.2;
	BlendLook = 5.6;
	bHardCut = false;

	// Instant TV hard-cut into/out of Slow-Mo Replay or Penalty Shootout!
	if ((SGame.MatchPhase == 8 && PrevMatchPhase != 8) || (PrevMatchPhase == 8 && SGame.MatchPhase != 8)
		|| ((SGame.MatchPhase == 9 || SGame.MatchPhase == 10) && PrevMatchPhase != 9 && PrevMatchPhase != 10)
		|| (SGame.MatchPhase == 11) != (PrevMatchPhase == 11))
		bHardCut = true;
	PrevMatchPhase = SGame.MatchPhase;

	if (CamMode == 0 && UpdateCloseUp(dt))
		bHardCut = true;
	if (CamMode == 0 && (SGame.ShotCamTimer > 0.0 && SGame.MatchPhase == 2) != bWasShotCam)
	{
		bWasShotCam = !bWasShotCam;
		bHardCut = true;
		if (bWasShotCam)
			CloseTimer = 0.0;
	}

	if (CamMode == 0 && bWasShotCam)
	{
		// LIVE GOAL-LINE CAM: low behind the net, the shot comes at the lens in slow motion
		GSide = float(SGame.ShotCamSide);
		TargetCam = vect(1, 0, 0) * (GSide * 1990.0) + vect(0, 1, 0) * FClamp(BallY * 0.3 + 140.0, -260.0, 260.0) + vect(0, 0, 105.0);
		TargetLook = Ball.Location + vect(0, 0, 20.0);
		TargetFOV = 58.0;
		BlendPos = 6.0;
		BlendLook = 16.0;
	}
	else if (CamMode == 0 && CloseTarget != None && CloseTimer > 0.0)
	{
		CloseUpShot(TargetCam, TargetLook, TargetFOV);
		BlendPos = 10.0;
		BlendLook = 14.0;
	}
	else if (CamMode == 0)
	{
		// 0. PRE-MATCH STADIUM FLYOVER CRANE SWEEP (Phase 0)!
		if (SGame.MatchPhase == 0)
		{
			AD = SGame.IntroProgress;
			AD = AD * AD * (3.0 - 2.0 * AD);  // SmoothStep
			TargetCam = vect(-1350, 1540, 960) + (vect(0, 1620, 710) - vect(-1350, 1540, 960)) * AD;
			TargetLook = vect(-600, -450, 220) + (vect(0, -60, 40) - vect(-600, -450, 220)) * AD;
			TargetFOV = 86.0 - 8.0 * AD;
			BlendPos = 6.0;
			BlendLook = 6.0;
		}
		// 0a. STARTING LINE-UPS: a slow dolly at chest height past both sides, faces to camera
		else if (SGame.MatchPhase == 11)
		{
			AD = SGame.LineupProgress;
			AD = AD * AD * (3.0 - 2.0 * AD) * 0.5 + AD * 0.5;   // gentle start and stop, steady middle
			TargetCam = vect(1, 0, 0) * (-1240.0 + 2480.0 * AD) + vect(0, 465, 78);
			TargetLook = vect(1, 0, 0) * (-1240.0 + 2480.0 * AD + 35.0) + vect(0, 260, 58);
			TargetFOV = 52.0;
			BlendPos = 9.0;
			BlendLook = 12.0;
		}
		// 0b. PENALTY SHOOTOUT OVER-THE-SHOULDER CAM (Phases 9 & 10)!
		else if (SGame.MatchPhase == 9 || SGame.MatchPhase == 10)
		{
			TargetCam = vect(-1030, 78, 178);
			TargetLook = vect(-1800, 0, 82);
			TargetFOV = 66.0;
			BlendPos = 6.0;
			BlendLook = 8.0;
		}
		// 1. INSTANT SLOW-MO GOAL REPLAY CAMERAS (Phase 8)!
		else if (SGame.MatchPhase == 8)
		{
			GSide = float(SGame.LastGoalSide);
			if (GSide == 0.0) GSide = 1.0;

			// Phase B of Replay: once the ball crosses the line, swing the slow-mo camera
			// onto the fleeing scorer to watch XAN'S SHOCK COMBO vaporize them!!
			if (SGame.LastScorer != None && SGame.CurReplayTime >= SGame.ReplayGoalTimestamp + 0.35)
			{
				if (!SGame.LastScorer.bHidden)
					CelebPos = SGame.LastScorer.Location;
				else if (SGame.bReplayHasRevenge)
					CelebPos = SGame.ReplayRevengePos;
				else
					CelebPos = LastScorerCamPos;
				LastScorerCamPos = CelebPos;

				TargetCam = vect(1, 0, 0) * FClamp(CelebPos.X * 0.72 + GSide * 380.0, -1650.0, 1650.0)
					+ vect(0, 1, 0) * FClamp(CelebPos.Y + 620.0, -980.0, 1180.0)
					+ vect(0, 0, 265.0);
				TargetLook = CelebPos + vect(0, 0, 38.0);
				TargetFOV = 60.0;
				BlendPos = 4.5;
				BlendLook = 8.5;
			}
			else if (SGame.ReplayCamVariant == 2)
			{
				// HEADER: side-on, low, at goal-mouth height - the jump and the flick both read
				TargetCam = vect(1, 0, 0) * (GSide * 1540.0) + vect(0, 1, 0) * (FClamp(BallY, -420.0, 420.0) + 560.0) + vect(0, 0, 72.0);
				TargetLook = vect(1, 0, 0) * (GSide * 1740.0) + vect(0, 1, 0) * (BallY * 0.6) + vect(0, 0, 88.0);
				TargetFOV = 56.0;
				BlendPos = 3.0;
				BlendLook = 7.0;
			}
			else if (SGame.ReplayCamVariant == 3)
			{
				// LONG RANGE: ride behind the ball on its way in
				AimVec = (vect(1, 0, 0) * (GSide * 1800.0) - Ball.Location) * vect(1, 1, 0);
				if (VSize(AimVec) < 1.0)
					AimVec = vect(1, 0, 0) * GSide;
				AimVec = Normal(AimVec);
				TargetCam = Ball.Location - AimVec * 340.0 + vect(0, 1, 0) * 150.0 + vect(0, 0, 120.0);
				TargetCam.X = FClamp(TargetCam.X, -1760.0, 1760.0);
				TargetCam.Y = FClamp(TargetCam.Y, -1120.0, 1120.0);
				TargetLook = Ball.Location + AimVec * 260.0 + vect(0, 0, 30.0);
				TargetFOV = 64.0;
				BlendPos = 6.0;
				BlendLook = 9.0;
			}
			else if (SGame.ReplayCamVariant == 0)
			{
				// BEHIND-THE-GOAL NET CAM: elevated above crossbar & aimed out across the penalty box
				// so goal + Xan's Shock Combo + fleeing scorer stay cleanly framed (never stares down into net!)
				TargetCam = vect(1, 0, 0) * (GSide * 2140.0) + vect(0, 1, 0) * FClamp(BallY * 0.35, -240.0, 240.0) + vect(0, 0, 275.0);
				if (GSide > 0.0)
					TargetLook.X = FMin(BallX * 0.65 + 540.0, 1480.0);
				else
					TargetLook.X = FMax(BallX * 0.65 - 540.0, -1480.0);
				TargetLook.Y = FClamp(BallY * 0.65, -420.0, 420.0);
				TargetLook.Z = 68.0;
				TargetFOV = 70.0;
				BlendPos = 4.0;
				BlendLook = 7.5;
			}
			else
			{
				// LOW PITCHSIDE CORNER REVERSE CAM: dramatic diagonal sweep across the box & goal mouth!
				TargetCam = vect(1, 0, 0) * (GSide * 1840.0) + vect(0, 1, 0) * 780.0 + vect(0, 0, 175.0);
				TargetLook = vect(1, 0, 0) * (BallX * 0.55 + GSide * 810.0) + vect(0, 1, 0) * (BallY * 0.65) + vect(0, 0, 48.0);
				TargetFOV = 66.0;
				BlendPos = 3.5;
				BlendLook = 8.0;
			}
		}
		// 2. PENALTY KICK OVER-THE-SHOULDER CAM!
		else if ((SGame.MatchPhase == 6 && SGame.SetPieceType == 5) || SGame.MatchPhase == 7)
		{
			AD = SGame.TeamAttackDir(SGame.SetPieceTeam);
			TargetCam = vect(1, 0, 0) * (SGame.SetPieceSpot.X - AD * 390.0) + vect(0, 1, 0) * 65.0 + vect(0, 0, 165.0);
			TargetLook = vect(1, 0, 0) * (AD * 1800.0) + vect(0, 0, 72.0);
			TargetFOV = 68.0;
			BlendPos = 6.5;
			BlendLook = 9.0;
		}
		// 3. GOAL CELEBRATION / XAN REVENGE SHOCK COMBO TRACKING!
		else if (SGame.MatchPhase == 3 && SGame.LastScorer != None)
		{
			if (!SGame.LastScorer.bEliminated)
				LastScorerCamPos = SGame.LastScorer.Location;
			CelebPos = LastScorerCamPos;
			// low and close: the scorer fills a third of the frame, the stands behind
			TargetCam = CelebPos + vect(0, 1, 0) * 380.0 + vect(1, 0, 0) * (-FClamp(CelebPos.X, -1.0, 1.0) * 160.0) + vect(0, 0, 90.0);
			TargetCam.X = FClamp(TargetCam.X, -1760.0, 1760.0);
			TargetCam.Y = FClamp(TargetCam.Y, -1120.0, 1120.0);
			TargetLook = CelebPos + vect(0, 0, 34.0);
			TargetFOV = 54.0;
			BlendPos = 4.5;
			BlendLook = 7.0;
		}
		// 4. CORNER KICK BOX FRAMING!
		else if (SGame.MatchPhase == 6 && SGame.SetPieceType == 2)
		{
			AD = SGame.TeamAttackDir(SGame.SetPieceTeam);
			TargetCam = vect(1, 0, 0) * (AD * 980.0) + vect(0, 1, 0) * 1420.0 + vect(0, 0, 600.0);
			TargetLook = vect(1, 0, 0) * (AD * 1580.0) + vect(0, 1, 0) * (SGame.SetPieceSpot.Y * 0.25) + vect(0, 0, 50.0);
			TargetFOV = 74.0;
			BlendPos = 4.2;
		}
		// 5. LIVE TV BROADCAST GANTRY RAIL: smoothly pans with ball X so attacking goal is always in view!
		else
		{
			ZoomIn = FClamp((Abs(BallX) - 700.0) * 0.16, 0.0, 165.0);
			TargetCam.X = FClamp(BallX * 0.68, -1180.0, 1180.0);
			TargetCam.Y = 1620.0 + BallY * 0.14 - ZoomIn * 0.45;
			TargetCam.Z = 710.0 - ZoomIn * 0.38;

			// Smooth predictive look-ahead toward the goal being attacked
			TargetLook.X = FClamp(BallX * 0.94 + Ball.BallVel.X * 0.20, -1760.0, 1760.0);
			TargetLook.Y = FClamp(BallY * 0.68, -840.0, 840.0);
			TargetLook.Z = 40.0 + FClamp(Ball.Location.Z * 0.35, 0.0, 90.0);
			TargetFOV = 78.0 - ZoomIn * 0.03;
			if (SGame.bFinalMinutes)
				TargetFOV -= 8.0;    // tighter in a close finish
		}
	}
	else if (CamMode == 1)
	{
		// WIDE FULL-PITCH STADIUM CAM: shows BOTH goals + all 22 players + full stadium simultaneously!
		TargetCam = vect(0, 1860, 980) + vect(1, 0, 0) * (BallX * 0.06);
		TargetLook = vect(0, -140, 20) + vect(1, 0, 0) * (BallX * 0.08);
		TargetFOV = 104.0;
		BlendPos = 4.0;
	}
	else if (CamMode == 2)
	{
		// LOW SPIDERCAM: sweeping action tracking close to the grass
		TargetCam.X = FClamp(BallX * 0.86, -1550.0, 1550.0);
		TargetCam.Y = 960.0 + BallY * 0.35;
		TargetCam.Z = 330.0;
		TargetLook = Ball.Location + vect(0, 0, 36);
		TargetFOV = 82.0;
	}
	else
	{
		// BEHIND GOAL END-TO-END CAM: sits behind the goal the ball is closer to
		if (BallX >= 0.0) GSide = 1.0;
		else GSide = -1.0;
		TargetCam = vect(1, 0, 0) * (GSide * 2040.0) + vect(0, 1, 0) * (BallY * 0.25) + vect(0, 0, 280.0);
		TargetLook = Ball.Location + vect(0, 0, 36.0);
		TargetFOV = 78.0;
		BlendPos = 3.0;
	}

	// operator feel: a slow, small drift on the aim of the live cameras (never on replays or photo mode)
	if (CamMode == 0 && SGame.MatchPhase != 8 && SGame.MatchPhase != 11)
	{
		AD = Level.TimeSeconds;
		TargetLook += vect(0, 0, 1) * (Sin(AD * 0.83) * 6.0 + Sin(AD * 2.1) * 2.0)
			+ vect(1, 0, 0) * (Sin(AD * 0.61 + 1.3) * 9.0 + Sin(AD * 1.7) * 2.5);
	}

	if (!bCamInit || bHardCut)
	{
		SmoothCamPos = TargetCam;
		SmoothLookAt = TargetLook;
		bCamInit = true;
	}
	else
	{
		SmoothCamPos = SmoothCamPos + (TargetCam - SmoothCamPos) * FMin(1.0, dt * BlendPos);
		SmoothLookAt = SmoothLookAt + (TargetLook - SmoothLookAt) * FMin(1.0, dt * BlendLook);
	}

	SetLocation(SmoothCamPos);
	AimVec = SmoothLookAt - SmoothCamPos;
	if (VSize(AimVec) > 1.0)
	{
		AimRot = rotator(AimVec);
		AimRot.Roll = 0;
		SmoothCamRot = AimRot;
		ViewRotation = AimRot;
		SetRotation(AimRot);
	}
	if (bHardCut)
		FOVAngle = TargetFOV;
	else
		FOVAngle = FOVAngle + (TargetFOV - FOVAngle) * FMin(1.0, dt * 4.0);
	DesiredFOV = FOVAngle;
	DefaultFOV = FOVAngle;
}

defaultproperties
{
	bCollideWorld=False
	bCollideActors=False
	bBlockActors=False
	bBlockPlayers=False
	FOVAngle=74.0
}
