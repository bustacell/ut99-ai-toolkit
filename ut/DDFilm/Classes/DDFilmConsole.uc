// DDFilmConsole - a console that draws and opens nothing (used only through the film's own ini, see Film-Map.ps1):
// no chat or kill lines over the picture, no menu. Esc ends the take (DDFilmSpectator.ShowMenu).
class DDFilmConsole extends Console;

event PostRender(canvas Canvas) {}
event Message(PlayerReplicationInfo PRI, coerce string Msg, name N) {}

defaultproperties
{
}
