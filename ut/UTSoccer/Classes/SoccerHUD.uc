//=============================================================================
// SoccerHUD - Pro TV Broadcast Graphics Overlay:
//   - Sleek Bundesliga-style top-left scorebug with bevel highlights & live tag
//   - Pro Lower-Third GOAL! broadcast graphic (unobstructed pitch & celebration)
//   - Cinema Instant Slow-Mo Replay letterbox + pulsing gold REPLAY badge
//   - Slim upper-center set-piece / save broadcast toast pills
//   - Overhead ball-carrier chevron + shadow-backed nameplate
//   - Top-right Yellow Card booking popup & Camera Mode toast
//   - Pro Full-Time Match Center with visual horizontal stat comparison bars
//=============================================================================
class SoccerHUD extends ChallengeHUD;

var SoccerGame SGame;
var float BugScale;
var float BugBottom;      // lower edge of the scorebug (replay pill sits under it)
var float PanelFade, PanelSlide;   // UT face panel animation

simulated function PostRender(canvas C)
{
	local PlayerPawn P;

	bHideStatus = true;
	bHideAllWeapons = true;
	bHideAmmo = true;
	bHideTeamInfo = true;
	bHideFrags = true;
	bHideFaces = true;
	bHideHUD = false;
	P = PlayerPawn(Owner);
	if (P != None)
		P.bShowScores = false;

	if (SGame == None && Level != None)
		SGame = SoccerGame(Level.Game);
	if (SGame == None)
		return;
	if (SoccerSpectator(Owner) != None && SoccerSpectator(Owner).bCleanHUD)
		return;

	C.Reset();

	// Pre-Match Stadium Flyover & Starting XI Lineup Graphic (Phase 0)
	if (SGame.MatchPhase == 0)
	{
		DrawLineupIntro(C);
		return;
	}

	if (SGame.MatchPhase == 11)
	{
		DrawLineupWalk(C);
		return;
	}

	// Cinema letterbox bars during Instant Slow-Mo Goal Replay (Phase 8)
	if (SGame.MatchPhase == 8)
		DrawReplayChrome(C);
	else if (SGame.MatchPhase != 9 && SGame.MatchPhase != 10)
		DrawCarrierOverheadMarker(C);

	DrawScorebug(C);
	DrawKillFeed(C);
	DrawYellowCardFlash(C);
	DrawCamModeToast(C);

	if (SGame.MatchPhase == 9 || SGame.MatchPhase == 10)
	{
		DrawShootoutBoard(C);
	}
	else if (SGame.MatchPhase != 8)
	{
		DrawBallCarrierTag(C);
		DrawPitchRadar(C);
	}

	if (SGame.MatchPhase == 5)
		DrawFullTimeCard(C);
	else if (SGame.GoalCardTimer > 0.0 && SGame.GoalCardScorer != "")
		DrawGoalLowerThird(C);
	else if (SGame.BannerTimer > 0.0 && SGame.BannerTitle != "")
		DrawBroadcastToast(C);
}

simulated function DrawStatus(Canvas Canvas) {}
simulated function DrawAmmo(Canvas Canvas) {}
simulated function DrawFragCount(Canvas Canvas) {}
simulated function DrawGameSynopsis(Canvas Canvas) {}
simulated function DrawWeapons(Canvas Canvas) {}
simulated function DrawMOTD(Canvas Canvas) {}
simulated function DisplayProgressMessage(canvas Canvas) {}
simulated function bool DrawIdentifyInfo(canvas Canvas) { return false; }

simulated function FillRect(Canvas C, float X, float Y, float W, float H, byte R, byte G, byte B, optional bool bTrans)
{
	if (W <= 0.0 || H <= 0.0)
		return;
	if (bTrans)
		C.Style = ERenderStyle.STY_Translucent;
	else
		C.Style = ERenderStyle.STY_Normal;
	C.DrawColor.R = R; C.DrawColor.G = G; C.DrawColor.B = B;
	C.SetPos(X, Y);
	C.DrawTile(Texture'Engine.WhiteTexture', W, H, 0, 0, 1, 1);
}

simulated function DrawOutlineRect(Canvas C, float X, float Y, float W, float H, float T, byte R, byte G, byte B)
{
	FillRect(C, X, Y, W, T, R, G, B, false);
	FillRect(C, X, Y + H - T, W, T, R, G, B, false);
	FillRect(C, X, Y, T, H, R, G, B, false);
	FillRect(C, X + W - T, Y, T, H, R, G, B, false);
}

// Layered sleek dark broadcast panel with subtle top sheen & drop shadow
simulated function DrawProPanel(Canvas C, float X, float Y, float W, float H)
{
	FillRect(C, X + 3, Y + 3, W, H, 6, 8, 12, false);          // crisp drop shadow
	FillRect(C, X, Y, W, H, 14, 18, 28, false);                // deep slate body
	FillRect(C, X, Y, W, H * 0.42, 22, 28, 42, false);         // upper metallic sheen
	FillRect(C, X, Y, W, 2, 58, 68, 92, false);                // crisp top specular edge
}

simulated function DrawCenteredText(Canvas C, string S, float CX, float CY, byte R, byte G, byte B)
{
	local float XL, YL;
	C.StrLen(S, XL, YL);
	C.Style = ERenderStyle.STY_Normal;
	C.DrawColor.R = 8; C.DrawColor.G = 8; C.DrawColor.B = 12;
	C.SetPos(CX - XL * 0.5 + 1.5, CY - YL * 0.5 + 1.5);
	C.DrawText(S, false);
	C.DrawColor.R = R; C.DrawColor.G = G; C.DrawColor.B = B;
	C.SetPos(CX - XL * 0.5, CY - YL * 0.5);
	C.DrawText(S, false);
}

simulated function DrawTextPlainCentered(Canvas C, string S, float CX, float CY)
{
	local float XL, YL;
	C.StrLen(S, XL, YL);
	C.SetPos(CX - XL * 0.5, CY - YL * 0.5);
	C.DrawText(S, false);
}

simulated function bool ProjectWorld(Canvas C, vector CamLoc, rotator CamRot, float Fov, vector P, out float SX, out float SY)
{
	local vector X, Y, Z, D;
	local float Depth, F;

	GetAxes(CamRot, X, Y, Z);
	D = P - CamLoc;
	Depth = D dot X;
	if (Depth < 30.0)
		return false;
	F = (C.ClipX * 0.5) / Tan(Fov * 0.5 * 0.0174533);
	SX = C.ClipX * 0.5 + (D dot Y) / Depth * F;
	SY = C.ClipY * 0.5 - (D dot Z) / Depth * F;
	return SX > 20 && SX < (C.ClipX - 20) && SY > 20 && SY < (C.ClipY - 20);
}

