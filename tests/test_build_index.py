"""Tests of tools/build_index.py. Run from the repository's folder: python -m unittest"""
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

from . import helpers as H
import build_index as B


class Build(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def run_main(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = B.main(['--root', self.root] + list(args))
        return code, out.getvalue()

    def test_empty(self):
        self.assertEqual(B.build({}), b'{\n  "format": 1,\n  "mods": []\n}\n')

    def test_this_repository_has_a_well_formed_index(self):
        # index.json is rebuilt on main after a merge, so in a pull request it may be one step behind mods/.
        # What must always hold: it is the builder's own output for the mods it lists.
        with open(os.path.join(H.ROOT, 'index.json'), 'rb') as f:
            data = f.read()
        doc = json.loads(data)
        self.assertEqual(doc['format'], B.V.FORMAT)
        ids = [m['id'] for m in doc['mods']]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(data, B.build({m['id']: m for m in doc['mods']}))

    def test_order_and_shape(self):
        doc = json.loads(B.build(H.examples()))
        self.assertEqual(doc['format'], 1)
        self.assertEqual([m['id'] for m in doc['mods']],
                         ['example.author.examplelib', 'example.author.examplemod', 'Mod_ExampleQuest'])
        mod = doc['mods'][1]
        self.assertEqual(list(mod), ['id', 'kind', 'name', 'author', 'description', 'home', 'license', 'picture',
                                     'tags', 'provides', 'versions'])
        self.assertEqual([v['version'] for v in mod['versions']], ['1.1.0', '1.0.0'])
        self.assertEqual(mod['versions'][1]['dependencies'], [])
        self.assertEqual(mod['versions'][0]['dependencies'],
                         [{'id': 'example.author.examplelib', 'min_version': '1.0.0'}])
        self.assertIsNone(doc['mods'][0]['picture'])

    def test_versions_sort_by_number(self):
        e = H.examples()
        e['example.author.examplemod.json']['versions'][1]['version'] = '1.10.0'
        doc = json.loads(B.build(e))
        self.assertEqual([v['version'] for v in doc['mods'][1]['versions']], ['1.10.0', '1.1.0'])

    def test_same_entries_same_bytes(self):
        a = H.examples()
        b = dict(reversed(list(H.examples().items())))
        for e in b.values():
            e['versions'].reverse()
            e.update(dict(reversed(list(e.items()))))
        self.assertEqual(B.build(a), B.build(b))

    def test_lf_and_utf8(self):
        e = H.examples()
        e['example.author.examplemod.json']['author'] = 'Exämple'
        data = B.build(e)
        self.assertNotIn(b'\r', data)
        self.assertTrue(data.endswith(b'}\n'))
        self.assertIn('Exämple'.encode('utf-8'), data)

    def test_writes_and_checks(self):
        H.write_repo(self.root, H.examples())
        self.assertEqual(self.run_main('--check')[0], 1)
        code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn('written with 3 mods', out)
        self.assertEqual(self.run_main('--check')[0], 0)
        code, out = self.run_main()
        self.assertIn('unchanged', out)
        with open(os.path.join(self.root, 'index.json'), 'rb') as f:
            self.assertEqual(f.read(), B.build(H.examples()))

    def test_refuses_entries_with_problems(self):
        e = H.examples()
        del e['example.author.examplelib.json']
        H.write_repo(self.root, e)
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn('No index was written', out)
        self.assertFalse(os.path.exists(os.path.join(self.root, 'index.json')))


if __name__ == '__main__':
    unittest.main()
