r"""Find a UT99 package file (map, mod, textures, ...) on Unreal Archive (unrealarchive.org) and fetch it.

Unreal Archive indexes community content and every file inside it (name, size, SHA-1) and hosts copies on its own
mirrors. Its site search has a JSON API: /search/api/uap/search (packages = single files) and /search/api/ua/search
(downloads). A package page links the downloads that contain that file; a download page lists its mirrors.

fetch(name, want, workdir) tries the downloads containing a file called `name`, newest first, and returns the path of
the first extracted copy for which want(path) is true (install_packages passes a GUID + size check), else None.
Only Unreal Archive's own mirrors are used. Downloads are cached in <workdir>/archives so a second package from the same
download costs nothing. Requests are spaced out (DELAY seconds) and stop on HTTP 429.
Archives are untrusted data: only the wanted member is read (zip: in memory; 7z/rar: 7-Zip extracts that one name into a
fresh folder); nothing is run.
"""
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

BASE = "https://unrealarchive.org"
UA = "UT99-AI-Toolkit-package-fetch/1.0"
OWN_MIRRORS = ("unreal-archive-files-eu.", "unreal-archive-files-na.", "unrealarchiveusa.blob.", "unrealarchivesgp.blob.")
DELAY = 4.0
MAX_BYTES = 400 * 1048576
_last = [0.0]


class RateLimited(Exception):
    pass


def _get(url, binary=False):
    wait = DELAY - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise RateLimited(url)
        raise
    finally:
        _last[0] = time.time()
    if len(data) > MAX_BYTES:
        raise ValueError(f"{url}: larger than {MAX_BYTES >> 20} MB")
    return data if binary else data.decode("utf-8", "replace")


def _esc(q):
    return re.sub(r'([+\-!(){}\[\]^"~*?:\\/])', r"\\\1", q)


def package_pages(name):
    """Package pages for files named `name` (case ignored), from the package search."""
    stem = os.path.splitext(name)[0]
    url = f"{BASE}/search/api/uap/search?q={urllib.parse.quote(_esc(stem))}&offset=0&limit=50"
    docs = json.loads(_get(url)).get("docs", [])
    out = []
    for d in docs:
        f = d.get("fields", {})
        fn = f.get("fileName", "")
        if f.get("game") == "Unreal Tournament" and os.path.splitext(fn)[0].lower() == stem.lower():
            out.append((fn, f["url"]))
    return out


def content_pages(package_url):
    html = _get(package_url)
    links = re.findall(r'href="([^"]+_[0-9a-f]{8}\.html)"', html)
    seen, out = set(), []
    for h in links:
        u = urllib.parse.urljoin(package_url, h)
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def mirrors(content_url):
    html = _get(content_url)
    urls = re.findall(r'href="(https?://[^"]+\.(?:zip|7z|rar|uz|umod))"', html, re.I)
    own = [u for u in urls if any(m in u for m in OWN_MIRRORS)]
    return list(dict.fromkeys(own))


def _seven_zip():
    for p in (shutil.which("7z"), r"C:\Program Files\7-Zip\7z.exe", r"C:\Program Files (x86)\7-Zip\7z.exe"):
        if p and os.path.isfile(p):
            return p
    return None


def extract(archive, name, outdir):
    """Paths of members called `name` (any folder, case ignored) extracted from archive into outdir."""
    os.makedirs(outdir, exist_ok=True)
    found = []
    low = name.lower()
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as z:
            for i, info in enumerate(z.infolist()):
                if os.path.basename(info.filename.replace("\\", "/")).lower() == low and not info.is_dir():
                    dst = os.path.join(outdir, f"{i}_{name}")
                    with z.open(info) as src, open(dst, "wb") as f:
                        shutil.copyfileobj(src, f)
                    found.append(dst)
        return found
    sz = _seven_zip()
    if not sz:
        return found
    tmp = os.path.join(outdir, "x" + str(int(time.time() * 1000)))
    os.makedirs(tmp)
    subprocess.run([sz, "e", "-y", "-o" + tmp, archive, "-r", name], capture_output=True, timeout=600)
    for fn in os.listdir(tmp):
        if fn.lower() == low:
            found.append(os.path.join(tmp, fn))
    return found


def fetch(name, want, workdir, log=print):
    """See the module doc. `name` is the file name UT expects (e.g. CTF-Foo.unr)."""
    cache = os.path.join(workdir, "archives")
    os.makedirs(cache, exist_ok=True)
    tried = 0
    for fn, purl in package_pages(name):
        if os.path.splitext(fn)[1].lower() != os.path.splitext(name)[1].lower() and not name.lower().endswith(".uxx"):
            continue
        for curl in content_pages(purl):
            for murl in mirrors(curl)[:1]:
                tried += 1
                arc = os.path.join(cache, re.sub(r"[^\w.\-]", "_", urllib.parse.unquote(murl.rsplit("/", 3)[-2]) + "_" + murl.rsplit("/", 1)[-1]))
                if not os.path.isfile(arc):
                    log(f"  unrealarchive: downloading {urllib.parse.unquote(murl.rsplit('/', 1)[-1])}")
                    with open(arc + ".part", "wb") as f:
                        f.write(_get(murl, binary=True))
                    os.replace(arc + ".part", arc)
                for p in extract(arc, fn, os.path.join(workdir, "extracted")):
                    if want(p):
                        return p, fn
            if tried >= 8:
                return None, None
    return None, None