// ============================================================================
// Pre-Match Starting XI Broadcast Lineups (Phase 0 Flyover)
// ============================================================================
simulated function DrawLineupIntro(Canvas C)
{
	local float ColW, ColH, Y0, LX, RX, CX, RowY;
	local int i, RowL, RowR;
	local SoccerBot B;

	CX = C.ClipX * 0.5;
	// Top center match title header
	DrawProPanel(C, CX - 260, 26, 520, 68);
	FillRect(C, CX - 260, 26, 260, 5, SGame.ClubR[0], SGame.ClubG[0], SGame.ClubB[0], false);
	FillRect(C, CX, 26, 260, 5, SGame.ClubR[1], SGame.ClubG[1], SGame.ClubB[1], false);
	C.Font = MyFonts.GetBigFont(C.ClipX);
	DrawCenteredText(C, SGame.ClubFullName[0] $ "  vs  " $ SGame.ClubFullName[1], CX, 50, 255, 255, 255);
	C.Font = MyFonts.GetSmallFont(C.ClipX);
	if (InStr(Caps(Level.GetURLMap()), "DECK16") >= 0)
		DrawCenteredText(C, "STARTING LINEUPS  *  UT99 SHOCK SOCCER  *  DECK 16][ FOUNDRY", CX, 76, 120, 255, 130);
	else
		DrawCenteredText(C, "STARTING LINEUPS  *  UT99 SHOCK SOCCER  *  11v11 ARENA", CX, 76, 255, 224, 72);

	// Left (Home XI) & Right (Away XI) sleek side lineup cards
	ColW = 248.0;
	ColH = 304.0;
	Y0 = C.ClipY * 0.24;
	LX = C.ClipX * 0.032;
	RX = C.ClipX * 0.968 - ColW;

	DrawProPanel(C, LX, Y0, ColW, ColH);
	FillRect(C, LX, Y0, ColW, 34, SGame.ClubR[0], SGame.ClubG[0], SGame.ClubB[0], false);
	DrawProPanel(C, RX, Y0, ColW, ColH);
	FillRect(C, RX, Y0, ColW, 34, SGame.ClubR[1], SGame.ClubG[1], SGame.ClubB[1], false);

	C.Font = MyFonts.GetMediumFont(C.ClipX);
	C.Style = ERenderStyle.STY_Normal;
	C.DrawColor.R = SGame.ClubTxtR[0]; C.DrawColor.G = SGame.ClubTxtG[0]; C.DrawColor.B = SGame.ClubTxtB[0];
	DrawTextPlainCentered(C, SGame.TeamNameRed $ "  STARTING XI", LX + ColW * 0.5, Y0 + 17);
	C.DrawColor.R = SGame.ClubTxtR[1]; C.DrawColor.G = SGame.ClubTxtG[1]; C.DrawColor.B = SGame.ClubTxtB[1];
	DrawTextPlainCentered(C, SGame.TeamNameBlue $ "  STARTING XI", RX + ColW * 0.5, Y0 + 17);

	C.Font = MyFonts.GetSmallFont(C.ClipX);
	RowL = 0;
	RowR = 0;
	for (i = 0; i < SGame.SoccerBotCount; i++)
	{
		B = SGame.AllBots[i];
		if (B == None)
			continue;
		if (B.TeamNum == 0)
		{
			RowY = Y0 + 48 + RowL * 23;
			DrawCenteredText(C, "#" $ B.SquadNumber $ "  " $ B.DisplayName $ "  (" $ B.RoleTag $ ")", LX + ColW * 0.5, RowY, 240, 244, 252);
			RowL++;
		}
		else
		{
			RowY = Y0 + 48 + RowR * 23;
			DrawCenteredText(C, "#" $ B.SquadNumber $ "  " $ B.DisplayName $ "  (" $ B.RoleTag $ ")", RX + ColW * 0.5, RowY, 240, 244, 252);
			RowR++;
		}
	}
}

// ============================================================================
// Penalty Shootout Broadcast Pip Scoreboard (Phases 9 & 10)
// ============================================================================
simulated function DrawShootoutBoard(Canvas C)
{
	local float W, H, X, Y, CX, PipX;
	local int i, ShowSlots;
	local byte St;

	ShowSlots = Max(5, Max(SGame.ShootoutTaken[0], SGame.ShootoutTaken[1]));
	ShowSlots = Min(ShowSlots, 10);
	W = 580.0;
	H = 74.0;
	X = (C.ClipX - W) * 0.5;
	Y = C.ClipY - H - 26.0;
	CX = X + W * 0.5;

	DrawProPanel(C, X, Y, W, H);
	FillRect(C, X, Y, W, 4, 250, 212, 45, false);

	C.Font = MyFonts.GetSmallFont(C.ClipX);
	if (ShowSlots > 5)
		DrawCenteredText(C, "PENALTY SHOOTOUT  *  SUDDEN DEATH", CX, Y + 16, 255, 224, 72);
	else
		DrawCenteredText(C, "PENALTY SHOOTOUT  *  BEST OF FIVE", CX, Y + 16, 255, 224, 72);

	// Center shootout tally
	FillRect(C, CX - 48, Y + 28, 96, 36, 10, 14, 22, false);
	C.Font = MyFonts.GetBigFont(C.ClipX);
	DrawCenteredText(C, SGame.ShootoutScore[0] $ " - " $ SGame.ShootoutScore[1], CX, Y + 46, 255, 240, 110);

	// Home club badge + pips (left of center)
	FillRect(C, X + 14, Y + 30, 62, 32, SGame.ClubR[0], SGame.ClubG[0], SGame.ClubB[0], false);
	C.Font = MyFonts.GetMediumFont(C.ClipX);
	C.Style = ERenderStyle.STY_Normal;
	C.DrawColor.R = SGame.ClubTxtR[0]; C.DrawColor.G = SGame.ClubTxtG[0]; C.DrawColor.B = SGame.ClubTxtB[0];
	DrawTextPlainCentered(C, SGame.TeamNameRed, X + 45, Y + 46);

	for (i = 0; i < ShowSlots; i++)
	{
		PipX = X + 90 + i * 24;
		St = SGame.ShootoutHist0[i];
		if (St == 1)
			FillRect(C, PipX, Y + 37, 16, 18, 42, 218, 96, false);   // SCORED (green)
		else if (St == 2)
			FillRect(C, PipX, Y + 37, 16, 18, 232, 48, 52, false);   // MISSED/SAVED (red)
		else
			FillRect(C, PipX, Y + 37, 16, 18, 46, 54, 72, false);    // UPCOMING (slate)
	}

	// Away club badge + pips (right of center)
	FillRect(C, X + W - 76, Y + 30, 62, 32, SGame.ClubR[1], SGame.ClubG[1], SGame.ClubB[1], false);
	C.DrawColor.R = SGame.ClubTxtR[1]; C.DrawColor.G = SGame.ClubTxtG[1]; C.DrawColor.B = SGame.ClubTxtB[1];
	DrawTextPlainCentered(C, SGame.TeamNameBlue, X + W - 45, Y + 46);

	for (i = 0; i < ShowSlots; i++)
	{
		PipX = CX + 62 + i * 24;
		St = SGame.ShootoutHist1[i];
		if (St == 1)
			FillRect(C, PipX, Y + 37, 16, 18, 42, 218, 96, false);
		else if (St == 2)
			FillRect(C, PipX, Y + 37, 16, 18, 232, 48, 52, false);
		else
			FillRect(C, PipX, Y + 37, 16, 18, 46, 54, 72, false);
	}
}

