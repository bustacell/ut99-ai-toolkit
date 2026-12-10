r"""Install the packages a demo needs but this UT install lacks (custom maps, mods, BunnyTrack, anti-cheat versions).

A demo can only play back when every package it was recorded with is there in exactly that version (same GUID). When
one is missing, UT logs "Cannot play demo due to missing packages: ..." and stops; Start-UTDemo (tools\UTDirector.psm1)
then fails at once and writes runtime\missing_packages.json: per demo, each missing package with the GUID, size and file
name the demo expects. This tool installs those packages the way UT's own download does: into Cache\<GUID>.uxx plus a
line "<GUID>=<file name>" in Cache\cache.ini, so nothing in System\ is replaced and other versions keep working.

  python tools\install_packages.py --source D:\downloads\packages          files you already have (.u/.utx/.unr/... or .uz)
  python tools\install_packages.py --redirect https://example.org/redirect/   download <file>.uz from a redirect server
  python tools\install_packages.py --list                                   only show what is missing and what is cached

Downloads happen only with --redirect, and only from the address you give: ask the user first (the toolkit's rule is
"ask before every download"). It sends one request at a time with a pause between them (--delay, default 30-60 s) and
stops at once on HTTP 429. Every file is checked before it is installed: a UT package with the expected GUID (read from
its header) and the expected size. A wrong version is never installed. cache.ini is backed up into backups\ before the
first change.

.uz files are unpacked with UT's own ucc.exe ("ucc decompress"). ucc always writes the result into System\, so a file of
the same name there is moved aside for that moment and put back afterwards; the result is moved out of System\ at once.
"""
import argparse
import json
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

PKG_TAG = 0x9E2A83C1
USER_AGENT = "UT99-AI-Toolkit-install_packages/1.0"


# --- package files -----------------------------------------------------------------------------------------------
def package_guid(path):
    """GUID of a UT package as UT logs it (32 upper-case hex digits), or None if the file is no UT package.
    Header: tag, version, licensee, flags, 6 counts/offsets (36 bytes), then (version >= 68) the GUID as 4 uint32."""
    with open(path, "rb") as f:
        b = f.read(52)
    if len(b) < 52:
        return None
    tag, ver = struct.unpack_from("<IH", b, 0)
    if tag != PKG_TAG or ver < 68:
        return None
    return "".join("%08X" % x for x in struct.unpack_from("<4I", b, 36))


def check_package(path, guid, size=0):
    """'' when the file is the expected package, else the reason it is not."""
    got = package_guid(path)
    if got is None:
        return "not a UT package"
    if guid and got != guid.upper():
        return f"other version (GUID {got}, demo wants {guid.upper()})"
    if size and os.path.getsize(path) != size:
        return f"size {os.path.getsize(path)} != expected {size}"
    return ""


# --- cache.ini ---------------------------------------------------------------------------------------------------
def read_cache_ini(path):
    """GUIDs (upper case) listed in cache.ini's [Cache] section."""
    out = set()
    if not os.path.isfile(path):
        return out
    sec = None
    for line in open(path, encoding="latin-1"):
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            sec = s[1:-1].lower()
        elif sec == "cache" and "=" in s:
            out.add(s.split("=", 1)[0].strip().upper())
    return out


