// DDFlyHUD - draws nothing (a clean picture for the flythrough capture), or a black screen while the live flight
// waits to start (DDFlyConsole.bBlack): the recording is cut at the first picture after the black.
class DDFlyHUD extends HUD;

simulated function PostRender(canvas Canvas)
{
	local DDFlyConsole C;
	if (PlayerPawn(Owner) == None || PlayerPawn(Owner).Player == None)
		return;
	C = DDFlyConsole(PlayerPawn(Owner).Player.Console);
	if (C == None || !C.bBlack)
		return;
	Canvas.Reset();
	Canvas.Style = ERenderStyle.STY_Normal;
	Canvas.DrawColor.R = 0;
	Canvas.DrawColor.G = 0;
	Canvas.DrawColor.B = 0;
	Canvas.SetPos(0, 0);
	Canvas.DrawTile(Texture'Engine.WhiteTexture', Canvas.ClipX, Canvas.ClipY, 0, 0, 1, 1);
}

defaultproperties
{
}