// ============================================================================
// Cinema Slow-Mo Instant Replay Chrome (Phase 8)
// ============================================================================
simulated function DrawReplayChrome(Canvas C)
{
	local float BarH, BX, BY, BW, BH;
	local string CamTag;

	BarH = 34.0;
	FillRect(C, 0, 0, C.ClipX, BarH, 8, 10, 14, false);
	FillRect(C, 0, C.ClipY - BarH, C.ClipX, BarH, 8, 10, 14, false);
	FillRect(C, 0, BarH, C.ClipX, 2, 245, 205, 45, false);
	FillRect(C, 0, C.ClipY - BarH - 2, C.ClipX, 2, 245, 205, 45, false);

	// Top-right pulsing REPLAY pill (sits cleanly right beneath the Top-Right Scorebug!)
	BW = 306.0;
	BH = 44.0;
	BX = C.ClipX - BW - 28.0 * C.ClipX / 1920.0;
	BY = (46.0 + 84.0) * C.ClipX / 1920.0;
	DrawProPanel(C, BX, BY, BW, BH);
	FillRect(C, BX, BY, 8, BH, 250, 210, 35, false);

	// Pulsing recording/replay dot
	if (Sin(Level.TimeSeconds * 8.0) > 0.0)
		FillRect(C, BX + 18, BY + 16, 10, 10, 245, 45, 50, false);

	if (SGame.LastScorer != None && SGame.CurReplayTime >= SGame.ReplayGoalTimestamp + 0.35)
		CamTag = "GOALIE REVENGE CAM";
	else if (SGame.ReplayCamVariant == 0)
		CamTag = "BEHIND GOAL CAM";
	else
		CamTag = "PITCHSIDE CAM";

	C.Font = MyFonts.GetSmallFont(C.ClipX);
	DrawCenteredText(C, "INSTANT REPLAY  *  SLOW-MO", BX + 164, BY + 14, 255, 225, 75);
	DrawCenteredText(C, CamTag, BX + 164, BY + 30, 205, 215, 232);
}

// ============================================================================
// Overhead Ball-Carrier Marker & Name Pill
// ============================================================================
simulated function DrawCarrierOverheadMarker(Canvas C)
{
	local SoccerSpectator Spec;
	local SoccerBot Target;
	local float SX, SY;
	local byte R, G, B;

	Spec = SoccerSpectator(Owner);
	if (Spec == None || SGame.Ball == None)
		return;

	if (SGame.MatchPhase == 6 && SGame.SetPieceTaker != None)
		Target = SGame.SetPieceTaker;
	else
		Target = SGame.Ball.Holder;
	if (Target == None)
		return;

	if (!ProjectWorld(C, Spec.SmoothCamPos, Spec.SmoothCamRot, Spec.FOVAngle, Target.Location + vect(0, 0, 74), SX, SY))
		return;

	R = SGame.ClubR[Target.TeamNum];
	G = SGame.ClubG[Target.TeamNum];
	B = SGame.ClubB[Target.TeamNum];

	// Crisp downward triangle chevron
	FillRect(C, SX - 8, SY - 13, 16, 3, R, G, B, false);
	FillRect(C, SX - 5, SY - 10, 10, 3, R, G, B, false);
	FillRect(C, SX - 2, SY - 7,  4,  3, R, G, B, false);

	// Sleek dark micro-pill behind #number + name + active powerup/bounty badge!
	C.Font = MyFonts.GetSmallFont(C.ClipX);
	if (Target.UDamageTimer > 0.0)
		DrawOverheadTag(C, SX, SY, "#" $ Target.SquadNumber $ " " $ Target.DisplayName $ " [UDAMAGE]", 210, 85, 255);
	else if (Target.ShieldArmor > 0)
		DrawOverheadTag(C, SX, SY, "#" $ Target.SquadNumber $ " " $ Target.DisplayName $ " [SHIELD]", 250, 212, 45);
	else if (Target.bHasBounty)
		DrawOverheadTag(C, SX, SY, "#" $ Target.SquadNumber $ " " $ Target.DisplayName $ " [BOUNTY]", 255, 130, 35);
	else
		DrawOverheadTag(C, SX, SY, "#" $ Target.SquadNumber $ " " $ Target.DisplayName, R, G, B);
}

simulated function DrawOverheadTag(Canvas C, float SX, float SY, string Tag, byte R, byte G, byte B)
{
	local float XL, YL;
	C.StrLen(Tag, XL, YL);
	FillRect(C, SX - XL * 0.5 - 6, SY - 32, XL + 12, 16, 12, 16, 24, false);
	FillRect(C, SX - XL * 0.5 - 6, SY - 16, XL + 12, 2, R, G, B, false);
	DrawCenteredText(C, Tag, SX, SY - 24, 248, 250, 255);
}

// ============================================================================
// Pro Broadcast Scorebug — Positioned on the UPPER-RIGHT of the screen!
// ============================================================================
// Classic UT fonts by wanted pixel size at 1080p (the build stays compatible with older UT, so no CreateFont)
simulated function Font BugFont(float Px, bool bBold)
{
	if (Px >= 27 * BugScale)
		return MyFonts.GetHugeFont(1920);
	if (Px >= 21 * BugScale)
		return MyFonts.GetBigFont(1920);
	if (Px >= 15 * BugScale)
		return MyFonts.GetMediumFont(1920);
	return MyFonts.GetSmallFont(1920);
}

