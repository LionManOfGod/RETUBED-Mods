#!/usr/bin/env python3
"""Writes index.json, the one file RETUBED reads, from the entries in mods/.

    python tools/build_index.py           write index.json
    python tools/build_index.py --check   exit 1 when index.json is not what the entries give

The same entries always give the same bytes: mods in ID order, versions newest first, keys in a fixed order, UTF-8,
LF line endings, and nothing that changes from run to run, such as a date. Entries with problems give no index.
Python 3.8 or newer, standard library only.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate as V  # noqa: E402

INDEX = 'index.json'


def _game_build_key(b):
    return int(b[1:])


def normalize(e):
    """one entry as the index holds it: every field present, in a fixed order"""
    versions = []
    for v in sorted(e['versions'], key=lambda v: V.version_key(v['version']), reverse=True):
        versions.append({
            'version': v['version'],
            'url': v['url'],
            'file': v['file'],
            'size': v['size'],
            'sha256': v['sha256'],
            'game_builds': sorted(v['game_builds'], key=_game_build_key, reverse=True),
            'retubed_min': v['retubed_min'],
            'dependencies': [{'id': d['id'], 'min_version': d.get('min_version')}
                             for d in sorted(v.get('dependencies') or [], key=lambda d: d['id'].lower())],
        })
    return {
        'id': e['id'],
        'kind': e['kind'],
        'name': e['name'],
        'author': e['author'],
        'description': e['description'],
        'home': e['home'],
        'license': e['license'],
        'picture': e.get('picture'),
        'tags': sorted(e.get('tags') or [], key=V.TAGS.index),
        'provides': sorted(e.get('provides') or [], key=str.lower),
        'versions': versions,
    }


def build(entries):
    """the bytes of index.json for these entries (already checked)"""
    mods = [normalize(e) for e in sorted(entries.values(), key=lambda e: (e['id'].lower(), e['id']))]
    doc = {'format': V.FORMAT, 'mods': mods}
    return (json.dumps(doc, indent=2, ensure_ascii=False) + '\n').encode('utf-8')


def main(argv=None):
    ap = argparse.ArgumentParser(description='Writes index.json from the entries in mods/.')
    ap.add_argument('--check', action='store_true', help='exit 1 when index.json is out of date, and write nothing')
    ap.add_argument('--root', default=V.ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    entries, problems = V.load_entries(a.root)
    problems += V.check_all(entries)
    if problems:
        for p in problems:
            print(p)
        print('No index was written. Fix the problems first.')
        return 1
    data = build(entries)
    path = os.path.join(a.root, INDEX)
    old = None
    if os.path.isfile(path):
        with open(path, 'rb') as f:
            old = f.read()
    if a.check:
        if old == data:
            print(f'{INDEX} is up to date.')
            return 0
        print(f'{INDEX} is out of date. Run python tools/build_index.py.')
        return 1
    if old == data:
        print(f'{INDEX} is unchanged.')
        return 0
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, path)
    print(f'{INDEX} written with {len(entries)} mod{"" if len(entries) == 1 else "s"}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