def add_to_cache_ini(path, guid, fname):
    """Add "<GUID>=<fname>" to the [Cache] section (created if missing). Returns False if the GUID was there."""
    guid = guid.upper()
    lines = open(path, encoding="latin-1").read().splitlines() if os.path.isfile(path) else []
    sec = None
    end = None   # index after the last line of [Cache]
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            sec = s[1:-1].lower()
            if sec == "cache":
                end = i + 1
        elif sec == "cache":
            if "=" in s and s.split("=", 1)[0].strip().upper() == guid:
                return False
            if s:
                end = i + 1
    if end is None:
        lines += (["", "[Cache]"] if lines else ["[Cache]"])
        end = len(lines)
    lines.insert(end, f"{guid}={fname}")
    with open(path, "w", encoding="latin-1", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    return True


# --- missing list ------------------------------------------------------------------------------------------------
def load_missing(path):
    """runtime\\missing_packages.json -> {guid or pkg: entry}, one entry per package over all demos."""
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    out = {}
    for demo, pkgs in data.items():
        for p in pkgs if isinstance(pkgs, list) else [pkgs]:
            key = (p.get("guid") or p["pkg"]).upper()
            e = out.setdefault(key, dict(p, demos=[]))
            e["demos"].append(demo)
    return out


PKG_EXTS = (".u", ".utx", ".umx", ".uax", ".unr")


def file_names(entry):
    """Candidate file names for a package. UT logs a real name (e.g. "Textures.utx") only sometimes; mostly the demo
    names the file <GUID>.uxx, even when it is missing, so every package extension is a candidate (.u first). The
    GUID check decides which file is the right one."""
    fn = entry.get("fname") or ""
    if fn and not fn.lower().endswith(".uxx"):
        return [fn]
    return [entry["pkg"] + ext for ext in PKG_EXTS]


def file_name(entry):
    return file_names(entry)[0]


# --- old UT installs ---------------------------------------------------------------------------------------------
UT_DIRS = ("System", "Maps", "Textures", "Sounds", "Music")


def read_cache_ini_names(path):
    """GUID (upper case) -> file name, from a cache.ini."""
    out = {}
    with open(path, encoding="latin-1") as f:
        for line in f:
            s = line.strip()
            if len(s) > 33 and s[32] == "=" and all(c in "0123456789abcdefABCDEF" for c in s[:32]):
                out[s[:32].upper()] = s[33:]
    return out


def index_ut_install(root):
    """{GUID: (path, real file name)} of every package in another UT install (an old backup, a friend's copy):
    Cache\\<GUID>.uxx named through its cache.ini, plus System/Maps/Textures/Sounds/Music. Only reads it."""
    out = {}
    cache = os.path.join(root, "Cache")
    ini = os.path.join(cache, "cache.ini")
    if os.path.isfile(ini):
        for g, n in read_cache_ini_names(ini).items():
            p = os.path.join(cache, g + ".uxx")
            if os.path.isfile(p):
                out[g] = (p, n)
    for sub in UT_DIRS:
        d = os.path.join(root, sub)
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if not fn.lower().endswith(PKG_EXTS):
                continue
            p = os.path.join(d, fn)
            try:
                g = package_guid(p)
            except OSError:
                continue
            if g and g not in out:
                out[g] = (p, fn)
    return out


# --- getting a file ----------------------------------------------------------------------------------------------
def find_local(source, fname):
    for name in (fname, fname + ".uz"):
        p = os.path.join(source, name)
        if os.path.isfile(p):
            return p
    return None


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    tmp = dest + ".part"
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as f:
        shutil.copyfileobj(resp, f)
    os.replace(tmp, dest)
    return dest


def decompress(ucc, uz_path, fname, workdir):
    """Unpack a .uz with ucc; returns the unpacked file in workdir. ucc writes into System\\: see the module doc."""
    system = os.path.dirname(ucc)
    target = os.path.join(system, fname)
    parked = None
    if os.path.exists(target):
        parked = target + ".install_packages-parked"
        os.replace(target, parked)
    try:
        r = subprocess.run([ucc, "decompress", os.path.abspath(uz_path)], cwd=system, capture_output=True,
                           text=True, errors="replace", timeout=300)
        if not os.path.isfile(target):
            raise RuntimeError(f"ucc decompress gave no {fname}: {(r.stdout + r.stderr).strip()[-300:]}")
        out = os.path.join(workdir, fname)
        shutil.move(target, out)
        return out
    finally:
        if parked:
            if os.path.exists(target):
                os.remove(target)
            os.replace(parked, target)


# --- main --------------------------------------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--missing", help="missing list (default runtime\\missing_packages.json)")
    ap.add_argument("--source", help="folder with package files you already have (plain or .uz)")
    ap.add_argument("--redirect", help="redirect server base URL; <file>.uz is downloaded from it (ask first)")
    ap.add_argument("--delay", type=float, nargs=2, default=(30.0, 60.0), metavar=("MIN", "MAX"),
                    help="seconds between two downloads (random in this range)")
    ap.add_argument("--source-ut", action="append", default=[], metavar="UT_DIR",
                    help="another UT install to take packages from by GUID (its Cache, System, Maps, ...); repeatable")
    ap.add_argument("--from-config", action="store_true",
                    help="also use config.json's packageSources (UT installs) as --source-ut")
    ap.add_argument("--demo", action="append", default=[], help="only the packages of this demo (file name without .dem)")
    ap.add_argument("--unrealarchive", action="store_true",
                    help="look up what is still missing on unrealarchive.org and fetch it from its own mirrors (ask first)")
    ap.add_argument("--list", action="store_true", help="only list what is missing and what is already cached")
    a = ap.parse_args(argv)

    import ddconfig
    missing_file = a.missing or os.path.join(ddconfig.ROOT, "runtime", "missing_packages.json")
    if not os.path.isfile(missing_file):
        print(f"No missing list at {missing_file}: no scan has hit a missing package yet.")
        return 0
    cache = os.path.join(ddconfig.UT, "Cache")
    cache_ini = os.path.join(cache, "cache.ini")
    ucc = os.path.join(ddconfig.UT, "System", "ucc.exe")
    have = read_cache_ini(cache_ini)

    if a.from_config:
        a.source_ut += [ddconfig._abs(p) for p in ddconfig.CFG.get("packageSources", [])]
    ut_index = {}
    for root in a.source_ut:
        if os.path.isdir(root):
            for g, v in index_ut_install(root).items():
                ut_index.setdefault(g, v)
        else:
            print(f"(skipping {root}: not there)")
    wanted = {d.lower() for d in a.demo}

    todo = []
    for key, e in sorted(load_missing(missing_file).items(), key=lambda kv: kv[1].get("size", 0)):
        if wanted and not wanted & {d.lower() for d in e["demos"]}:
            continue
        guid = (e.get("guid") or "").upper()
        done = guid and guid in have and os.path.isfile(os.path.join(cache, guid + ".uxx"))
        print(f"{'cached ' if done else 'MISSING'} {file_name(e):40} {guid or '(GUID unknown)':32} "
              f"{e.get('size', 0):>10,} B  ({len(e['demos'])} demo(s))")
        if not done:
            todo.append(e)
    if a.list or not todo:
        print(f"{len(todo)} to install.")
        return 0
    if not (a.source or a.redirect or ut_index or a.unrealarchive):
        ap.error("give --source, --source-ut/--from-config, --unrealarchive and/or --redirect to install them")
    ua_work = os.path.join(ddconfig.ROOT, "runtime", "unrealarchive")

    backed_up = False
    ok, failed = 0, []
    work = tempfile.mkdtemp(prefix="install_packages_")
    last_dl = [0.0]

    def fetch(names):
        """(path, file name) of the first candidate found locally, else downloaded; (None, None) if none."""
        for fn in names:
            src = find_local(a.source, fn) if a.source else None
            if src:
                return src, fn
        for fn in names if a.redirect else []:
            wait = random.uniform(*a.delay) - (time.time() - last_dl[0])
            if last_dl[0] and wait > 0:
                print(f"  waiting {wait:.0f} s before the next download")
                time.sleep(wait)
            url = a.redirect.rstrip("/") + "/" + urllib.request.quote(fn) + ".uz"
            try:
                return download(url, os.path.join(work, fn + ".uz")), fn
            except urllib.error.HTTPError as err:
                if err.code != 404:
                    raise
            finally:
                last_dl[0] = time.time()
        return None, None

    try:
        for e in todo:
            names, guid, size = file_names(e), (e.get("guid") or "").upper(), int(e.get("size") or 0)
            fname = names[0]
            if not guid:
                failed.append((fname, "GUID unknown (the demo log had no USES line for it)"))
                continue
            try:
                if guid in ut_index:                 # this exact version from another UT install
                    src, real = ut_index[guid]
                    if not real.lower().endswith(".uxx"):
                        fname = real
                else:
                    src, fname = fetch(names) if (a.source or a.redirect) else (None, None)
                if not src and a.unrealarchive:
                    import unrealarchive
                    ua_name = e.get("fname") or ""
                    if not ua_name or ua_name.lower().endswith(".uxx"):
                        ua_name = e["pkg"] + ".uxx"          # extension unknown: any file of that name
                    try:
                        src, fname = unrealarchive.fetch(ua_name, lambda p: check_package(p, guid, size) == "", ua_work)
                    except unrealarchive.RateLimited:
                        print("  unrealarchive: HTTP 429 (too many requests): stopping.")
                        failed.append((names[0], "rate limited"))
                        break
                if not src:
                    failed.append((names[0], "not found (tried " + ", ".join(names) + ")"))
                    continue
                pkg = decompress(ucc, src, fname, work) if src.lower().endswith(".uz") else src
                why = check_package(pkg, guid, size)
                if why:
                    failed.append((fname, why))
                    continue
                if not backed_up and os.path.isfile(cache_ini):
                    bdir = os.path.join(ddconfig.ROOT, "backups")
                    os.makedirs(bdir, exist_ok=True)
                    shutil.copy2(cache_ini, os.path.join(bdir, time.strftime("cache.ini.%Y%m%d-%H%M%S.bak")))
                    backed_up = True
                shutil.copy2(pkg, os.path.join(cache, guid + ".uxx"))
                add_to_cache_ini(cache_ini, guid, fname)
                ok += 1
                print(f"  installed {fname} -> Cache\\{guid}.uxx")
            except urllib.error.HTTPError as err:
                failed.append((fname, f"HTTP {err.code}"))
                if err.code == 429:
                    print("  HTTP 429 (too many requests): stopping. Try again later with a longer --delay.")
                    break
            except Exception as err:   # one bad package must not stop the others
                failed.append((fname, str(err)))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"Installed {ok} of {len(todo)}.")
    for fn, why in failed:
        print(f"  FAILED {fn}: {why}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.exit(main())