simulated function DrawTextAt(Canvas C, string S, float X, float CY, byte R, byte G, byte B, optional bool bCenter, optional bool bRight)
{
	local float XL, YL;
	C.StrLen(S, XL, YL);
	if (bCenter)
		X -= XL * 0.5;
	else if (bRight)
		X -= XL;
	C.Style = ERenderStyle.STY_Normal;
	C.DrawColor.R = R; C.DrawColor.G = G; C.DrawColor.B = B;
	C.SetPos(X, CY - YL * 0.5);
	C.DrawText(S, false);
}

// Broadcast scorebug, top right: [clock][home strip|HOME][ 4 | 6 ][AWAY|away strip], and under the names one
// pip per player still alive in that team's colour, frags under the score. Everything scales with the width.
simulated function DrawScorebug(Canvas C)
{
	local float S, X, Y, H, WClock, WName, WScore, WStrip, RowH, Tot, PX, Pip, Gap, NameX;
	local string ClockStr;
	local int t, i, Alive, Min;
	local byte R, G, B;

	S = C.ClipX / 1920.0;
	BugScale = S;
	H = 50 * S;
	RowH = 22 * S;
	WClock = 96 * S;
	WName = 164 * S;
	WScore = 116 * S;
	WStrip = 8 * S;
	Tot = WClock + (WStrip + WName) * 2 + WScore;
	X = C.ClipX - Tot - 28 * S;
	Y = 24 * S;
	if (SGame.MatchPhase == 8)
		Y = 46 * S;
	BugBottom = Y + H + RowH;

	// shadow, bar, lower row
	FillRect(C, X + 3 * S, Y + 3 * S, Tot, H + RowH, 4, 5, 8, false);
	FillRect(C, X, Y, Tot, H, 24, 27, 35, false);
	FillRect(C, X, Y + H, Tot, RowH, 13, 15, 20, false);

	// clock block
	FillRect(C, X, Y, WClock, H + RowH, 10, 11, 15, false);
	Min = SGame.GetMatchMinute();
	if (SGame.MatchPhase == 4)
		ClockStr = "HT";
	else if (SGame.MatchPhase == 5)
		ClockStr = "FT";
	else if (SGame.MatchPhase == 9 || SGame.MatchPhase == 10)
		ClockStr = "PENS";
	else
		ClockStr = Min $ "'";
	C.Font = BugFont(28 * S, true);
	DrawTextAt(C, ClockStr, X + WClock * 0.5, Y + H * 0.5, 246, 247, 250, true);
	C.Font = BugFont(13 * S, true);
	if (SGame.MatchPhase == 5)
		DrawTextAt(C, "FULL TIME", X + WClock * 0.5, Y + H + RowH * 0.5, 150, 156, 170, true);
	else if (Min > 45 || SGame.MatchPhase == 4)
		DrawTextAt(C, "2ND HALF", X + WClock * 0.5, Y + H + RowH * 0.5, 150, 156, 170, true);
	else
		DrawTextAt(C, "1ST HALF", X + WClock * 0.5, Y + H + RowH * 0.5, 150, 156, 170, true);

	for (t = 0; t < 2; t++)
	{
		R = SGame.ClubR[t]; G = SGame.ClubG[t]; B = SGame.ClubB[t];
		if (t == 0)
		{
			FillRect(C, X + WClock, Y, WStrip, H + RowH, R, G, B, false);
			NameX = X + WClock + WStrip;
		}
		else
		{
			NameX = X + WClock + WStrip + WName + WScore;
			FillRect(C, NameX + WName, Y, WStrip, H + RowH, R, G, B, false);
		}
		C.Font = BugFont(25 * S, true);
		if (t == 0)
			DrawTextAt(C, SGame.TeamNameRed, NameX + WName * 0.5, Y + H * 0.5, 240, 242, 246, true);
		else
			DrawTextAt(C, SGame.TeamNameBlue, NameX + WName * 0.5, Y + H * 0.5, 240, 242, 246, true);

		// alive pips (the keeper counts too)
		Alive = SGame.GetAliveCount(t);
		Pip = 9 * S;
		Gap = 4 * S;
		PX = NameX + (WName - (11 * Pip + 10 * Gap)) * 0.5;
		for (i = 0; i < 11; i++)
		{
			if (i < Alive)
				FillRect(C, PX + i * (Pip + Gap), Y + H + (RowH - Pip) * 0.5, Pip, Pip, R, G, B, false);
			else
				FillRect(C, PX + i * (Pip + Gap), Y + H + (RowH - Pip) * 0.5, Pip, Pip, 48, 52, 62, false);
		}
	}

	// score plates
	PX = X + WClock + WStrip + WName;
	FillRect(C, PX + 6 * S, Y + 6 * S, WScore * 0.5 - 9 * S, H - 12 * S, 246, 247, 250, false);
	FillRect(C, PX + WScore * 0.5 + 3 * S, Y + 6 * S, WScore * 0.5 - 9 * S, H - 12 * S, 246, 247, 250, false);
	C.Font = BugFont(32 * S, true);
	DrawTextAt(C, string(SGame.ScoreRed), PX + WScore * 0.25 + 1.5 * S, Y + H * 0.5, 14, 16, 22, true);
	DrawTextAt(C, string(SGame.ScoreBlue), PX + WScore * 0.75 - 1.5 * S, Y + H * 0.5, 14, 16, 22, true);
	C.Font = BugFont(13 * S, true);
	DrawTextAt(C, SGame.FragsRed $ "  FRAGS  " $ SGame.FragsBlue, PX + WScore * 0.5, Y + H + RowH * 0.5, 214, 196, 120, true);
}

