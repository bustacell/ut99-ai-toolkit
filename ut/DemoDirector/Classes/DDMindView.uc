//=============================================================================
// DDMindView - draws a bot's mind INSIDE the engine, in the game's own fonts (docs/INSIDE-THE-MIND.md).
// Everything here is rendered by UT itself: text with UT's own menu fonts (UWindow Tahoma), ghosts with Canvas.DrawActor
// in wireframe (UnrealEd's viewport look), a live inset from a bot's own eyes with Canvas.DrawPortal, and the level's
// path network made visible with UnrealEd's own actor icons.
//
//   ddmv label id=<PlayerID> word=Hunting lines=Enemy~Xan|LineOfSightTo~False [side=1|-1] [rise=120] [col=r,g,b]
//              text: '_' = space, '/' = new line, '~' = key/value column ('|' would split the console command)
//   ddmv ghost slot=0 id=<PlayerID> p=x,y,z [yaw=deg] [by=<PlayerID of the believer>] [col=r,g,b] [text=...]
//   ddmv eyes id=<PlayerID> x=0.70 y=0.06 w=0.27 [cap=text]      (fractions of the screen)
//   ddmv paths 1|0                                              (show / hide the path network icons)
//   ddmv unghost slot=0 / ddmv unlabel id=<PlayerID> / ddmv noeyes
//   ddmv bounds x0=0.25 x1=0.75                                  (labels stay inside that strip, e.g. split view)
//   ddmv tag id=<PlayerID> name=LOQUE word=HUNTING code=Hunting col=r,g,b hp=65 [danger=0.31 nerve=0.22]
//            [say=Oh,_yeah!] [roll=CHASE_OR_WAIT?_rolled_WAIT] [rise=60]
//              the readable mind tag over a bot: name, a big plain-English word (UT's ladder font), the code's own
//              state name small, a health bar, optionally a danger bar with the nerve line (fear above it), the
//              bot's taunt and a dice line.  ddmv untag id=<PlayerID>
//   ddmv clear
// Labels and ghosts are updated live during a capture by tools\mind\Shoot-MindSequence.ps1 -Timeline (commands
// timed in demo seconds, made by tools\mind\mind_timeline.py).
//=============================================================================
class DDMindView extends Info;

var DDConsole Con;
var int LId[8], LSide[8], LRise[8];
var string LWord[8], LLines[8];
var color LCol[8];
var int NL;
var DDGhost G[4];
var int GBy[4];
var color GCol[4];
var string GText[4];
var int EyeId;
var float EyeX, EyeY, EyeW;
var string EyeCap;
var Font FSmall, FBig, FMed;
var float RX0[8], RY0[8], RX1[8], RY1[8];   // label boxes drawn this frame (overlap avoidance)
var int NR;
var float BX0, BX1;          // ddmv bounds x0= x1=: labels stay inside this horizontal strip (fractions)
var vector RP[48];           // ddmv route: up to 12 floor points per slot, drawn as small dots
var int RN[4];
var color RCol[4];
var byte MOn[4];             // ddmv mark slot=N p=x,y,z text=..: a world marker (e.g. the path node a bot heads for)
var vector MP[4];
var string MText[4];
var color MCol[4];
var int FPId;                // ddmv fpweapon id=<PlayerID>: draw that bot's weapon in first person (with ddcam mode=eye)
var DDFPWeapon FP;
var Texture White;
var int TId[4], NT;          // ddmv tag
var string TName[4], TWord[4], TCode[4], TSay[4], TRoll[4];
var color TCol[4];
var float THp[4], TDanger[4], TNerve[4], TRise[4];
var float TSeen[4];          // game time the tagged bot was last in the camera's line of sight
var byte TFear[4];
var Font FHuge, FName, FCode;

function PostBeginPlay()
{
	BX0 = 0;
	BX1 = 1;
	EyeId = -1;
	FPId = -1;
}

