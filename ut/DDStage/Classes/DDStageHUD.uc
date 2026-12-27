// DDStageHUD - draws nothing, or a black screen before and after the scene (stage.py finds the start by it).
class DDStageHUD extends HUD;

simulated function PostRender(canvas Canvas)
{
	local DDStageConsole C;

	if (PlayerPawn(Owner) == None || PlayerPawn(Owner).Player == None)
		return;
	C = DDStageConsole(PlayerPawn(Owner).Player.Console);
	if (C == None || !C.bBlack)
		return;
	Canvas.Reset();
	Canvas.Style = ERenderStyle.STY_Normal;
	Canvas.DrawColor.R = 0; Canvas.DrawColor.G = 0; Canvas.DrawColor.B = 0;
	Canvas.SetPos(0, 0);
	Canvas.DrawTile(Texture'Engine.WhiteTexture', Canvas.ClipX, Canvas.ClipY, 0, 0, 1, 1);
}