// ============================================================================
// Pro Lower-Third GOAL! Broadcast Graphic (Unobstructed Pitch!)
// ============================================================================
simulated function DrawGoalLowerThird(Canvas C)
{
	local float W, H, X, Y, BadgeW, ScoreW;
	local int T;

	T = Clamp(SGame.GoalCardTeam, 0, 1);
	W = FMin(C.ClipX * 0.58, 720.0);
	H = 66.0;
	X = (C.ClipX - W) * 0.5;
	Y = C.ClipY * 0.72;
	if (SGame.MatchPhase == 8)
		Y = C.ClipY - 114.0;
	BadgeW = 148.0;
	ScoreW = 112.0;

	DrawProPanel(C, X, Y, W, H);
	// Left vivid club-color GOAL! badge
	FillRect(C, X, Y, BadgeW, H, SGame.ClubR[T], SGame.ClubG[T], SGame.ClubB[T], false);
	// Bottom accent trim across whole graphic
	FillRect(C, X, Y + H - 4, W, 4, SGame.ClubR[T], SGame.ClubG[T], SGame.ClubB[T], false);
	// Right live score box
	FillRect(C, X + W - ScoreW, Y + 4, ScoreW - 4, H - 10, 10, 13, 20, false);

	C.Font = MyFonts.GetHugeFont(C.ClipX);
	C.Style = ERenderStyle.STY_Normal;
	C.DrawColor.R = SGame.ClubTxtR[T]; C.DrawColor.G = SGame.ClubTxtG[T]; C.DrawColor.B = SGame.ClubTxtB[T];
	DrawTextPlainCentered(C, "GOAL!", X + BadgeW * 0.5, Y + H * 0.5);

	// Center: Scorer + UT99 Crossover Callout + Assist / Shot Speed km/h!
	C.Font = MyFonts.GetBigFont(C.ClipX);
	DrawCenteredText(C, SGame.GoalCardScorer, X + BadgeW + (W - BadgeW - ScoreW) * 0.5, Y + 18, 255, 255, 255);
	C.Font = MyFonts.GetSmallFont(C.ClipX);
	if (SGame.GoalCardMeta != "")
	{
		DrawCenteredText(C, SGame.GoalCardCallout $ "   |   " $ SGame.GoalCardMeta, X + BadgeW + (W - BadgeW - ScoreW) * 0.5, Y + 46, 255, 224, 72);
	}
	else
	{
		DrawCenteredText(C, SGame.GoalCardCallout, X + BadgeW + (W - BadgeW - ScoreW) * 0.5, Y + 46, 255, 224, 72);
	}

	// Right: Updated Score
	C.Font = MyFonts.GetBigFont(C.ClipX);
	DrawCenteredText(C, SGame.ScoreRed $ " - " $ SGame.ScoreBlue, X + W - ScoreW * 0.5, Y + 25, 255, 240, 110);
	C.Font = MyFonts.GetSmallFont(C.ClipX);
	DrawCenteredText(C, SGame.TeamNameRed $ " / " $ SGame.TeamNameBlue, X + W - ScoreW * 0.5, Y + 48, 190, 200, 218);
}

// Starting line-ups: title card on top, the player nearest the camera named in a lower third
simulated function DrawLineupWalk(Canvas C)
{
	local SoccerSpectator Spec;
	local SoccerBot B, Pick;
	local int i, T;
	local float Best, D, W, H, X, Y, NumW, CamX;

	Spec = SoccerSpectator(Owner);
	if (Spec != None)
		CamX = Spec.SmoothCamPos.X;
	Best = 100000.0;
	for (i = 0; i < SGame.SoccerBotCount; i++)
	{
		B = SGame.AllBots[i];
		if (B == None || B.bHidden)
			continue;
		D = Abs(B.Location.X - CamX);
		if (D < Best)
		{
			Best = D;
			Pick = B;
		}
	}
	if (Pick != None)
		T = Pick.TeamNum;

	// top title
	W = FMin(C.ClipX * 0.5, 620.0);
	H = 52.0;
	X = (C.ClipX - W) * 0.5;
	Y = 26.0;
	DrawProPanel(C, X, Y, W, H);
	FillRect(C, X, Y + H - 4, W * 0.5, 4, SGame.ClubR[0], SGame.ClubG[0], SGame.ClubB[0], false);
	FillRect(C, X + W * 0.5, Y + H - 4, W * 0.5, 4, SGame.ClubR[1], SGame.ClubG[1], SGame.ClubB[1], false);
	C.Font = MyFonts.GetBigFont(C.ClipX);
	DrawCenteredText(C, "STARTING LINE-UPS", X + W * 0.5, Y + 16, 255, 255, 255);
	C.Font = MyFonts.GetSmallFont(C.ClipX);
	DrawCenteredText(C, SGame.ClubFullName[0] $ "   v   " $ SGame.ClubFullName[1], X + W * 0.5, Y + 38, 200, 208, 224);

	if (Pick == None || Best > 70.0)
		return;
	// lower third: big shirt number in the club colour, name, position
	W = FMin(C.ClipX * 0.42, 520.0);
	H = 64.0;
	NumW = 86.0;
	X = C.ClipX * 0.08;
	Y = C.ClipY * 0.76;
	DrawProPanel(C, X, Y, W, H);
	FillRect(C, X, Y, NumW, H, SGame.ClubR[T], SGame.ClubG[T], SGame.ClubB[T], false);
	C.Font = MyFonts.GetHugeFont(C.ClipX);
	C.Style = ERenderStyle.STY_Normal;
	C.DrawColor.R = SGame.ClubTxtR[T]; C.DrawColor.G = SGame.ClubTxtG[T]; C.DrawColor.B = SGame.ClubTxtB[T];
	DrawTextPlainCentered(C, string(Pick.SquadNumber), X + NumW * 0.5, Y + H * 0.5);
	C.Font = MyFonts.GetBigFont(C.ClipX);
	DrawCenteredText(C, Caps(Pick.DisplayName), X + NumW + (W - NumW) * 0.5, Y + 22, 255, 255, 255);
	C.Font = MyFonts.GetSmallFont(C.ClipX);
	DrawCenteredText(C, Pick.RoleTag $ "   |   " $ SGame.ClubFullName[T], X + NumW + (W - NumW) * 0.5, Y + 47, 255, 224, 72);
}

// ============================================================================
// Slim Upper-Center Broadcast Toast (Set Pieces, Saves, Woodwork, Kickoff)
// ============================================================================
simulated function DrawBroadcastToast(Canvas C)
{
	local float W, H, X, Y;
	local byte AR, AG, AB;

	W = FMin(C.ClipX * 0.42, 480.0);
	H = 54.0;
	X = (C.ClipX - W) * 0.5;
	Y = C.ClipY * 0.032;

	if (SGame.BannerTeam == 0 || SGame.BannerTeam == 1)
	{
		AR = SGame.ClubR[SGame.BannerTeam];
		AG = SGame.ClubG[SGame.BannerTeam];
		AB = SGame.ClubB[SGame.BannerTeam];
	}
	else
	{
		AR = 250; AG = 212; AB = 45;
	}

	DrawProPanel(C, X, Y, W, H);
	FillRect(C, X, Y, 8, H, AR, AG, AB, false);
	FillRect(C, X + W - 8, Y, 8, H, AR, AG, AB, false);
	FillRect(C, X, Y + H - 3, W, 3, AR, AG, AB, false);

	C.Font = MyFonts.GetBigFont(C.ClipX);
	if (SGame.BannerSubtitle != "")
	{
		DrawCenteredText(C, SGame.BannerTitle, X + W * 0.5, Y + 18.0, 255, 248, 220);
		C.Font = MyFonts.GetSmallFont(C.ClipX);
		DrawCenteredText(C, SGame.BannerSubtitle, X + W * 0.5, Y + 39.0, 210, 222, 240);
	}
	else
	{
		DrawCenteredText(C, SGame.BannerTitle, X + W * 0.5, Y + H * 0.5, 255, 248, 220);
	}
}

