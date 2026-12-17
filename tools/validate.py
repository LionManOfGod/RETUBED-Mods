#!/usr/bin/env python3
"""Checks the mod entries in mods/ against the rules in CONTRIBUTING.md.

    python tools/validate.py                      check every entry
    python tools/validate.py --download           also download every listed file and check it
    python tools/validate.py --download --base-ref origin/main
                                                  download only the files that are new or changed since that commit

Python 3.8 or newer, standard library only. A download is read as bytes and never run. An archive's file list is read
from its central directory and nothing is unpacked to disk. Exit code 0: no problems. 1: problems, listed one per line.
"""
import argparse
import hashlib
import json
import os
import re
import stat
import struct
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODS = 'mods'
FORMAT = 1                                # the index format build_index.py writes

KINDS = ('bepinex', 'h3mod')
EXTENSIONS = {'bepinex': ('.dll', '.zip'), 'h3mod': ('.h3mod',)}
TAGS = ('weapons', 'items', 'levels', 'gameplay', 'interface', 'visuals', 'audio', 'tools', 'library')
MAX_TAGS = 3
MAX_VERSIONS = 50
MAX_ENTRY_BYTES = 64 << 10                # one file in mods/

# Where a download may start, and where GitHub may send it on the way. The first list is what an entry may name.
URL_HOSTS = ('github.com', 'objects.githubusercontent.com')
REDIRECT_HOSTS = URL_HOSTS + ('release-assets.githubusercontent.com', 'github-releases.githubusercontent.com')
PICTURE_HOSTS = ('github.com', 'raw.githubusercontent.com', 'user-images.githubusercontent.com')
RELEASE_PATH = re.compile(r'^/[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+/releases/download/[^/]+/[^/]+$')

# The same limits as RETUBED's Mods page (recomp/release/modman.py)
MAX_FILE = 2 << 30                        # a .zip or .dll to install
MAX_QUEST = 1 << 30                       # a .h3mod
MAX_FILES = 5000                          # files in one zip
MAX_TOTAL = 1 << 30                       # bytes unpacked from one zip
MAX_ONE = 512 << 20                       # one file in a zip
MAX_CD = MAX_FILES * 512                  # a zip's central directory
MAX_PATH_IN_MOD = 180                     # characters of one path in a zip
MAX_MOD_JSON = 1 << 20                    # the recipe of a .h3mod, read into memory to check its ID

ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.\-]{0,99}$')
VERSION = re.compile(r'^\d{1,9}(\.\d{1,9}){0,3}$')
RETUBED_VERSION = re.compile(r'^\d{1,4}\.\d{1,4}\.\d{1,4}$')
GAME_BUILD = re.compile(r'^v\d{4,9}$')
SHA256 = re.compile(r'^[0-9a-f]{64}$')
RESERVED = re.compile(r'^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?$', re.I)
CONTROL = re.compile(r'[\x00-\x1f\x7f]')

ENTRY_KEYS = {'id': True, 'kind': True, 'name': True, 'author': True, 'description': True, 'home': True,
              'license': True, 'versions': True, 'picture': False, 'tags': False, 'provides': False}
VERSION_KEYS = {'version': True, 'url': True, 'file': True, 'size': True, 'sha256': True, 'game_builds': True,
                'retubed_min': True, 'dependencies': False}
DEPENDENCY_KEYS = {'id': True, 'min_version': False}
TEXT_LIMITS = {'name': 60, 'author': 60, 'description': 200, 'license': 60}

# What a BepInEx zip may not hold: BepInEx itself and the game's own files (as the Mods page refuses them)
BEPINEX_OWN = {'winhttp.dll', 'version.dll', 'winmm.dll', 'doorstop_config.ini', '.doorstop_version'}
CORE_DLLS = {'bepinex.dll', 'bepinex.preloader.dll', 'bepinex.harmony.dll', '0harmony.dll', '0harmony20.dll',
             'harmonyxinterop.dll', 'mono.cecil.dll', 'mono.cecil.mdb.dll', 'mono.cecil.pdb.dll',
             'mono.cecil.rocks.dll', 'monomod.runtimedetour.dll', 'monomod.utils.dll'}
