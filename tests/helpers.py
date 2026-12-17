"""Shared pieces of the tests: made-up entries, a made-up repository folder, and zips built in memory."""
import copy
import hashlib
import io
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
EXAMPLES = os.path.join(HERE, 'examples')


def example(name):
    with open(os.path.join(EXAMPLES, name + '.json'), encoding='utf-8') as f:
        return json.load(f)


def examples():
    """{file name: entry} for every example"""
    return {n: example(n[:-5]) for n in sorted(os.listdir(EXAMPLES)) if n.endswith('.json')}


def write_repo(root, entries, raw=None):
    """root/mods with these entries (and raw: {file name: bytes} written as they are)"""
    mods = os.path.join(root, 'mods')
    os.makedirs(mods, exist_ok=True)
    with open(os.path.join(mods, '.gitkeep'), 'wb'):
        pass
    for name, e in entries.items():
        with open(os.path.join(mods, name), 'w', encoding='utf-8', newline='\n') as f:
            json.dump(e, f, indent=2)
            f.write('\n')
    for name, data in (raw or {}).items():
        with open(os.path.join(mods, name), 'wb') as f:
            f.write(data)


def make_zip(files, tweak=None):
    """bytes of a zip with files {name: bytes}. tweak(ZipInfo) may change an entry before it is written."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            if tweak:
                tweak(info)
            z.writestr(info, data)
    return buf.getvalue()


DLL = b'MZ' + b'\x00' * 254          # enough of a DLL for a check that only reads the first bytes


def pinned(entry, data, version=0):
    """a copy of entry whose version's size and hash are those of data"""
    e = copy.deepcopy(entry)
    v = e['versions'][version]
    v['size'] = len(data)
    v['sha256'] = hashlib.sha256(data).hexdigest()
    return e


class Served:
    """stands in for validate.open_url: serves bytes by URL, never touches the network"""

    def __init__(self, files):
        self.files = files
        self.asked = []

    def __call__(self, url):
        self.asked.append(url)
        if url not in self.files:
            raise OSError(f'no such file in the test: {url}')
        return io.BytesIO(self.files[url])