simulated function DrawBallCarrierTag(Canvas C)
{
	local float X, Y, W, H;
	local SoccerBot Hdr;
	local string Label;

	if (SGame.Ball == None)
		return;

	X = C.ClipX * 0.024;
	Y = C.ClipY * 0.905;
	W = 246.0;
	H = 34.0;
	Hdr = SGame.Ball.Holder;

	DrawProPanel(C, X, Y, W, H);
	if (Hdr != None)
	{
		FillRect(C, X, Y, 10, H, SGame.ClubR[Hdr.TeamNum], SGame.ClubG[Hdr.TeamNum], SGame.ClubB[Hdr.TeamNum], false);
		Label = "#" $ Hdr.SquadNumber $ " " $ Hdr.DisplayName $ "  (" $ Hdr.RoleTag $ ")";
	}
	else if (SGame.Ball.LastToucher != None)
	{
		FillRect(C, X, Y, 10, H, 175, 182, 196, false);
		Label = "BALL: " $ SGame.Ball.LastToucher.DisplayName;
	}
	else
	{
		FillRect(C, X, Y, 10, H, 220, 220, 220, false);
		Label = "KICK OFF";
	}

	C.Font = MyFonts.GetSmallFont(C.ClipX);
	DrawCenteredText(C, Label, X + W * 0.5 + 5, Y + H * 0.5, 245, 248, 255);
}

simulated function DrawYellowCardFlash(Canvas C)
{
	local float X, Y, W, H;

	if (SGame.CardFlashTimer <= 0.0 || SGame.CardPlayerLabel == "")
		return;

	W = 264.0;
	H = 44.0;
	X = C.ClipX * 0.975 - W;
	Y = C.ClipY * 0.026;
	if (SGame.MatchPhase == 8)
		Y = 178.0;
	else
		Y = 166.0;

	DrawProPanel(C, X, Y, W, H);
	if (SGame.bCardIsRed)
	{
		FillRect(C, X, Y + H - 3, W, 3, 240, 32, 38, false);
		FillRect(C, X + 12, Y + 8, 17, 26, 240, 32, 38, false);
		C.Font = MyFonts.GetSmallFont(C.ClipX);
		DrawCenteredText(C, "RED CARD  *  ORBITAL SMITE!", X + 146, Y + 14, 255, 85, 85);
	}
	else
	{
		FillRect(C, X, Y + H - 3, W, 3, 250, 215, 25, false);
		FillRect(C, X + 12, Y + 8, 17, 26, 250, 215, 25, false);
		C.Font = MyFonts.GetSmallFont(C.ClipX);
		DrawCenteredText(C, "YELLOW CARD", X + 146, Y + 14, 255, 230, 80);
	}
	DrawCenteredText(C, SGame.CardPlayerLabel, X + 146, Y + 30, 245, 248, 255);
}

simulated function DrawCamModeToast(Canvas C)
{
	local SoccerSpectator Spec;
	local float X, Y, W, H;

	Spec = SoccerSpectator(Owner);
	if (Spec == None || Spec.CamToastTimer <= 0.0)
		return;

	W = 196.0;
	H = 26.0;
	X = C.ClipX * 0.975 - W;
	Y = C.ClipY * 0.91;
	DrawProPanel(C, X, Y, W, H);
	FillRect(C, X, Y, 6, H, 245, 210, 45, false);
	C.Font = MyFonts.GetSmallFont(C.ClipX);
	DrawCenteredText(C, "CAM: " $ Spec.CamModeLabel, X + W * 0.5 + 3, Y + H * 0.5, 235, 242, 255);
}

simulated function DrawPitchRadar(Canvas C)
{
	local float W, H, X, Y, PX, PY;
	local int i;
	local SoccerBot B;

	W = 236.0;
	H = 148.0;
	X = (C.ClipX - W) * 0.5;
	Y = C.ClipY - H - 18.0;

	if (InStr(Caps(Level.GetURLMap()), "DECK16") >= 0)
	{
		FillRect(C, X - 4, Y - 4, W + 8, H + 8, 32, 165, 52, false);  // Glowing green slime moat rim!
		FillRect(C, X, Y, W, H, 34, 40, 46, false);                    // Dark foundry steel deck!
		DrawOutlineRect(C, X, Y, W, H, 2.0, 175, 235, 248);
		FillRect(C, X + W * 0.5 - 1, Y, 2, H, 165, 225, 240, false);
		DrawOutlineRect(C, X, Y + H * 0.24, W * 0.15, H * 0.52, 1.5, 160, 220, 235);
		DrawOutlineRect(C, X + W * 0.85, Y + H * 0.24, W * 0.15, H * 0.52, 1.5, 160, 220, 235);
	}
	else
	{
		FillRect(C, X - 3, Y - 3, W + 6, H + 6, 10, 14, 20, false);
		FillRect(C, X, Y, W, H, 24, 88, 36, false);
		DrawOutlineRect(C, X, Y, W, H, 2.0, 220, 235, 220);
		FillRect(C, X + W * 0.5 - 1, Y, 2, H, 210, 230, 210, false);
		DrawOutlineRect(C, X, Y + H * 0.24, W * 0.15, H * 0.52, 1.5, 200, 225, 200);
		DrawOutlineRect(C, X + W * 0.85, Y + H * 0.24, W * 0.15, H * 0.52, 1.5, 200, 225, 200);
	}

	for (i = 0; i < SGame.SoccerBotCount; i++)
	{
		B = SGame.AllBots[i];
		if (B == None || B.bEliminated)
			continue;
		PX = X + ((B.Location.X + 1800.0) / 3600.0) * W;
		PY = Y + ((B.Location.Y + 1150.0) / 2300.0) * H;
		PX = FClamp(PX, X + 3, X + W - 3);
		PY = FClamp(PY, Y + 3, Y + H - 3);

		if (B.RoleIndex == 0)
			FillRect(C, PX - 3.5, PY - 3.5, 7, 7, SGame.GKR[B.TeamNum], SGame.GKG[B.TeamNum], SGame.GKB[B.TeamNum], false);
		else
			FillRect(C, PX - 3.0, PY - 3.0, 6, 6, SGame.ClubR[B.TeamNum], SGame.ClubG[B.TeamNum], SGame.ClubB[B.TeamNum], false);
	}

	// Active UT99 Pitch Powerup dot (blinking purple/gold!)
	if (SGame.ActivePickup != None)
	{
		PX = X + ((SGame.ActivePickup.Location.X + 1800.0) / 3600.0) * W;
		PY = Y + ((SGame.ActivePickup.Location.Y + 1150.0) / 2300.0) * H;
		FillRect(C, PX - 4.0, PY - 4.0, 8, 8, 210, 75, 255, false);
	}

	if (SGame.Ball != None)
	{
		PX = X + ((SGame.Ball.Location.X + 1800.0) / 3600.0) * W;
		PY = Y + ((SGame.Ball.Location.Y + 1150.0) / 2300.0) * H;
		PX = FClamp(PX, X + 3, X + W - 3);
		PY = FClamp(PY, Y + 3, Y + H - 3);
		FillRect(C, PX - 4.0, PY - 4.0, 8, 8, 10, 10, 12, false);
		FillRect(C, PX - 3.0, PY - 3.0, 6, 6, 255, 255, 255, false);
	}
}