GAME_FILES = {'retubed.exe', 'unityplayer.dll', 'unitycrashhandler64.exe', 'baselib.dll', 'gameassembly.dll'}


class Problems(list):
    def add(self, where, text):
        self.append(f'{where}: {text}')


def version_key(v):
    """'1.2' and '1.2.0' are the same version"""
    parts = [int(x) for x in v.split('.')]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_text(v, cap):
    return isinstance(v, str) and 0 < len(v) <= cap and v == v.strip() and not CONTROL.search(v)


def safe_name(name):
    """one file name that stays where it is put"""
    return (isinstance(name, str) and 0 < len(name) <= 120 and name not in ('.', '..') and
            not re.search(r'[\\/:*?"<>|\x00-\x1f]', name) and not RESERVED.match(name) and name == name.rstrip(' .'))


def check_url(v, hosts, where, problems, release=False):
    if not isinstance(v, str) or len(v) > 500 or CONTROL.search(v) or ' ' in v:
        problems.add(where, 'must be a URL')
        return None
    u = urllib.parse.urlsplit(v)
    if u.scheme != 'https':
        problems.add(where, 'must start with https://')
        return None
    if u.username or u.password or u.port:
        problems.add(where, 'must have no user name, password, or port')
        return None
    host = (u.hostname or '').lower()
    if hosts and host not in hosts:
        problems.add(where, f'{host or "no host"} is not an allowed host. Allowed: {", ".join(hosts)}')
        return None
    if release and host == 'github.com' and (not RELEASE_PATH.match(u.path) or u.query or u.fragment):
        problems.add(where, 'must be a release download, https://github.com/<owner>/<repo>/releases/download/<tag>/<file>')
        return None
    return u


# ------------------------------------------------------------------------------------------------------- reading entries
def _no_duplicate_keys(pairs):
    seen = {}
    for k, v in pairs:
        if k in seen:
            raise ValueError(f'the key "{k}" is there twice')
        seen[k] = v
    return seen


def parse_entry(data):
    """bytes of one mods/<id>.json -> the entry, or raises ValueError"""
    if len(data) > MAX_ENTRY_BYTES:
        raise ValueError(f'is larger than {MAX_ENTRY_BYTES >> 10} KB')
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise ValueError('is not UTF-8')
    if text.startswith('\ufeff'):
        raise ValueError('starts with a byte order mark')
    try:
        doc = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except json.JSONDecodeError as e:
        raise ValueError(f'is not valid JSON ({e.msg}, line {e.lineno})')
    if not isinstance(doc, dict):
        raise ValueError('must hold one JSON object')
    return doc


def load_entries(root=ROOT):
    """{file name: entry} from root/mods, and the problems found reading them"""
    problems = Problems()
    entries = {}
    folder = os.path.join(root, MODS)
    if not os.path.isdir(folder):
        problems.add(MODS, 'the folder is missing')
        return entries, problems
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        where = f'{MODS}/{name}'
        if name == '.gitkeep':
            continue
        if os.path.isdir(path) or os.path.islink(path):
            problems.add(where, 'only files go in mods/, one per mod')
            continue
        if not name.endswith('.json'):
            problems.add(where, 'only .json files go in mods/')
            continue
        with open(path, 'rb') as f:
            data = f.read(MAX_ENTRY_BYTES + 1)
        try:
            entries[name] = parse_entry(data)
        except ValueError as e:
            problems.add(where, str(e))
    return entries, problems


