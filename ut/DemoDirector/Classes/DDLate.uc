//=============================================================================
// DDLate - runs DDWatcher.StrayFix after the played level's update and before the frame is drawn.
// It lives in the entry level, which the game updates after the level being played. A frame-locked recorder
// (UTMovieMaker) reads the demo inside the level's update, after DDWatcher's Tick: a stray beam that arrives there
// would be drawn once before the next Tick hides it. It reaches the watcher through the console only, so that it
// never holds on to a level that is gone.
//=============================================================================
class DDLate extends Actor;

var DDConsole Con;

event Tick(float DeltaTime)
{
	if (Con != None && Con.Watcher != None && Con.Watcher.bBeamFix)
	{
		Con.Watcher.StrayFix();
		Con.Watcher.RingFix();
	}
}

defaultproperties
{
	bHidden=True
	RemoteRole=ROLE_None
	DrawType=DT_None
}