// Horizontal broadcast comparison stat bar row
simulated function DrawStatBarRow(Canvas C, float CX, float Y, float BarW, string Label, int ValL, int ValR, optional string Suffix)
{
	local float Tot, FracL, LW, RW, HalfW;

	HalfW = BarW * 0.5;
	Tot = float(ValL + ValR);
	if (Tot <= 0.0)
		FracL = 0.5;
	else
		FracL = float(ValL) / Tot;

	C.Font = MyFonts.GetSmallFont(C.ClipX);
	DrawCenteredText(C, ValL $ Suffix, CX - HalfW - 26, Y + 5, 245, 248, 255);
	DrawCenteredText(C, Label, CX, Y - 6, 185, 198, 220);
	DrawCenteredText(C, ValR $ Suffix, CX + HalfW + 26, Y + 5, 245, 248, 255);

	// Track background
	FillRect(C, CX - HalfW, Y + 4, BarW, 8, 28, 34, 48, false);
	LW = BarW * FracL;
	RW = BarW - LW;
	FillRect(C, CX - HalfW, Y + 4, LW - 1, 8, SGame.ClubR[0], SGame.ClubG[0], SGame.ClubB[0], false);
	FillRect(C, CX - HalfW + LW + 1, Y + 4, RW - 1, 8, SGame.ClubR[1], SGame.ClubG[1], SGame.ClubB[1], false);
}

// ============================================================================
// Pro Full-Time Broadcast Match Center (with Visual Stat Bars!)
// ============================================================================
simulated function DrawFullTimeCard(Canvas C)
{
	local float W, H, X, Y, CX, RowY, TotPoss;
	local int PossR, PossB, i, MaxLog;

	W = 580.0;
	H = 486.0;
	X = (C.ClipX - W) * 0.5;
	Y = C.ClipY * 0.085;
	CX = X + W * 0.5;

	TotPoss = FMax(1.0, SGame.PossRedTime + SGame.PossBlueTime);
	PossR = int((SGame.PossRedTime / TotPoss) * 100.0 + 0.5);
	PossB = 100 - PossR;

	DrawProPanel(C, X, Y, W, H);
	// Dual-club header color bar
	FillRect(C, X, Y, W * 0.5, 6, SGame.ClubR[0], SGame.ClubG[0], SGame.ClubB[0], false);
	FillRect(C, CX, Y, W * 0.5, 6, SGame.ClubR[1], SGame.ClubG[1], SGame.ClubB[1], false);

	C.Font = MyFonts.GetSmallFont(C.ClipX);
	if (SGame.bHadShootout)
		DrawCenteredText(C, "FULL TIME  *  " $ SGame.GetTeamTag(SGame.ShootoutWinner) $ " WINS " $ SGame.ShootoutScore[0] $ "-" $ SGame.ShootoutScore[1] $ " ON PENALTIES!", CX, Y + 22, 255, 225, 75);
	else
		DrawCenteredText(C, "FULL TIME  *  MATCH STATS", CX, Y + 22, 200, 212, 232);

	// Big club scoreboard header
	FillRect(C, X + 36, Y + 38, 160, 40, SGame.ClubR[0], SGame.ClubG[0], SGame.ClubB[0], false);
	FillRect(C, X + W - 196, Y + 38, 160, 40, SGame.ClubR[1], SGame.ClubG[1], SGame.ClubB[1], false);
	FillRect(C, CX - 64, Y + 38, 128, 40, 10, 14, 22, false);

	C.Font = MyFonts.GetBigFont(C.ClipX);
	C.Style = ERenderStyle.STY_Normal;
	C.DrawColor.R = SGame.ClubTxtR[0]; C.DrawColor.G = SGame.ClubTxtG[0]; C.DrawColor.B = SGame.ClubTxtB[0];
	DrawTextPlainCentered(C, SGame.TeamNameRed, X + 116, Y + 58);
	DrawCenteredText(C, SGame.ScoreRed $ " - " $ SGame.ScoreBlue, CX, Y + 58, 255, 240, 105);
	C.DrawColor.R = SGame.ClubTxtR[1]; C.DrawColor.G = SGame.ClubTxtG[1]; C.DrawColor.B = SGame.ClubTxtB[1];
	DrawTextPlainCentered(C, SGame.TeamNameBlue, X + W - 116, Y + 58);

	// Visual horizontal stat comparison bars (including FRAGS & SURVIVORS!!)!
	RowY = Y + 102;
	DrawStatBarRow(C, CX, RowY,       350, "POSSESSION", PossR, PossB, "%");
	DrawStatBarRow(C, CX, RowY + 30,  350, "SHOTS",      SGame.ShotsRed, SGame.ShotsBlue, "");
	DrawStatBarRow(C, CX, RowY + 60,  350, "SAVES",      SGame.SavesRed, SGame.SavesBlue, "");
	DrawStatBarRow(C, CX, RowY + 90,  350, "FRAGS",      SGame.FragsRed, SGame.FragsBlue, "");
	DrawStatBarRow(C, CX, RowY + 120, 350, "SURVIVORS",  SGame.GetAliveCount(0), SGame.GetAliveCount(1), "");
	DrawStatBarRow(C, CX, RowY + 150, 350, "FOULS",      SGame.FoulsRed, SGame.FoulsBlue, "");

	// Scorers timeline
	FillRect(C, X + 40, RowY + 178, W - 80, 1, 56, 68, 92, false);
	C.Font = MyFonts.GetSmallFont(C.ClipX);
	MaxLog = Min(SGame.GoalLogCount, 5);
	for (i = 0; i < MaxLog; i++)
		DrawCenteredText(C, SGame.GoalLog[i], CX, RowY + 192 + i * 18, 250, 232, 138);

	// Golden MAN OF THE MATCH + MOST BRUTAL Award Strip at bottom of Full-Time card!
	if (SGame.MotmLabel != "")
	{
		FillRect(C, X + 24, Y + H - 62, W - 48, 48, 24, 28, 42, false);
		FillRect(C, X + 24, Y + H - 62, 8, 48, 250, 210, 40, false);
		FillRect(C, X + 24, Y + H - 16, W - 48, 2, 250, 210, 40, false);
		DrawCenteredText(C, "MOTM: " $ SGame.MotmLabel $ " (" $ SGame.MotmDetail $ ")", CX, Y + H - 48, 255, 230, 82);
		if (SGame.BrutalLabel != "")
			DrawCenteredText(C, "MOST BRUTAL: " $ SGame.BrutalLabel, CX, Y + H - 28, 240, 115, 255);
	}
}