def git_entries(ref, root=ROOT):
    """{file name: entry} as mods/ was at a git commit, for --base-ref. An entry that does not parse there is left out."""
    out = subprocess.run(['git', '-C', root, 'ls-tree', '--name-only', f'{ref}:{MODS}'],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit(f'git could not read {ref}: {out.stderr.strip()}')
    entries = {}
    for name in out.stdout.splitlines():
        if not name.endswith('.json'):
            continue
        blob = subprocess.run(['git', '-C', root, 'show', f'{ref}:{MODS}/{name}'], capture_output=True)
        if blob.returncode == 0:
            try:
                entries[name] = parse_entry(blob.stdout)
            except ValueError:
                pass
    return entries


# ------------------------------------------------------------------------------------------------------ checking entries
def _keys(obj, spec, where, problems):
    if not isinstance(obj, dict):
        problems.add(where, 'must be an object')
        return False
    for k in obj:
        if k not in spec:
            problems.add(where, f'"{k}" is not a field of the format')
    for k, required in spec.items():
        if required and k not in obj:
            problems.add(where, f'"{k}" is missing')
    return True


def check_entry(fname, e, problems):
    where = f'{MODS}/{fname}'
    if not _keys(e, ENTRY_KEYS, where, problems):
        return
    mid = e.get('id')
    if not isinstance(mid, str) or not ID.match(mid) or RESERVED.match(mid) or mid.endswith('.'):
        problems.add(where, 'id must be 1 to 100 letters, digits, ".", "_", or "-", starting with a letter or digit')
    elif fname != mid + '.json':
        problems.add(where, f'the file must be named {mid}.json, after its id')
    kind = e.get('kind')
    if kind not in KINDS:
        problems.add(where, f'kind must be one of {", ".join(KINDS)}')
    for k, cap in TEXT_LIMITS.items():
        if k in e and not is_text(e[k], cap):
            problems.add(where, f'{k} must be text of 1 to {cap} characters on one line')
    if 'home' in e:
        check_url(e['home'], None, f'{where}: home', problems)
    if 'picture' in e:
        check_url(e['picture'], PICTURE_HOSTS, f'{where}: picture', problems)
    if 'tags' in e:
        t = e['tags']
        if not isinstance(t, list) or len(t) > MAX_TAGS or len(set(map(str, t))) != len(t) or \
                any(x not in TAGS for x in t):
            problems.add(where, f'tags must be up to {MAX_TAGS} of {", ".join(TAGS)}, each once')
    if 'provides' in e:
        p = e['provides']
        if kind != 'bepinex':
            problems.add(where, 'provides is for BepInEx mods only')
        elif not isinstance(p, list) or len(p) > 20 or any(not isinstance(x, str) or not ID.match(x) for x in p) or \
                len({x.lower() for x in p}) != len(p) or any(isinstance(x, str) and x.lower() == str(mid).lower()
                                                             for x in p):
            problems.add(where, 'provides must list up to 20 other plugin IDs in the file, each once')
    versions = e.get('versions')
    if 'versions' in e and (not isinstance(versions, list) or not 0 < len(versions) <= MAX_VERSIONS):
        problems.add(where, f'versions must list 1 to {MAX_VERSIONS} versions')
        return
    seen = set()
    for i, v in enumerate(versions or []):
        check_version(v, kind, f'{where}: versions[{i}]', problems, seen)


def check_version(v, kind, where, problems, seen):
    if not _keys(v, VERSION_KEYS, where, problems):
        return
    ver = v.get('version')
    if not isinstance(ver, str) or not VERSION.match(ver):
        problems.add(where, 'version must be 1 to 4 numbers separated by dots, such as 1.2.0')
    elif version_key(ver) in seen:
        problems.add(where, f'version {ver} is listed twice')
    else:
        seen.add(version_key(ver))
    fname = v.get('file')
    if not safe_name(fname):
        problems.add(where, 'file must be a plain file name')
    elif kind in EXTENSIONS and not fname.lower().endswith(EXTENSIONS[kind]):
        problems.add(where, f'file must end in {" or ".join(EXTENSIONS[kind])} for a {kind} mod')
    u = check_url(v.get('url'), URL_HOSTS, f'{where}: url', problems, release=True) if 'url' in v else None
    if u and safe_name(fname) and urllib.parse.unquote(u.path.rsplit('/', 1)[-1]) != fname:
        problems.add(where, 'the url must end in the file name')
    size = v.get('size')
    cap = MAX_QUEST if kind == 'h3mod' else MAX_FILE
    if 'size' in v and (not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= cap):
        problems.add(where, f'size must be the file size in bytes, at most {cap}')
    if 'sha256' in v and (not isinstance(v['sha256'], str) or not SHA256.match(v['sha256'])):
        problems.add(where, 'sha256 must be 64 lowercase hexadecimal digits')
    gb = v.get('game_builds')
    if 'game_builds' in v and (not isinstance(gb, list) or not 0 < len(gb) <= 20 or
                               any(not isinstance(x, str) or not GAME_BUILD.match(x) for x in gb) or
                               len(set(gb)) != len(gb)):
        problems.add(where, 'game_builds must list 1 to 20 game builds such as v200596, each once')
    rm = v.get('retubed_min')
    if 'retubed_min' in v and (not isinstance(rm, str) or not RETUBED_VERSION.match(rm)):
        problems.add(where, 'retubed_min must be a RETUBED version such as 0.2.15')
    deps = v.get('dependencies', [])
    if not isinstance(deps, list) or len(deps) > 30:
        problems.add(where, 'dependencies must be a list of up to 30')
        return
    ids = set()
    for j, d in enumerate(deps):
        dw = f'{where}: dependencies[{j}]'
        if not _keys(d, DEPENDENCY_KEYS, dw, problems):
            continue
        if not isinstance(d.get('id'), str) or not ID.match(d['id']):
            problems.add(dw, 'id must be a mod ID')
        elif d['id'].lower() in ids:
            problems.add(dw, f'{d["id"]} is listed twice')
        else:
            ids.add(d['id'].lower())
        if 'min_version' in d and (not isinstance(d['min_version'], str) or not VERSION.match(d['min_version'])):
            problems.add(dw, 'min_version must be a version such as 1.2.0')


def check_all(entries):
    """the rules on each entry, then the rules across entries"""
    problems = Problems()
    for fname, e in sorted(entries.items()):
        check_entry(fname, e, problems)
    owners = {}                                        # lower-case ID -> file name of the entry it belongs to
    for fname, e in sorted(entries.items()):
        if not isinstance(e, dict):
            continue
        for x in [e.get('id')] + (e.get('provides') if isinstance(e.get('provides'), list) else []):
            if isinstance(x, str):
                if x.lower() in owners and owners[x.lower()] != fname:
                    problems.add(f'{MODS}/{fname}', f'the ID {x} is already used by {MODS}/{owners[x.lower()]}')
                else:
                    owners[x.lower()] = fname
    by_id = {e['id'].lower(): e for e in entries.values() if isinstance(e, dict) and isinstance(e.get('id'), str)}
    for fname, e in sorted(entries.items()):
        if not isinstance(e, dict) or not isinstance(e.get('versions'), list):
            continue
        for i, v in enumerate(e['versions']):
            if not isinstance(v, dict) or not isinstance(v.get('dependencies'), list):
                continue
            for j, d in enumerate(v['dependencies']):
                if not isinstance(d, dict) or not isinstance(d.get('id'), str):
                    continue
                where = f'{MODS}/{fname}: versions[{i}]: dependencies[{j}]'
                key = d['id'].lower()
                if key == str(e.get('id')).lower():
                    problems.add(where, 'a mod cannot depend on itself')
                elif key not in owners:
                    problems.add(where, f'{d["id"]} is not in the list. Submit it first.')
                elif key in by_id and isinstance(d.get('min_version'), str) and VERSION.match(d['min_version']):
                    have = [x.get('version') for x in by_id[key].get('versions') or [] if isinstance(x, dict)]
                    have = [version_key(x) for x in have if isinstance(x, str) and VERSION.match(x)]
                    if have and max(have) < version_key(d['min_version']):
                        problems.add(where, f'no listed version of {d["id"]} is {d["min_version"]} or newer')
    return problems


# ----------------------------------------------------------------------------------------------------------- downloads
class DownloadError(Exception):
    pass


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        if u.scheme != 'https' or (u.hostname or '').lower() not in REDIRECT_HOSTS:
            raise DownloadError(f'sent on to {u.hostname or newurl}, which is not an allowed host')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(url):
    """a readable response for url (tests replace this function)"""
    opener = urllib.request.build_opener(_Redirects)
    return opener.open(urllib.request.Request(url, headers={'User-Agent': 'RETUBED-Mods-validator'}), timeout=60)


def fetch(url, out, limit):
    """url into the open file out, at most limit bytes -> (size, sha256)"""
    h = hashlib.sha256()
    size = 0
    with open_url(url) as r:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            size += len(b)
            if size > limit:
                raise DownloadError(f'is larger than {limit} bytes')
            h.update(b)
            out.write(b)
    return size, h.hexdigest()


def _zip_counts(f):
    """(entries, central directory size) from a zip's end record, zip64 too, before zipfile reads every entry"""
    f.seek(0, os.SEEK_END)
    end = f.tell()
    tail_len = min(end, 65557)
    f.seek(end - tail_len)
    tail = f.read(tail_len)
    at = tail.rfind(b'PK\x05\x06')
    if at < 0 or len(tail) - at < 22:
        return None
    count, cd = struct.unpack('<HI', tail[at + 10:at + 16])
    if (count == 0xFFFF or cd == 0xFFFFFFFF) and at >= 20 and tail[at - 20:at - 16] == b'PK\x06\x07':
        off = struct.unpack('<Q', tail[at - 12:at - 4])[0]
        f.seek(off)
        rec = f.read(56)
        if len(rec) == 56 and rec[:4] == b'PK\x06\x06':
            count, cd = struct.unpack('<QQ', rec[32:48])
    return count, cd


def check_zip_names(infos, kind):
    """problems in a zip's file list: path tricks, links, encryption, sizes, and files a mod may not hold"""
    out = []
    total = 0
    seen = set()
    for info in infos:
        name = info.filename
        shown = repr(name[:80])
        n = name.replace('\\', '/')
        parts = [p for p in n.split('/') if p != '']
        if CONTROL.search(name):
            out.append(f'{shown} has a control character in its name')
        if n.startswith('/'):
            out.append(f'{shown} is an absolute path')
        if re.match(r'^[A-Za-z]:', n) or ':' in n:
            out.append(f'{shown} has a drive letter or a ":"')
        if '..' in parts or '.' in parts:
            out.append(f'{shown} has a "." or ".." in its path')
        if any(RESERVED.match(p) or p != p.rstrip(' .') for p in parts):
            out.append(f'{shown} uses a name Windows reserves')
        if len(name) > MAX_PATH_IN_MOD:
            out.append(f'{shown} is a path longer than {MAX_PATH_IN_MOD} characters')
        if info.flag_bits & 1:
            out.append(f'{shown} is encrypted')
        mode = info.external_attr >> 16
        if (info.create_system == 3 and stat.S_ISLNK(mode)) or (info.external_attr & 0x400):
            out.append(f'{shown} is a link')
        if info.file_size > MAX_ONE:
            out.append(f'{shown} unpacks to more than {MAX_ONE >> 20} MB')
        total += info.file_size
        low = '/'.join(parts).lower()
        if low in seen:
            out.append(f'{shown} is in the zip twice')
        seen.add(low)
        base = parts[-1].lower() if parts else ''
        if kind == 'bepinex' and not n.endswith('/'):
            lows = [p.lower() for p in parts]
            if base in BEPINEX_OWN or base in CORE_DLLS or any(a == 'bepinex' and b == 'core'
                                                                for a, b in zip(lows, lows[1:])):
                out.append(f'{shown} is part of BepInEx itself')
            if base in GAME_FILES or 'retubed_data' in lows:
                out.append(f'{shown} is a file of the game')
        if kind == 'h3mod' and base.endswith('.so'):
            out.append(f'{shown} is native Quest code. Quest mods for RETUBED are content only.')
    if total > MAX_TOTAL:
        out.append(f'unpacks to more than {MAX_TOTAL >> 20} MB in all')
    if kind == 'bepinex' and not any(i.filename.lower().endswith('.dll') for i in infos):
        out.append('holds no .dll')
    return out


def check_file(path, kind, entry_id, fname):
    """problems in a downloaded file, read as bytes only"""
    with open(path, 'rb') as f:
        head = f.read(4)
        if fname.lower().endswith('.dll'):
            return [] if head[:2] == b'MZ' else ['is not a Windows DLL']
        if head[:2] == b'MZ':
            return ['is a Windows program or DLL, not a zip']
        if head != b'PK\x03\x04' and head != b'PK\x05\x06':
            return ['is not a zip']
        counts = _zip_counts(f)
    if counts is None:
        return ['is not a readable zip']
    if counts[0] > MAX_FILES:
        return [f'holds more than {MAX_FILES} files']
    if counts[1] > MAX_CD:
        return ['has a file list too large to read']
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            out = check_zip_names(infos, kind)
            if kind == 'h3mod' and not out:
                out += _check_recipe(z, entry_id)
    except (zipfile.BadZipFile, OSError, ValueError, EOFError, struct.error, NotImplementedError) as e:
        return [f'is not a readable zip ({e.__class__.__name__})']
    return out


def _check_recipe(z, entry_id):
    """a .h3mod's mod.json: there, and with the entry's ID (read into memory, at most MAX_MOD_JSON bytes)"""
    try:
        info = z.getinfo('mod.json')
    except KeyError:
        return ['has no mod.json at the top. It is not a .h3mod.']
    if info.file_size > MAX_MOD_JSON:
        return ['has a mod.json that is too large']
    with z.open(info) as f:
        data = f.read(MAX_MOD_JSON + 1)
    try:
        meta = json.loads(data.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError):
        return ['has a mod.json that is not valid JSON']
    if not isinstance(meta, dict):
        return ['has a mod.json that is not a JSON object']
    if meta.get('id') != entry_id:
        return [f'has the mod ID {str(meta.get("id"))[:100]!r} in its mod.json, not {entry_id!r}']
    return []


def check_download(entry, version, tmpdir):
    """download one version's file and check its size, hash, and contents -> problems"""
    where = f'{MODS}/{entry["id"]}.json: {version["version"]}'
    out = Problems()
    path = os.path.join(tmpdir, 'download')
    try:
        with open(path, 'wb') as f:
            size, sha = fetch(version['url'], f, version['size'])
    except DownloadError as e:
        out.add(where, f'the download {e}')
        return out
    except (OSError, ValueError) as e:
        out.add(where, f'could not be downloaded ({e.__class__.__name__}: {str(e)[:200]})')
        return out
    try:
        if size != version['size']:
            out.add(where, f'the download is {size} bytes, not {version["size"]}')
        if sha != version['sha256']:
            out.add(where, f'the download has the SHA-256 {sha}, not the one listed')
        if not out:
            for p in check_file(path, entry['kind'], entry['id'], version['file']):
                out.add(where, f'{version["file"]} {p}')
    finally:
        os.remove(path)
    return out


def changed_versions(old, new):
    """[(entry, version)] in new whose download is not in old with the same URL, size, and hash"""
    pinned = set()
    for e in old.values():
        versions = e.get('versions') if isinstance(e.get('versions'), list) else []
        for v in versions:
            if isinstance(v, dict):
                pinned.add((str(e.get('id')).lower(), v.get('url'), v.get('size'), v.get('sha256')))
    out = []
    for _, e in sorted(new.items()):
        for v in e['versions']:
            if (e['id'].lower(), v['url'], v['size'], v['sha256']) not in pinned:
                out.append((e, v))
    return out


def changed_outside_mods(ref, root=ROOT):
    out = subprocess.run(['git', '-C', root, 'diff', '--name-only', ref, 'HEAD'], capture_output=True, text=True)
    return [p for p in out.stdout.splitlines() if not p.startswith(MODS + '/')] if out.returncode == 0 else []


def main(argv=None):
    ap = argparse.ArgumentParser(description='Checks the mod entries in mods/.')
    ap.add_argument('--download', action='store_true', help='download the listed files and check them')
    ap.add_argument('--base-ref', help='with --download: check only files that are new or changed since this commit')
    ap.add_argument('--root', default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    entries, problems = load_entries(a.root)
    problems += check_all(entries)
    if not problems and a.download:
        todo = changed_versions(git_entries(a.base_ref, a.root) if a.base_ref else {}, entries)
        print(f'Downloading {len(todo)} file{"" if len(todo) == 1 else "s"}.')
        with tempfile.TemporaryDirectory() as tmp:
            for e, v in todo:
                problems += check_download(e, v, tmp)
    if a.base_ref:
        for p in changed_outside_mods(a.base_ref, a.root):
            print(f'Note: {p} is outside mods/. A submission changes only its own file in mods/.')
    for p in problems:
        print(p)
    n = len(entries)
    if problems:
        print(f'{len(problems)} problem{"" if len(problems) == 1 else "s"} in {n} entr{"y" if n == 1 else "ies"}.')
        return 1
    print(f'{n} entr{"y" if n == 1 else "ies"} checked. No problems.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
