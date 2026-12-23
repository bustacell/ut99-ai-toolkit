//=============================================================================
// DDBlankHUD - draws nothing. Swapped in by DDWatcher for clean cinematic shots
// (no HUD, crosshair, messages); the original HUD is restored afterwards.
//=============================================================================
class DDBlankHUD extends HUD;

var DDConsole Con;

// last pass over the actors before the frame is drawn, see DDWatcher.BeforeFrame
simulated event PreRender(canvas Canvas)
{
	if (Con != None && Con.Watcher != None)
		Con.Watcher.BeforeFrame();
}

simulated event PostRender(canvas Canvas)
{
	if (Con != None && Con.Watcher != None)
		Con.Watcher.EndFrame();
}

simulated function Message(PlayerReplicationInfo PRI, coerce string Msg, name MsgType) {}
simulated function LocalizedMessage(class<LocalMessage> Message, optional int Switch, optional PlayerReplicationInfo RelatedPRI_1, optional PlayerReplicationInfo RelatedPRI_2, optional Object OptionalObject, optional string CriticalString) {}

defaultproperties
{
	RemoteRole=ROLE_None
}