// ============================================================================
// Classic Authentic UT99 Left-Side Kill & Event Feed:
//   - Iconic UT99 Portrait Box on the far left with classic RED border
//   - Original UT99 ASMD/Shock Combo kill lines + Soccer crossover messages!
// ============================================================================
// The real UT99 talk / kill-message area (ChallengeHUD.DrawSpeechArea): the static-filled face box with the
// speaker's portrait, the three FacePanel frame textures tinted in the team colour, and the messages in UT's own
// small font, without backing bars. It slides in from the left like in the game and fades when the feed is empty.
simulated function DrawKillFeed(Canvas C)
{
	local int i, RowIdx, Kind, T, PanelTeam;
	local float HScale, XL, YL, FaceSize, Yadj, PanelH, PanelW, Wack, TextX, Fade;
	local string Msg;
	local Texture Port, Stat;
	local color Tint;
	local float FullW, FullH;

	Port = None;
	PanelTeam = -1;
	for (i = 0; i < SGame.KillFeedCount; i++)
		if (SGame.KillFeedTimer[i] > 0.0)
		{
			Port = SGame.KillFeedPortrait[i];
			PanelTeam = SGame.KillFeedTeam[i];
			break;
		}
	Fade = FClamp(PanelFade, 0.0, 1.0);
	if (Fade <= 0.0)
		return;

	FullW = C.ClipX;
	FullH = C.ClipY;
	HScale = C.ClipX / 1280.0;
	C.Font = MyFonts.GetSmallFont(C.ClipX);
	C.StrLen("TEST", XL, YL);
	FaceSize = FMax(YL * 4 + 8, 70 * HScale);
	Yadj = FaceSize + 7 * HScale;
	PanelH = FaceSize * 2;
	PanelW = 256 * HScale;
	Wack = 512 * HScale - 64;
	C.SetOrigin(PanelSlide, 0);
	if (SGame.MatchPhase == 8)
		C.SetOrigin(PanelSlide, 40);

	if (PanelTeam == 0)      { Tint.R = 200; Tint.G = 0;   Tint.B = 0; }
	else if (PanelTeam == 1) { Tint.R = 0;   Tint.G = 94;  Tint.B = 187; }
	else                     { Tint.R = 0;   Tint.G = 150; Tint.B = 150; }
	Tint = Tint * Fade;

	// Face: portrait, then UT's animated static over it
	if (Port != None)
	{
		C.Style = ERenderStyle.STY_Normal;
		C.DrawColor = WhiteColor * Fade;
		C.SetPos(4 * HScale, 4 * HScale);
		C.DrawTile(Port, FaceSize - HScale, FaceSize - HScale, 0, 0, Port.USize, Port.VSize);
	}
	Stat = Texture'LadrStatic.Static_a00';
	C.Style = ERenderStyle.STY_Translucent;
	if (Port != None)
		C.DrawColor = FaceColor * Fade;
	else
		C.DrawColor = Tint;
	C.SetPos(0, 0);
	C.DrawTile(Stat, Yadj, Yadj, 0, 0, Stat.USize, Stat.VSize);

	// Frame: the three FacePanel textures
	C.DrawColor = Tint;
	C.SetPos(Yadj, 0);
	C.DrawTile(FP1[0], PanelW, PanelH, 0, 0, FP1[0].USize, FP1[0].VSize);
	C.SetPos(Yadj + PanelW, 0);
	C.DrawTile(FP2[0], Wack, PanelH, 0, 0, FP2[0].USize, FP2[0].VSize);
	C.SetPos(Yadj + PanelW + Wack, 0);
	C.DrawTile(FP3[0], 64, PanelH, 0, 0, FP3[0].USize, FP3[0].VSize);

	// Messages: up to four lines, UT colours (team names red / blue, combos gold, goals green, info cyan)
	TextX = Yadj + 6;
	C.Style = ERenderStyle.STY_Normal;
	C.SetClip(768 * HScale - 10 + PanelSlide, C.ClipY);
	RowIdx = 0;
	for (i = 0; i < SGame.KillFeedCount && RowIdx < 4; i++)
	{
		if (SGame.KillFeedTimer[i] <= 0.0)
			continue;
		Msg = SGame.KillFeedText[i];
		Kind = SGame.KillFeedKind[i];
		T = SGame.KillFeedTeam[i];
		if (Kind == 1)      C.DrawColor = GoldColor;
		else if (Kind == 2) C.DrawColor = GreenColor;
		else if (Kind == 3) C.DrawColor = TurqColor;
		else if (T == 0)    C.DrawColor = RedColor;
		else if (T == 1)    { C.DrawColor.R = 0; C.DrawColor.G = 128; C.DrawColor.B = 255; }
		else                C.DrawColor = WhiteColor;
		C.DrawColor = C.DrawColor * Fade;
		C.SetPos(TextX, 2 + YL * RowIdx);
		C.DrawText(Msg, false);
		RowIdx++;
	}
	C.SetOrigin(0, 0);
	C.SetClip(FullW, FullH);
	C.Reset();
}

simulated function Tick(float DeltaTime)
{
	local int i;
	local bool bAny;

	Super.Tick(DeltaTime);
	if (SGame == None)
		return;
	for (i = 0; i < SGame.KillFeedCount; i++)
		if (SGame.KillFeedTimer[i] > 0.0)
			bAny = true;
	// same feel as ChallengeHUD: slide in at 600 px/s, fade out over half a second
	if (bAny)
	{
		PanelFade = FMin(1.0, PanelFade + DeltaTime * 8);
		PanelSlide = FMin(0.0, PanelSlide + DeltaTime * 600);
	}
	else
	{
		PanelFade = FMax(0.0, PanelFade - DeltaTime * 2);
		if (PanelFade <= 0.0)
			PanelSlide = -140;
	}
}

defaultproperties
{
	PanelSlide=-140
}