function DrawFPWeapon(Canvas C)
{
	local Pawn P;
	local PlayerPawn V;
	P = FindPawn(FPId);
	if (P == None || P.Weapon == None)
		return;
	if (FP == None)
		FP = Spawn(class'DDFPWeapon');
	if (FP == None)
		return;
	V = Con.Viewport.Actor;
	FP.SetFrom(P.Weapon);
	FP.Place(V.Location + vect(0,0,1) * V.EyeHeight, V.ViewRotation, V.FOVAngle, P.Weapon);
	FP.DrawFlash(C, P.Weapon);             // flash sprite first, the gun drawn over it (as in UT)
	C.DrawActor(FP, false, true);          // like Weapon.RenderOverlays: over the scene, own depth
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

function vector ParseVec(string S)
{
	local vector V;
	local int i;
	i = InStr(S, ","); V.X = float(Left(S, i)); S = Mid(S, i + 1);
	i = InStr(S, ","); V.Y = float(Left(S, i)); V.Z = float(Mid(S, i + 1));
	return V;
}

function color ParseCol(string S, color Def)
{
	local color C;
	local vector V;
	if (S == "")
		return Def;
	V = ParseVec(S);
	C.R = V.X; C.G = V.Y; C.B = V.Z;
	return C;
}

function string Spaces(string S)
{
	local int i;
	i = InStr(S, "_");
	while (i >= 0)
	{
		S = Left(S, i) $ " " $ Mid(S, i + 1);
		i = InStr(S, "_");
	}
	return S;
}

function Pawn FindPawn(int Id)
{
	local Pawn P;
	foreach AllActors(class'Pawn', P)
		if (P.PlayerReplicationInfo != None && P.PlayerReplicationInfo.PlayerID == Id && P.Health > 0
			&& !P.IsA('Spectator') && !P.IsA('DemoPlaybackSpec'))
			return P;
	return None;
}

function Command(string S)
{
	local int i, Slot;
	local string Op;
	local color Def;
	local Pawn P;
	local NavigationPoint N;

	i = InStr(S, " ");
	if (i < 0) { Op = S; S = ""; } else { Op = Left(S, i); S = Mid(S, i + 1); }
	Def.R = 230; Def.G = 236; Def.B = 242;
	if (Op ~= "clear")
	{
		NL = 0;
		NT = 0;
		for (i = 0; i < 4; i++)
			if (G[i] != None) { G[i].Destroy(); G[i] = None; }
		EyeId = -1;
	}
	else if (Op ~= "label")
	{
		Slot = -1;
		for (i = 0; i < NL; i++)
			if (LId[i] == int(FArg(S, "id", -1))) Slot = i;
		if (Slot < 0 && NL < 8) { Slot = NL; NL++; }
		if (Slot < 0) return;
		LId[Slot] = int(FArg(S, "id", -1));
		LWord[Slot] = Spaces(Arg(S, "word"));
		LLines[Slot] = Spaces(Arg(S, "lines"));
		LSide[Slot] = int(FArg(S, "side", 1));
		LRise[Slot] = int(FArg(S, "rise", 120));
		LCol[Slot] = ParseCol(Arg(S, "col"), Def);
	}
	else if (Op ~= "ghost")
	{
		Slot = Clamp(int(FArg(S, "slot", 0)), 0, 3);
		if (G[Slot] != None) G[Slot].Destroy();
		P = FindPawn(int(FArg(S, "id", -1)));
		G[Slot] = Spawn(class'DDGhost');
		if (G[Slot] == None || !G[Slot].CopyFrom(P, ParseVec(Arg(S, "p")), FArg(S, "yaw", -1000), 1.0, 0))
		{
			if (G[Slot] != None) G[Slot].Destroy();
			G[Slot] = None;
			Con.DDLog("MINDVIEW", "ghost failed");
			return;
		}
		G[Slot].Con = Con;
		G[Slot].bHidden = true;            // drawn by the canvas in wireframe only
		GBy[Slot] = int(FArg(S, "by", -1));
		GCol[Slot] = ParseCol(Arg(S, "col"), Def);
		GText[Slot] = Spaces(Arg(S, "text"));
	}
	else if (Op ~= "unghost")
	{
		Slot = Clamp(int(FArg(S, "slot", 0)), 0, 3);
		if (G[Slot] != None) { G[Slot].Destroy(); G[Slot] = None; }
	}
	else if (Op ~= "unlabel")
	{
		for (i = 0; i < NL; i++)
			if (LId[i] == int(FArg(S, "id", -1)))
			{
				NL--;
				LId[i] = LId[NL]; LWord[i] = LWord[NL]; LLines[i] = LLines[NL]; LSide[i] = LSide[NL];
				LRise[i] = LRise[NL]; LCol[i] = LCol[NL];
				break;
			}
	}
	else if (Op ~= "tag")
	{
		Slot = -1;
		for (i = 0; i < NT; i++)
			if (TId[i] == int(FArg(S, "id", -1))) Slot = i;
		if (Slot < 0 && NT < 4) { Slot = NT; NT++; }
		if (Slot < 0) return;
		TId[Slot] = int(FArg(S, "id", -1));
		TName[Slot] = Spaces(Arg(S, "name"));
		TWord[Slot] = Spaces(Arg(S, "word"));
		TCode[Slot] = Spaces(Arg(S, "code"));
		TSay[Slot] = Spaces(Arg(S, "say"));
		TRoll[Slot] = Spaces(Arg(S, "roll"));
		TCol[Slot] = ParseCol(Arg(S, "col"), Def);
		THp[Slot] = FArg(S, "hp", -1);
		TDanger[Slot] = FArg(S, "danger", -99);
		TNerve[Slot] = FArg(S, "nerve", -99);
		TFear[Slot] = byte(FArg(S, "fear", 0));
		TRise[Slot] = FArg(S, "rise", 60);
	}
	else if (Op ~= "untag")
	{
		for (i = 0; i < NT; i++)
			if (TId[i] == int(FArg(S, "id", -1)))
			{
				NT--;
				TId[i] = TId[NT]; TName[i] = TName[NT]; TWord[i] = TWord[NT]; TCode[i] = TCode[NT];
				TSay[i] = TSay[NT]; TRoll[i] = TRoll[NT]; TCol[i] = TCol[NT]; THp[i] = THp[NT];
				TDanger[i] = TDanger[NT]; TNerve[i] = TNerve[NT]; TRise[i] = TRise[NT]; TFear[i] = TFear[NT];
				break;
			}
	}
	else if (Op ~= "noeyes")
		EyeId = -1;
	else if (Op ~= "mark")
	{
		Slot = Clamp(int(FArg(S, "slot", 0)), 0, 3);
		MOn[Slot] = 1;
		MP[Slot] = ParseVec(Arg(S, "p"));
		MText[Slot] = Spaces(Arg(S, "text"));
		MCol[Slot] = ParseCol(Arg(S, "col"), Def);
	}
	else if (Op ~= "unmark")
		MOn[Clamp(int(FArg(S, "slot", 0)), 0, 3)] = 0;
	else if (Op ~= "route")
	{
		// route slot=N col=r,g,b pts=x,y,z;x,y,z;...  (floor points of the next seconds of travel, from the log)
		Slot = Clamp(int(FArg(S, "slot", 0)), 0, 3);
		RCol[Slot] = ParseCol(Arg(S, "col"), Def);
		RN[Slot] = 0;
		Op = Arg(S, "pts");
		while (Op != "" && RN[Slot] < 12)
		{
			i = InStr(Op, ";");
			if (i < 0) { RP[Slot * 12 + RN[Slot]] = ParseVec(Op); Op = ""; }
			else { RP[Slot * 12 + RN[Slot]] = ParseVec(Left(Op, i)); Op = Mid(Op, i + 1); }
			RN[Slot]++;
		}
	}
	else if (Op ~= "bounds")
	{
		BX0 = FArg(S, "x0", 0);
		BX1 = FArg(S, "x1", 1);
	}
	else if (Op ~= "noroute")
		RN[Clamp(int(FArg(S, "slot", 0)), 0, 3)] = 0;
	else if (Op ~= "fpweapon")
	{
		FPId = int(FArg(S, "id", -1));
		if (FPId < 0 && FP != None) { FP.Destroy(); FP = None; }
	}
	else if (Op ~= "eyes")
	{
		EyeId = int(FArg(S, "id", -1));
		EyeX = FArg(S, "x", 0.70); EyeY = FArg(S, "y", 0.06); EyeW = FArg(S, "w", 0.27);
		EyeCap = Spaces(Arg(S, "cap"));
	}
	else if (Op ~= "paths")
	{
		foreach AllActors(class'NavigationPoint', N)
			N.bHidden = (S != "1");
	}
	Con.DDLog("MINDVIEW", Op $ "|" $ S);
}

// world -> screen for the current view; false when behind the camera
function bool Project(Canvas C, vector W, out float SX, out float SY)
{
	local PlayerPawn V;
	local vector X, Y, Z, D, Eye;
	local float K, Dz;
	V = Con.Viewport.Actor;
	Eye = V.Location + vect(0,0,1) * V.EyeHeight;
	GetAxes(V.ViewRotation, X, Y, Z);
	D = W - Eye;
	Dz = D dot X;
	if (Dz < 8)
		return false;
	K = (C.ClipX * 0.5) / Tan(V.FOVAngle * Pi / 360.0);
	SX = C.ClipX * 0.5 + (D dot Y) / Dz * K;
	SY = C.ClipY * 0.5 - (D dot Z) / Dz * K;
	return true;
}

function Rect(Canvas C, float X, float Y, float W, float H)
{
	C.SetPos(X, Y);
	C.DrawTile(White, W, H, 0, 0, 1, 1);
}

// does box (x0,y0,x1,y1) overlap a label already drawn this frame?
function bool Hits(float X0, float Y0, float X1, float Y1)
{
	local int k;
	for (k = 0; k < NR; k++)
		if (X0 < RX1[k] && X1 > RX0[k] && Y0 < RY1[k] && Y1 > RY0[k])
			return true;
	return false;
}

function DrawLabel(Canvas C, Pawn P, int i)
{
	local float X, Y, EX, EY, TX, XL, YL, KW, VW, WW, WH, LH, LY, BW, BH, B0, B1, Rise;
	local string S, Ln, K, Val;
	local int j, n, Side, Tries;
	local float Scale;
	local PlayerPawn V;

	if (!Project(C, P.Location + vect(0,0,1) * (P.CollisionHeight + 6), X, Y))
		return;
	B0 = C.ClipX * BX0;                     // labels stay inside [B0, B1] (split view halves use the middle strip)
	B1 = C.ClipX * BX1;
	if (X < B0 || X > B1 || Y < 0 || Y > C.ClipY)
		return;
	// only bots the camera can actually see get a label (ghosts stay an X-ray on purpose)
	V = Con.Viewport.Actor;
	if (!V.FastTrace(P.Location + vect(0,0,1) * P.CollisionHeight * 0.6, V.Location + vect(0,0,1) * V.EyeHeight)
		&& !V.FastTrace(P.Location, V.Location + vect(0,0,1) * V.EyeHeight))
		return;
	Scale = C.ClipY / 1080.0;
	// measure the whole block first: word + key/value columns
	C.Font = FBig;
	C.StrLen(LWord[i], WW, WH);
	C.Font = FSmall;
	KW = 0;
	VW = 0;
	n = 0;
	LH = 0;
	S = LLines[i];
	while (S != "")
	{
		j = InStr(S, "/");
		if (j < 0) { Ln = S; S = ""; } else { Ln = Left(S, j); S = Mid(S, j + 1); }
		j = InStr(Ln, "~");
		if (j >= 0) { C.StrLen(Left(Ln, j), XL, YL); KW = FMax(KW, XL); Ln = Mid(Ln, j + 1); }
		C.StrLen(Ln, XL, YL);
		VW = FMax(VW, XL);
		LH = FMax(LH, YL);
		n++;
	}
	BW = FMax(WW, KW + 14 + VW);
	BH = WH + 8 * Scale + n * (LH + 2);
	// side: the asked one if it fits the bounds, else the other; then move up until no other label is hit
	Side = LSide[i];
	if (Side > 0 && X + (48 * Scale) + BW > B1 - 8)
		Side = -1;
	else if (Side < 0 && X - (48 * Scale) - BW < B0 + 8)
		Side = 1;
	Rise = LRise[i] * Scale;
	for (Tries = 0; Tries < 6; Tries++)
	{
		EY = Y - Rise;
		if (Side > 0) { TX = X + 48 * Scale; } else { TX = X - 48 * Scale - BW; }
		if (!Hits(TX, EY - WH - 4, TX + BW, EY - WH - 4 + BH))
			break;
		if (Tries == 0 && X - (48 * Scale) - BW >= B0 + 8 && X + (48 * Scale) + BW <= B1 - 8)
		{
			Side = -Side;                       // first try the other side
			continue;
		}
		Rise += BH * 0.6;
	}
	if (NR < 8)
	{
		RX0[NR] = TX; RX1[NR] = TX + BW; RY0[NR] = EY - WH - 4; RY1[NR] = EY - WH - 4 + BH;
		NR++;
	}
	EX = X + Side * 40 * Scale;
	C.DrawColor = LCol[i];
	C.Style = 1;
	Rect(C, X - 2 * Scale, Y - 2 * Scale, 4 * Scale, 4 * Scale);              // anchor
	Rect(C, X - 0.5 * Scale, EY, 1.5 * Scale, Y - EY);                      // riser
	if (Side > 0) Rect(C, X, EY, EX - X, 1.5 * Scale); else Rect(C, EX, EY, X - EX, 1.5 * Scale);
	C.Font = FBig;
	TX = EX + Side * 8 * Scale;
	if (Side < 0) TX -= WW;
	Shadowed(C, TX, EY - WH - 2 * Scale, LWord[i], 255, 255, 255);
	C.Font = FSmall;
	TX = EX + Side * 8 * Scale;
	if (Side < 0) TX -= KW + 14 + VW;                                        // the block ends at the leader
	S = LLines[i];
	LY = EY + 6 * Scale;
	while (S != "")
	{
		j = InStr(S, "/");
		if (j < 0) { Ln = S; S = ""; } else { Ln = Left(S, j); S = Mid(S, j + 1); }
		j = InStr(Ln, "~");
		if (j >= 0) { K = Left(Ln, j); Val = Mid(Ln, j + 1); } else { K = ""; Val = Ln; }
		Shadowed(C, TX, LY, K, 175, 186, 196);
		Shadowed(C, TX + KW + 14, LY, Val, 248, 250, 252);
		LY += LH + 2;
	}
}

// The readable mind tag (ddmv tag): centred over the bot's head, top to bottom: taunt, dice line, name, the big word,
// the code's state name, health bar, danger bar with the nerve line. A thin riser ties it to the head.
function DrawTag(Canvas C, Pawn P, int i)
{
	local float X, Y, Sc, WW, WH, NW, NH, CW, CH, SW, SH, RW, RH, BW, BarH, H, Top, Bot, CX, MaxW, YY, F, NX, XL, YL;
	local int Tries;
	local string CodeLine, SayLine;
	local PlayerPawn V;
	local vector Eye;

	if (!Project(C, P.Location + vect(0,0,1) * (P.CollisionHeight + 6), X, Y))
		return;
	if (X < -100 || X > C.ClipX + 100 || Y < -200 || Y > C.ClipY + 300)
		return;
	// no tag over a wall: a bot behind cover keeps its tag for half a second (no flicker past pillars), then it goes
	V = Con.Viewport.Actor;
	Eye = V.Location + vect(0,0,1) * V.EyeHeight;
	if (V.FastTrace(P.Location + vect(0,0,1) * P.CollisionHeight * 0.8, Eye) || V.FastTrace(P.Location, Eye))
		TSeen[i] = Level.TimeSeconds;
	if (Level.TimeSeconds - TSeen[i] > 0.5)
		return;
	Sc = C.ClipY / 1080.0;
	BW = 190 * Sc;
	BarH = 10 * Sc;
	C.Font = FName; C.StrLen(TName[i], NW, NH);
	C.Font = FHuge; C.StrLen(TWord[i], WW, WH);
	CodeLine = "";
	if (TCode[i] != "") CodeLine = "state " $ TCode[i];
	C.Font = FCode; C.StrLen(CodeLine, CW, CH);
	SW = 0; SH = 0; RW = 0; RH = 0;
	SayLine = "";
	if (TSay[i] != "") { SayLine = Chr(34) $ TSay[i] $ Chr(34); C.Font = FBig; C.StrLen(SayLine, SW, SH); SH += 4 * Sc; }
	if (TRoll[i] != "") { C.Font = FName; C.StrLen(TRoll[i], RW, RH); RH += 2 * Sc; }
	H = SH + RH + NH + WH * 0.9 + CH + 8 * Sc;
	if (THp[i] >= 0) H += BarH + 6 * Sc;
	if (TNerve[i] > -90) H += BarH + 10 * Sc;
	MaxW = FMax(FMax(FMax(WW, NW), FMax(SW, RW)), BW + 50 * Sc);
	CX = FClamp(X, MaxW / 2 + 12, C.ClipX - MaxW / 2 - 12);
	Bot = Y - TRise[i] * Sc;
	for (Tries = 0; Tries < 5; Tries++)
	{
		Top = Bot - H;
		if (!Hits(CX - MaxW / 2, Top, CX + MaxW / 2, Bot))
			break;
		Bot -= H * 0.55;
	}
	if (Bot - H < 10 * Sc)          // head near the top edge: keep the whole tag on screen (it may cover the bot)
	{
		Bot = H + 10 * Sc;
		Top = 10 * Sc;
	}
	if (NR < 8)
	{
		RX0[NR] = CX - MaxW / 2; RX1[NR] = CX + MaxW / 2; RY0[NR] = Top; RY1[NR] = Bot;
		NR++;
	}
	C.Style = 1;
	C.DrawColor = TCol[i];
	if (Y - 6 * Sc > Bot + 4 * Sc)
		Rect(C, X - 0.75 * Sc, Bot + 4 * Sc, 1.5 * Sc, Y - 6 * Sc - Bot - 4 * Sc);   // riser down to the head
	Rect(C, X - 2.5 * Sc, Y - 2.5 * Sc, 5 * Sc, 5 * Sc);                              // anchor on the head
	YY = Top;
	if (SayLine != "")
	{
		C.Font = FBig;
		Shadowed(C, CX - SW / 2, YY, SayLine, 255, 232, 120);
		YY += SH;
	}
	if (TRoll[i] != "")
	{
		C.Font = FName;
		Shadowed(C, CX - RW / 2, YY, TRoll[i], 255, 190, 60);
		YY += RH;
	}
	C.Font = FName;
	Shadowed(C, CX - NW / 2, YY, TName[i], TCol[i].R, TCol[i].G, TCol[i].B);
	YY += NH;
	C.Font = FHuge;
	Shadowed(C, CX - WW / 2, YY - WH * 0.08, TWord[i], 255, 255, 255);
	YY += WH * 0.9;
	if (CodeLine != "")
	{
		C.Font = FCode;
		Shadowed(C, CX - CW / 2, YY, CodeLine, 165, 176, 188);
	}
	YY += CH + 8 * Sc;
	if (THp[i] >= 0)
	{
		F = FClamp(THp[i] / 100.0, 0, 1);
		C.DrawColor.R = 10; C.DrawColor.G = 10; C.DrawColor.B = 12;
		Rect(C, CX - BW / 2 - Sc, YY - Sc, BW + 2 * Sc, BarH + 2 * Sc);
		if (THp[i] < 30) { C.DrawColor.R = 255; C.DrawColor.G = 70; C.DrawColor.B = 50; }
		else { C.DrawColor.R = 120; C.DrawColor.G = 230; C.DrawColor.B = 110; }
		Rect(C, CX - BW / 2, YY, BW * F, BarH);
		C.Font = FCode;
		C.StrLen(string(int(THp[i])), XL, YL);
		Shadowed(C, CX + BW / 2 + 6 * Sc, YY + BarH / 2 - YL / 2, string(int(THp[i])), 235, 240, 245);
		C.StrLen("health", XL, YL);
		Shadowed(C, CX - BW / 2 - 6 * Sc - XL, YY + BarH / 2 - YL / 2, "health", 165, 176, 188);
		YY += BarH + 6 * Sc;
	}
	if (TNerve[i] > -90)
	{
		YY += 4 * Sc;
		F = FClamp((TDanger[i] + 1.0) / 2.0, 0, 1);
		NX = CX - BW / 2 + BW * FClamp((TNerve[i] + 1.0) / 2.0, 0, 1);
		C.DrawColor.R = 10; C.DrawColor.G = 10; C.DrawColor.B = 12;
		Rect(C, CX - BW / 2 - Sc, YY - Sc, BW + 2 * Sc, BarH + 2 * Sc);
		// red = the bot's attitude really is fear (it re-checks danger against nerve only at its decisions)
		if (TFear[i] != 0) { C.DrawColor.R = 255; C.DrawColor.G = 60; C.DrawColor.B = 40; }
		else { C.DrawColor.R = 230; C.DrawColor.G = 200; C.DrawColor.B = 90; }
		Rect(C, CX - BW / 2, YY, BW * F, BarH);
		C.DrawColor.R = 255; C.DrawColor.G = 255; C.DrawColor.B = 255;
		Rect(C, NX - Sc, YY - 4 * Sc, 2.5 * Sc, BarH + 8 * Sc);                       // the nerve line
		C.Font = FCode;
		C.StrLen("danger", XL, YL);
		Shadowed(C, CX - BW / 2 - 6 * Sc - XL, YY + BarH / 2 - YL / 2, "danger", 165, 176, 188);
		if (TFear[i] != 0)
			Shadowed(C, CX + BW / 2 + 6 * Sc, YY + BarH / 2 - YL / 2, "FEAR", 255, 80, 60);
		else
			Shadowed(C, CX + BW / 2 + 6 * Sc, YY + BarH / 2 - YL / 2, "nerve", 235, 240, 245);
	}
}

// UT's own HUD look: text with a hard 1-pixel black drop shadow, no plates
function Shadowed(Canvas C, float X, float Y, string S, byte R, byte G, byte B)
{
	C.DrawColor.R = 0; C.DrawColor.G = 0; C.DrawColor.B = 0;
	C.SetPos(X + 1, Y + 1);
	C.DrawText(S, false);
	C.SetPos(X + 2, Y + 2);
	C.DrawText(S, false);
	C.DrawColor.R = R; C.DrawColor.G = G; C.DrawColor.B = B;
	C.SetPos(X, Y);
	C.DrawText(S, false);
}

function DrawGhost(Canvas C, int i)
{
	local Pawn B;
	local float X0, Y0, X1, Y1, D, T, XL, YL;
	local int k, n;

	C.DrawColor = GCol[i];
	C.DrawActor(G[i], true, false);                                          // UnrealEd-style wireframe
	B = FindPawn(GBy[i]);
	if (B != None && Project(C, B.Location + vect(0,0,1) * (B.CollisionHeight + 6), X0, Y0)
		&& Project(C, G[i].Location + vect(0,0,1) * (G[i].CollisionHeight + 6), X1, Y1))
	{
		D = Sqrt((X1 - X0) * (X1 - X0) + (Y1 - Y0) * (Y1 - Y0));
		n = D / (9 * C.ClipY / 1080.0);
		for (k = 1; k < n; k++)                                               // the belief: a dotted thread
		{
			T = float(k) / n;
			Rect(C, X0 + (X1 - X0) * T - 1, Y0 + (Y1 - Y0) * T - 1, 2.5 * C.ClipY / 1080.0, 2.5 * C.ClipY / 1080.0);
		}
	}
	if (GText[i] != "" && Project(C, G[i].Location - vect(0,0,1) * 50, X1, Y1))
	{
		C.Font = FName;                                                      // readable on a phone
		C.StrLen(GText[i], XL, YL);
		Shadowed(C, X1 - XL / 2, Y1 + 4, GText[i], GCol[i].R, GCol[i].G, GCol[i].B);
		if (NR < 8)                                                          // tags drawn later keep clear of it
		{
			RX0[NR] = X1 - XL / 2; RX1[NR] = X1 + XL / 2; RY0[NR] = Y1 + 4; RY1[NR] = Y1 + 4 + YL;
			NR++;
		}
	}
}

function DrawRoute(Canvas C, int s)
{
	local int k;
	local float X, Y, R;
	C.DrawColor = RCol[s];
	C.Style = 1;
	for (k = 0; k < RN[s]; k++)
		if (Project(C, RP[s * 12 + k], X, Y))
		{
			R = (3.5 - 0.15 * k) * C.ClipY / 1080.0;
			Rect(C, X - R / 2, Y - R / 2, R, R);
		}
}

// world marker: four corner brackets around the spot (UnrealEd's selection look) and a caption under it
function DrawMark(Canvas C, int i)
{
	local float X, Y, R, L, T, XL, YL;
	if (!Project(C, MP[i], X, Y))
		return;
	T = 1.5 * C.ClipY / 1080.0;
	R = 14 * C.ClipY / 1080.0;
	L = 6 * C.ClipY / 1080.0;
	C.DrawColor = MCol[i];
	C.Style = 1;
	Rect(C, X - R, Y - R, L, T); Rect(C, X - R, Y - R, T, L);
	Rect(C, X + R - L, Y - R, L, T); Rect(C, X + R - T, Y - R, T, L);
	Rect(C, X - R, Y + R - T, L, T); Rect(C, X - R, Y + R - L, T, L);
	Rect(C, X + R - L, Y + R - T, L, T); Rect(C, X + R - T, Y + R - L, T, L);
	if (MText[i] != "")
	{
		C.Font = FSmall;
		C.StrLen(MText[i], XL, YL);
		Shadowed(C, X - XL / 2, Y + R + 3, MText[i], MCol[i].R, MCol[i].G, MCol[i].B);
	}
}

function DrawEyes(Canvas C)
{
	local Pawn P;
	local float X, Y, W, H, XL, YL, B;
	local rotator R;
	local bool bWasHidden, bWeapHidden;
	P = FindPawn(EyeId);
	if (P == None)
		return;
	W = C.ClipX * EyeW; H = W * 9 / 16; X = C.ClipX * EyeX; Y = C.ClipY * EyeY;
	B = 2 * C.ClipY / 1080.0;
	C.DrawColor.R = 0; C.DrawColor.G = 0; C.DrawColor.B = 0;
	Rect(C, X - B, Y - B, W + 2 * B, H + 2 * B);
	// In demo playback other players' ViewRotation / EyeHeight are not replicated (stale: the view stares into a wall);
	// the body rotation is, every frame. Level look, standard eye height.
	R = P.Rotation;
	R.Pitch = 0;
	R.Roll = 0;
	// The portal would draw the bot's own third-person body and weapon from inside its head: hide them for this
	// render only, and put the eye a little in front of the face (hit effects spawn at the body).
	bWasHidden = P.bHidden;
	P.bHidden = true;
	if (P.Weapon != None) { bWeapHidden = P.Weapon.bHidden; P.Weapon.bHidden = true; }
	C.DrawPortal(int(X), int(Y), int(W), int(H), P,
		P.Location + vect(0,0,1) * P.BaseEyeHeight + vector(R) * 18, R, 90);
	P.bHidden = bWasHidden;
	if (P.Weapon != None) P.Weapon.bHidden = bWeapHidden;
	C.DrawColor.R = 230; C.DrawColor.G = 236; C.DrawColor.B = 242;
	C.Font = FSmall;
	C.StrLen(EyeCap, XL, YL);
	Shadowed(C, X, Y + H + 6, EyeCap, 230, 236, 242);
}

function Draw(Canvas C)
{
	local int i;
	local Pawn P;
	if (FSmall == None)
	{
		FSmall = Font(DynamicLoadObject("UWindowFonts.Tahoma17", class'Font'));     // UT's own menu fonts (1999 UI)
		FBig = Font(DynamicLoadObject("UWindowFonts.TahomaB30", class'Font'));
		White = Texture(DynamicLoadObject("UWindow.WhiteTexture", class'Texture'));
	}
	if (FHuge == None)
	{
		FHuge = Font(DynamicLoadObject("LadderFonts.UTLadder54", class'Font'));       // UT's ladder / title font
		FName = Font(DynamicLoadObject("UWindowFonts.TahomaB27", class'Font'));       // sizes read on a phone at 1080p
		FCode = Font(DynamicLoadObject("UWindowFonts.Tahoma20", class'Font'));
	}
	if (FBig == None) FBig = Font'Engine.BigFont';
	if (FSmall == None) FSmall = Font'Engine.MedFont';
	if (FHuge == None) FHuge = FBig;
	if (FName == None) FName = FSmall;
	if (FCode == None) FCode = FSmall;
	C.Reset();
	NR = 0;
	if (FPId >= 0)
		DrawFPWeapon(C);
	for (i = 0; i < 4; i++)
		if (G[i] != None)
			DrawGhost(C, i);
	for (i = 0; i < 4; i++)
		if (MOn[i] != 0)
			DrawMark(C, i);
	for (i = 0; i < 4; i++)
		DrawRoute(C, i);
	for (i = 0; i < NL; i++)
	{
		P = FindPawn(LId[i]);
		if (P != None)
			DrawLabel(C, P, i);
	}
	for (i = 0; i < NT; i++)
	{
		P = FindPawn(TId[i]);
		if (P != None)
			DrawTag(C, P, i);
	}
	if (EyeId >= 0)
		DrawEyes(C);
}

defaultproperties
{
	RemoteRole=ROLE_None
}
