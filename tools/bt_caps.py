r"""List the BunnyTrack demos in which you capped -> output\bt-caps.json + a readable output\bt-caps.txt.

In many BunnyTrack demos the recorder only idles or spectates (F5 behind other players). The scan's events.json has
every flag capture ("<name> captured the ... flag"), so a cap by you is a `flag_captured` event with player == you.
Per demo: the demo times of your caps, the caps by everyone, and the server label. (Grab-to-cap time says nothing in
BunnyTrack: the flag sits at the end of the course, so the cap follows the grab within a second or two.) BunnyTrack = the file name starts with BT- / CTF-BT- / BT+, or the scan saw
BunnyTrack messages. Demos are not filtered by server (BunnyTrack servers differ from the CTF ones).

usage: python bt_caps.py [--player NAME]
"""
import argparse, glob, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ddconfig import ME, OUT, SCANS, demo_server  # noqa: E402

BT_NAME = re.compile(r"^(CTF-)?BT[-+]", re.I)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--player", default=ME)
    a = ap.parse_args()
    me = a.player.lower()
    rows = []
    for f in sorted(glob.glob(os.path.join(glob.escape(SCANS), "*.events.json"))):
        demo = os.path.basename(f)[:-len(".events.json")]
        try:
            j = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        ev = j.get("events", [])
        bt = BT_NAME.match(demo) or any("BunnyTrack" in (e.get("text") or "") or "BTPlusPlus" in (e.get("text") or "") for e in ev[:200])
        if not bt:
            continue
        caps = []
        for e in (x for x in ev if x.get("type") == "flag_captured"):
            # some servers announce a capture twice: same player within a second = one cap
            if not any(c.get("player") == e.get("player") and abs(c["t"] - e["t"]) < 1.0 for c in caps[-3:]):
                caps.append(e)
        mine = [{"t": round(e["t"], 2)} for e in caps if (e.get("player") or "").lower() == me]
        rows.append({"demo": demo, "length": round(j.get("length") or 0), "server": demo_server(demo),
                     "myCaps": mine, "allCaps": len(caps)})
    rows.sort(key=lambda r: (-len(r["myCaps"]), r["demo"]))
    with open(os.path.join(OUT, "bt-caps.json"), "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1)
    capped = [r for r in rows if r["myCaps"]]
    lines = [f"BunnyTrack demos scanned: {len(rows)}; with a cap by {a.player}: {len(capped)}; "
             f"caps by {a.player}: {sum(len(r['myCaps']) for r in capped)}", ""]
    for r in capped:
        at = ", ".join(f"{c['t']:.0f}s" for c in r["myCaps"][:12]) + (" ..." if len(r["myCaps"]) > 12 else "")
        lines.append(f"{len(r['myCaps']):3}  {r['demo']}  [{r['server'] or '?'}]  ({r['allCaps']} caps by all)  at {at}")
    with open(os.path.join(OUT, "bt-caps.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines[:40]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
