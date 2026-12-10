r"""Label every demo with the server it was recorded on -> output\demo-servers.json.

A UT99 demo has no "server" field. But the server's name travels in the recording: the GameReplicationInfo, admin
mods (Nexgen: serverName / altServerName), TeamSpeak/IRC bridges, welcome and stats messages ("Stats now available at
...", "--- ComboGib CTF -- London --- example.com"). Network data is bit-packed, so most of those strings sit at a
bit offset and are invisible to a plain text search: this tool searches the file at all 8 bit offsets. It reads only
the first --mb megabytes of each demo (the join data comes first), never changes a demo.

Server families come from config.json:
  "serverFamilies": {"MyLeague": "myleague\\.com|MyLeague", "OtherClan": "//OC//"}   name -> regex (case ignored)
  "serverByFolder": {"D:\\Demos\\From2020": "OtherClan"}   fallback for a folder's demos where no family was found
  "serverAllow":    ["MyLeague"]   the families the film tools use by default (see ddconfig.server_ok)
A demo whose strings match no family keeps server = null (and its best server-name strings in "names").

usage: python demo_servers.py [--mb 6] [--only-new] [--demo NAME ...]
"""
import argparse, collections, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ddconfig  # noqa: E402
from ddconfig import CFG, OUT, demo_id, demo_index  # noqa: E402

try:
    import numpy as np
except ImportError:          # slower fallback, same result
    np = None

NAME_PATS = [
    re.compile(rb'(?:serverName|altServerName \d+|ServerName) "([\x20-\x7e]{3,80}?)"'),
    re.compile(rb'ATS CN [\w.\-]+ \d+ "([\x20-\x7e]{3,80}?)"'),
    re.compile(rb'(-{2,3} [\x20-\x7e]{3,70}? -{2,3} [\w.\-]+\.(?:com|net|org|de|eu|uk|it|fr|pl|ru|nl))'),
    re.compile(rb'Welcome to (?:the )?([\x20-\x7e]{3,60}?) server'),
    re.compile(rb'Stats now available at ([\w.\-]+\.[a-z]{2,4})'),
    # a whole string that ends in "server" (the GRI server name, e.g. "- XX - Some Mode server"); chat lines
    # ("Name: nice server") are dropped below
    re.compile(rb'(?<![\x20-\x7e])([\x20-\x7e]{8,70}? [Ss]erver)(?![\x20-\x7e])'),
    re.compile(rb'((?:https?://|www\.)[\w.\-]+\.[a-z]{2,4})'),
]
CHAT = re.compile(r': |^\d\d[.:]\d\d')     # "Name: text", "28.02.25 > 22:28 ..." = chat, not a server name


def shifted(b, k):
    if k == 0:
        return b
    if np is not None:
        a = np.frombuffer(b, dtype=np.uint8).astype(np.uint16)
        return (((a[:-1] >> k) | (a[1:] << (8 - k))) & 0xFF).astype(np.uint8).tobytes()
    return (int.from_bytes(b, "little") >> k).to_bytes(len(b), "little")


def families():
    return {n: re.compile(p.encode("latin-1"), re.I) for n, p in CFG.get("serverFamilies", {}).items()}


def folder_label(path):
    p = os.path.normcase(os.path.abspath(path))
    for d, fam in CFG.get("serverByFolder", {}).items():
        d = os.path.normcase(os.path.abspath(ddconfig._abs(d)))
        if p.startswith(d.rstrip("\\/") + os.sep):
            return fam
    return None


def label(path, fams, mb):
    with open(path, "rb") as f:
        b = f.read(int(mb * 1048576))
    names = collections.Counter()
    for k in range(8):
        s = shifted(b, k)
        for pat in NAME_PATS:
            for m in pat.finditer(s):
                t = m.group(1).decode("latin-1").strip()
                if not CHAT.search(t):
                    names[t] += 1
    # Families are matched only against server-name strings: a clan tag in player names ("<TAG>Player") or chat
    # says nothing about the server.
    hits = collections.Counter()
    for t, n in names.items():
        for fam, rx in fams.items():
            if rx.search(t.encode("latin-1")):
                hits[fam] += n
    fam, how = None, None
    if hits and max(hits.values()) > 0:
        fam, how = hits.most_common(1)[0][0], "text"
    elif folder_label(path):
        fam, how = folder_label(path), "folder"
    return {"server": fam, "how": how, "hits": {k: v for k, v in hits.items() if v},
            "names": [n for n, _ in names.most_common(3)]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--mb", type=float, default=6, help="megabytes read per demo (default 6)")
    ap.add_argument("--only-new", action="store_true", help="keep existing labels, add demos not labelled yet")
    ap.add_argument("--demo", action="append", default=[], help="only these demo files (paths)")
    ap.add_argument("--out", default=os.path.join(OUT, "demo-servers.json"))
    a = ap.parse_args()
    fams = families()
    if not fams:
        print("note: no serverFamilies in config.json; only server-name strings are collected")
    old = {}
    if os.path.isfile(a.out):
        with open(a.out, encoding="utf-8") as f:
            old = json.load(f)
    paths = a.demo or [p for lst in demo_index().values() for p, _ in lst]
    out = dict(old) if (a.only_new or a.demo) else {}
    n = 0
    for p in sorted(paths):
        i = demo_id(p)
        if a.only_new and i in old:
            continue
        try:
            out[i] = dict(label(p, fams, a.mb), file=os.path.basename(p))
        except OSError as e:
            print(f"skip {p}: {e}")
            continue
        n += 1
        if n % 200 == 0:
            print(f"{n} demos labelled")
            tmp = a.out + ".part"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(out, f, indent=0)
            os.replace(tmp, a.out)
    with open(a.out + ".part", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=0)
    os.replace(a.out + ".part", a.out)
    c = collections.Counter((v["server"] or "(unknown)", v["how"] or "-") for v in out.values())
    print(f"{len(out)} demos labelled ({n} this run) -> {a.out}")
    for (s, how), k in c.most_common():
        print(f"  {k:6}  {s}  [{how}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
