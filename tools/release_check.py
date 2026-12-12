"""Checks for a UT99 mod or map release zip (used by tools/Pack-UTRelease.ps1, also runs on its own).

  python tools/release_check.py FILE [FILE ...] [--ship NAME ...]

For every UT package file (.u .unr .utx .uax .umx) it lists the packages it imports (top-level imports, read with
tools/mapatlas/unrpkg.py) and flags every one that is neither stock UT99 (GOTY + OldUnreal 469) nor shipped in the
same zip (--ship: package names that go into the zip). A player without such a package gets "Failed to load" or a
missing-texture map, so either ship it, or say in the readme where to get it.

Every file (binaries included: names, log strings, default properties are plain text inside a .u) is scanned for the
private terms and the user-profile / e-mail patterns of tools/check_private.py. A compiled package keeps the
author's strings, so a nickname in a comment-free class name or a default property would be published.

Exit codes: 0 = clean, 1 = private data found, 3 = only non-stock dependencies found, 2 = the check could not run.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, 'mapatlas')]
import check_private  # noqa: E402
import unrpkg  # noqa: E402

# Packages of a stock UT99 GOTY install plus the OldUnreal 469 patch (compared in lower case). Kept conservative:
# a stock package flagged by mistake only costs a look, a custom one passed as stock would break a player's game.
# Add a name here when a stock package is flagged.
STOCK = {s.lower() for s in '''
CTF Core Engine Editor Fire IpDrv IpServer UWeb UWindow UBrowser UMenu UTMenu UTBrowser UTServerAdmin Botpack UnrealShare
UnrealI Window WinDrv Render Setup multimesh epiccustommodels relics relicsbindings de SkeletalChars ALAudio
OpenGLDrv D3DDrv D3D9Drv D3D11Drv XOpenGLDrv SoftDrv Galaxy Cluster
Activates Addon1 AmbAncient AmbCity AmbModern AmbOutside Announcer BossVoice DDay DMatch DoorsAnc DoorsMod Extro
Female1Voice Female2Voice FemaleSounds LadderSounds Male1Voice Male2Voice MaleSounds MOVERSFX noxxsnd Pan1 VRikers
Ancient ArenaTex Belt_fx BluffFX BossSkins castle1 ChizraEFX city Colors commandoskins Coret_FX Creative credits Crypt
Crypt2 Crypt_FX DacomaFem DacomaSkins DDayFX DecayedS Detail DMeffects Egypt EgyptPan eol Faces FCommandoSkins
Female1Skins Female2Skins FireEng FlareFX FractalFX GenEarth GenFluid GenFX GenIn GenTerra GenWarp GothFem
GothSkins GreatFire GreatFire2 HubEffects Indus1 Indus2 Indus3 Indus4 Indus5 Indus6 Indus7 ISVFX JWSky LadderFonts
LadrArrow LadrStatic LavaFX Lian-X Liquids Logo Male1Skins Male2Skins Male3Skins MenuGr Metalmys Mine NaliCast
NaliFX NivenFX noxxpack of1 Old_FX Palettes PhraelFx PlayrShp Queen RainFX Render RotatingU Scripted SGirlSkins
SGTech1 ShaneChurch ShaneDay ShaneSky SkTrooperSkins Skaarj Skarry SkyBox SkyCity Slums Soldierskins SpaceFX
Splendor Starship TCrystal tcowmeshskins Terranius tnalimeshskins TrenchesFX tskmskins UT UT_ArtFX UTbase1 UTcrypt
UTtech1 UTtech2 UTtech3 UWindowFonts XFX XFonts XbpFX AlfaFX
Botmca9 Botpck10 Cannon Colossus Course Ending Enigma Foregone Godown Lock Mech8 Mission Nether Organic Phantom
Razor-ub Run SaveMe Savemeg Seeker Seeker2 Skyward Strider Suprfist UnWorld2 Uttitle Wheels firebr utmenu23
'''.split()}
PKG_EXTS = ('.u', '.unr', '.utx', '.uax', '.umx')
# inside a binary package an address must look real: lower-case letters, no dot next to the @ or at either end
EMAIL_BIN = re.compile(r'(?=[^@]*[a-z])[A-Za-z0-9][A-Za-z0-9_%+-]*(?:\.[A-Za-z0-9_%+-]+)*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[a-z]{2,6}')


def imported_packages(path):
    """Top-level package names a package file imports (the outermost object of every import chain)."""
    pkg = unrpkg.open_package(path)
    imports = unrpkg.read_imports(pkg)
    return sorted({unrpkg.import_chain(imports, i)[0] for i in range(len(imports))}, key=str.lower)


def private_hits(path, checks):
    """(why, match, context) for private terms in a file; binaries are read as Latin-1 and as UTF-16LE text."""
    with open(path, 'rb') as f:
        data = f.read()
    texts = [data.decode('latin-1')]
    if path.lower().endswith(PKG_EXTS):
        texts.append(data.decode('utf-16-le', 'replace'))
    hits = []
    for text in texts:
        for rx, why in checks:
            for m in rx.finditer(text):
                ctx = text[max(0, m.start() - 30):m.end() + 30]
                if 'private-ok' in ctx:
                    continue
                if why == 'e-mail address' and len(texts) > 1 and not EMAIL_BIN.fullmatch(m.group(0)):
                    continue  # random bytes of a map or texture that only look like an address
                ctx = ''.join(c if 32 <= ord(c) < 127 else '.' for c in ctx)
                hits.append((why, m.group(0), ctx))
    return hits


def main(argv):
    files, ship = [], set()
    it = iter(argv)
    for a in it:
        if a == '--ship':
            ship |= {s.lower() for s in next(it, '').split(',') if s}
        else:
            files.append(a)
    if not files:
        print(__doc__)
        return 2
    for f in files:
        base, ext = os.path.splitext(os.path.basename(f))
        if ext.lower() in PKG_EXTS:
            ship.add(base.lower())
    try:
        checks = check_private.terms() + check_private.GENERIC
    except Exception as e:  # unreadable config.json / terms file: never report clean
        print(f'release_check: ERROR, private terms could not be read: {e}')
        return 2
    if len(checks) == len(check_private.GENERIC):
        print('release_check: WARNING no private terms configured (config.json player/privateTerms): only the '
              'profile-path and e-mail patterns are checked')
    bad_dep = private = False
    for f in files:
        name = os.path.basename(f)
        try:
            if name.lower().endswith(PKG_EXTS):
                deps = imported_packages(f)
                extra = [d for d in deps if d.lower() not in STOCK and d.lower() not in ship]
                print(f'{name}: imports {", ".join(deps) or "-"}')
                for d in extra:
                    print(f'  WARNING {name} needs {d}, which is not stock UT99 and not in this zip')
                    bad_dep = True
            hits = private_hits(f, checks)
        except (OSError, ValueError) as e:
            print(f'release_check: ERROR cannot read {f}: {e}')
            return 2
        for why, m, ctx in hits[:20]:
            print(f'  PRIVATE {name}: {why} {m!r} in "{ctx}"')
        private = private or bool(hits)
    if private:
        print('release_check: private data found: rename it in the source, rebuild, and pack again')
        return 1
    if bad_dep:
        print('release_check: non-stock dependencies (see WARNING lines)')
        return 3
    print('release_check: OK')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
