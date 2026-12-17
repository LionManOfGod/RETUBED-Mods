"""Tests of tools/validate.py. Run from the repository's folder: python -m unittest"""
import contextlib
import copy
import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
import zipfile

from . import helpers as H
import validate as V

MOD = 'example.author.examplemod.json'
LIB = 'example.author.examplelib.json'
QUEST = 'Mod_ExampleQuest.json'


def problems_of(entries):
    return V.check_all(entries)


class Rules(unittest.TestCase):
    def setUp(self):
        self.entries = H.examples()

    def assertProblem(self, entries, text):
        found = problems_of(entries)
        self.assertTrue(any(text in p for p in found), f'no problem with "{text}" in {found}')

    def test_examples_pass(self):
        self.assertEqual(problems_of(self.entries), [])

    def test_empty_list_passes(self):
        self.assertEqual(problems_of({}), [])

    def test_missing_field(self):
        del self.entries[MOD]['license']
        self.assertProblem(self.entries, '"license" is missing')

    def test_unknown_field(self):
        self.entries[MOD]['licence'] = 'MIT'
        self.assertProblem(self.entries, '"licence" is not a field')

    def test_unknown_version_field(self):
        self.entries[MOD]['versions'][0]['notes'] = 'x'
        self.assertProblem(self.entries, '"notes" is not a field')

    def test_id_form(self):
        e = self.entries.pop(QUEST)
        e['id'] = '../evil'
        self.entries['../evil.json'] = e
        self.assertProblem(self.entries, 'id must be')

    def test_id_matches_file_name(self):
        self.entries['other.json'] = self.entries.pop(QUEST)
        self.assertProblem(self.entries, 'must be named Mod_ExampleQuest.json')

    def test_duplicate_id_ignores_case(self):
        e = copy.deepcopy(self.entries[QUEST])
        e['id'] = 'mod_examplequest'
        self.entries['mod_examplequest.json'] = e
        self.assertProblem(self.entries, 'already used by')

    def test_provides_cannot_take_another_id(self):
        self.entries[MOD]['provides'] = ['Mod_ExampleQuest']
        self.assertProblem(self.entries, 'already used by')

    def test_kind(self):
        self.entries[QUEST]['kind'] = 'hdog'
        self.assertProblem(self.entries, 'kind must be one of')

    def test_description_one_line(self):
        self.entries[MOD]['description'] = 'Line one.\nLine two.'
        self.assertProblem(self.entries, 'description must be text')

    def test_name_too_long(self):
        self.entries[MOD]['name'] = 'x' * 61
        self.assertProblem(self.entries, 'name must be text')

    def test_tags_from_the_list(self):
        self.entries[MOD]['tags'] = ['cheats']
        self.assertProblem(self.entries, 'tags must be')

    def test_http_url(self):
        self.entries[MOD]['versions'][0]['url'] = self.entries[MOD]['versions'][0]['url'].replace('https', 'http')
        self.assertProblem(self.entries, 'must start with https://')

    def test_host_not_allowed(self):
        self.entries[MOD]['versions'][0]['url'] = 'https://example.com/ExampleAuthor-Example_Mod-1.1.0.zip'
        self.assertProblem(self.entries, 'example.com is not an allowed host')

    def test_github_url_must_be_a_release(self):
        self.entries[MOD]['versions'][0]['url'] = \
            'https://github.com/example/example-mod/raw/main/ExampleAuthor-Example_Mod-1.1.0.zip'
        self.assertProblem(self.entries, 'must be a release download')

    def test_url_with_user_name(self):
        self.entries[MOD]['versions'][0]['url'] = \
            'https://me@github.com/example/example-mod/releases/download/v1.1.0/ExampleAuthor-Example_Mod-1.1.0.zip'
        self.assertProblem(self.entries, 'no user name')

    def test_url_ends_in_file_name(self):
        self.entries[MOD]['versions'][0]['file'] = 'Other.zip'
        self.assertProblem(self.entries, 'the url must end in the file name')

    def test_picture_host(self):
        self.entries[MOD]['picture'] = 'https://example.com/picture.png'
        self.assertProblem(self.entries, 'picture: example.com is not an allowed host')

    def test_hash_form(self):
        v = self.entries[MOD]['versions'][0]
        v['sha256'] = v['sha256'].upper()
        self.assertProblem(self.entries, 'sha256 must be')

    def test_size_is_a_number(self):
        self.entries[MOD]['versions'][0]['size'] = True
        self.assertProblem(self.entries, 'size must be')

    def test_version_form(self):
        self.entries[MOD]['versions'][0]['version'] = 'v1.1'
        self.assertProblem(self.entries, 'version must be')

    def test_duplicate_version(self):
        self.entries[MOD]['versions'][1]['version'] = '1.1'
        self.assertProblem(self.entries, 'version 1.1 is listed twice')

    def test_game_build_form(self):
        self.entries[MOD]['versions'][0]['game_builds'] = ['200596']
        self.assertProblem(self.entries, 'game_builds must')

    def test_retubed_min_form(self):
        self.entries[MOD]['versions'][0]['retubed_min'] = '0.2'
        self.assertProblem(self.entries, 'retubed_min must')

    def test_extension_for_kind(self):
        v = self.entries[QUEST]['versions'][0]
        v['file'] = 'ExampleQuest.zip'
        v['url'] = v['url'].replace('.h3mod', '.zip')
        self.assertProblem(self.entries, 'must end in .h3mod')

    def test_dependency_must_be_listed(self):
        del self.entries[LIB]
        self.assertProblem(self.entries, 'example.author.examplelib is not in the list')

    def test_dependency_on_provided_id(self):
        lib = self.entries.pop(LIB)
        lib['provides'] = ['example.author.helper']
        lib['id'] = 'example.author.bundle'
        self.entries['example.author.bundle.json'] = lib
        self.entries[MOD]['versions'][0]['dependencies'] = [{'id': 'example.author.helper', 'min_version': '9.0'}]
        self.assertEqual(problems_of(self.entries), [])

    def test_dependency_on_itself(self):
        self.entries[MOD]['versions'][0]['dependencies'] = [{'id': 'example.author.examplemod'}]
        self.assertProblem(self.entries, 'cannot depend on itself')

    def test_dependency_version_must_exist(self):
        self.entries[MOD]['versions'][0]['dependencies'][0]['min_version'] = '2.0'
        self.assertProblem(self.entries, 'no listed version of example.author.examplelib is 2.0 or newer')

    def test_dependency_twice(self):
        d = self.entries[MOD]['versions'][0]['dependencies']
        d.append(dict(d[0]))
        self.assertProblem(self.entries, 'is listed twice')


class Reading(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_duplicate_keys(self):
        H.write_repo(self.root, {}, raw={'a.json': b'{"id": "a", "id": "b"}'})
        _, found = V.load_entries(self.root)
        self.assertTrue(any('is there twice' in p for p in found), found)

    def test_not_json(self):
        H.write_repo(self.root, {}, raw={'a.json': b'{"id": '})
        _, found = V.load_entries(self.root)
        self.assertTrue(any('is not valid JSON' in p for p in found), found)

    def test_other_files(self):
        H.write_repo(self.root, {}, raw={'a.txt': b'x'})
        os.makedirs(os.path.join(self.root, 'mods', 'folder'))
        _, found = V.load_entries(self.root)
        self.assertEqual(len(found), 2, found)

    def test_main_on_examples(self):
        H.write_repo(self.root, H.examples())
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(V.main(['--root', self.root]), 0)
        self.assertIn('3 entries checked. No problems.', out.getvalue())

    def test_main_on_a_problem(self):
        e = H.examples()
        e[MOD]['kind'] = 'plugin'
        H.write_repo(self.root, e)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(V.main(['--root', self.root]), 1)
        self.assertIn('1 problem in 3 entries.', out.getvalue())

    def test_main_on_this_repository(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(V.main(['--root', H.ROOT]), 0)


class Archives(unittest.TestCase):
    """the file list of a zip, read without unpacking"""

    def names(self, files, kind='bepinex', tweak=None):
        path = os.path.join(self.tmp, 'f')
        with open(path, 'wb') as f:
            f.write(H.make_zip(files, tweak))
        return V.check_file(path, kind, 'Mod_ExampleQuest', 'f.h3mod' if kind == 'h3mod' else 'f.zip')

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def assertRefused(self, found, text):
        self.assertTrue(any(text in p for p in found), f'no problem with "{text}" in {found}')

    def test_good_plugin_zip(self):
        self.assertEqual(self.names({'manifest.json': b'{}', 'plugins/ExampleMod.dll': H.DLL}), [])

    def test_parent_folder(self):
        self.assertRefused(self.names({'../ExampleMod.dll': H.DLL}), '".."')

    def test_parent_folder_with_backslash(self):
        self.assertRefused(self.names({'plugins\\..\\..\\ExampleMod.dll': H.DLL}), '".."')

    def test_absolute(self):
        self.assertRefused(self.names({'/ExampleMod.dll': H.DLL}), 'absolute path')

    def test_drive_letter(self):
        self.assertRefused(self.names({'C:/ExampleMod.dll': H.DLL}), 'drive letter')

    def test_stream(self):
        self.assertRefused(self.names({'ExampleMod.dll:evil': H.DLL}), 'drive letter or a ":"')

    def test_device_name(self):
        self.assertRefused(self.names({'ExampleMod.dll': H.DLL, 'con.txt': b'x'}), 'reserves')

    def test_link(self):
        def link(info):
            if info.filename == 'link':
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.assertRefused(self.names({'ExampleMod.dll': H.DLL, 'link': b'/etc/passwd'}, tweak=link), 'is a link')

    def test_encrypted_flag(self):
        info = zipfile.ZipInfo('ExampleMod.dll')
        info.flag_bits = 1
        self.assertRefused(V.check_zip_names([info], 'bepinex'), 'encrypted')

    def test_same_name_twice(self):
        self.assertRefused(self.names({'ExampleMod.dll': H.DLL, 'examplemod.DLL': H.DLL}), 'twice')

    def test_bepinex_itself(self):
        self.assertRefused(self.names({'ExampleMod.dll': H.DLL, 'BepInEx/core/BepInEx.dll': H.DLL}),
                           'part of BepInEx itself')
        self.assertRefused(self.names({'ExampleMod.dll': H.DLL, 'winhttp.dll': H.DLL}), 'part of BepInEx itself')

    def test_game_file(self):
        self.assertRefused(self.names({'ExampleMod.dll': H.DLL, 'GameAssembly.dll': H.DLL}), 'a file of the game')

    def test_no_dll(self):
        self.assertRefused(self.names({'readme.md': b'x'}), 'holds no .dll')

    def test_too_many_files(self):
        old = V.MAX_FILES
        V.MAX_FILES = 3
        try:
            self.assertRefused(self.names({f'{i}.dll': H.DLL for i in range(5)}), 'more than 3 files')
        finally:
            V.MAX_FILES = old

    def test_too_large_unpacked(self):
        old = V.MAX_TOTAL
        V.MAX_TOTAL = 1000
        try:
            self.assertRefused(self.names({'ExampleMod.dll': H.DLL + b'\x00' * 2000}), 'unpacks to more than')
        finally:
            V.MAX_TOTAL = old

    def test_good_quest_mod(self):
        recipe = json.dumps({'format': 2, 'id': 'Mod_ExampleQuest', 'name': 'Example Quest Mod'}).encode()
        self.assertEqual(self.names({'mod.json': recipe, 'icon.png': b'x'}, kind='h3mod'), [])

    def test_quest_mod_with_another_id(self):
        recipe = json.dumps({'format': 2, 'id': 'Mod_Other'}).encode()
        self.assertRefused(self.names({'mod.json': recipe}, kind='h3mod'), "'Mod_Other'")

    def test_quest_mod_without_recipe(self):
        self.assertRefused(self.names({'readme.md': b'x'}, kind='h3mod'), 'has no mod.json')

    def test_quest_native(self):
        recipe = json.dumps({'id': 'Mod_ExampleQuest'}).encode()
        self.assertRefused(self.names({'mod.json': recipe, 'lib/libmod.so': b'\x7fELF'}, kind='h3mod'),
                           'native Quest code')

    def test_dll(self):
        path = os.path.join(self.tmp, 'ExampleLib.dll')
        with open(path, 'wb') as f:
            f.write(H.DLL)
        self.assertEqual(V.check_file(path, 'bepinex', 'x', 'ExampleLib.dll'), [])

    def test_dll_that_is_not(self):
        path = os.path.join(self.tmp, 'ExampleLib.dll')
        with open(path, 'wb') as f:
            f.write(H.make_zip({'a.dll': H.DLL}))
        self.assertRefused(V.check_file(path, 'bepinex', 'x', 'ExampleLib.dll'), 'not a Windows DLL')

    def test_zip_that_is_a_program(self):
        path = os.path.join(self.tmp, 'f.zip')
        with open(path, 'wb') as f:
            f.write(H.DLL)
        self.assertRefused(V.check_file(path, 'bepinex', 'x', 'f.zip'), 'not a zip')


class Downloads(unittest.TestCase):
    """--download against a stand-in for the network"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.real_open = V.open_url

    def tearDown(self):
        V.open_url = self.real_open
        shutil.rmtree(self.tmp, ignore_errors=True)

    def serve(self, files):
        V.open_url = H.Served(files)
        return V.open_url

    def test_matching_pin(self):
        data = H.make_zip({'plugins/ExampleMod.dll': H.DLL})
        e = H.pinned(H.example('example.author.examplemod'), data)
        v = e['versions'][0]
        self.serve({v['url']: data})
        self.assertEqual(V.check_download(e, v, self.tmp), [])
        self.assertEqual(os.listdir(self.tmp), [])

    def test_changed_file(self):
        data = H.make_zip({'plugins/ExampleMod.dll': H.DLL})
        e = H.pinned(H.example('example.author.examplemod'), data)
        v = e['versions'][0]
        changed = bytearray(data)
        changed[-30] ^= 0xFF                           # same size, one byte different
        self.serve({v['url']: bytes(changed)})
        found = V.check_download(e, v, self.tmp)
        self.assertTrue(any('the download has the SHA-256' in p for p in found), found)

    def test_larger_than_pinned(self):
        data = H.make_zip({'plugins/ExampleMod.dll': H.DLL})
        e = H.pinned(H.example('example.author.examplemod'), data)
        v = e['versions'][0]
        self.serve({v['url']: data + b'\x00' * 100})
        found = V.check_download(e, v, self.tmp)
        self.assertTrue(any('is larger than' in p for p in found), found)

    def test_path_trick_in_download(self):
        data = H.make_zip({'../../ExampleMod.dll': H.DLL})
        e = H.pinned(H.example('example.author.examplemod'), data)
        v = e['versions'][0]
        self.serve({v['url']: data})
        found = V.check_download(e, v, self.tmp)
        self.assertTrue(any('".."' in p for p in found), found)

    def test_unreachable(self):
        e = H.example('example.author.examplemod')
        self.serve({})
        found = V.check_download(e, e['versions'][0], self.tmp)
        self.assertTrue(any('could not be downloaded' in p for p in found), found)

    def test_redirect_to_another_host_is_refused(self):
        h = V._Redirects()
        with self.assertRaises(V.DownloadError):
            h.redirect_request(None, None, 302, 'Found', {}, 'https://example.com/file.zip')
        with self.assertRaises(V.DownloadError):
            h.redirect_request(None, None, 302, 'Found', {}, 'http://objects.githubusercontent.com/file.zip')

    def test_only_new_or_changed_versions(self):
        old = H.examples()
        new = copy.deepcopy(old)
        v = new[MOD]['versions'][0]
        v['sha256'] = 'f' * 64
        todo = V.changed_versions(old, new)
        self.assertEqual([(e['id'], x['version']) for e, x in todo], [('example.author.examplemod', '1.1.0')])
        self.assertEqual(len(V.changed_versions({}, new)), 4)

    def test_main_downloads_every_file(self):
        lib = H.DLL
        mod = H.make_zip({'plugins/ExampleMod.dll': H.DLL})
        quest = H.make_zip({'mod.json': json.dumps({'id': 'Mod_ExampleQuest'}).encode()})
        e = H.examples()
        e[LIB] = H.pinned(e[LIB], lib)
        e[MOD] = H.pinned(H.pinned(e[MOD], mod, 0), mod, 1)
        e[QUEST] = H.pinned(e[QUEST], quest)
        H.write_repo(self.tmp, e)
        served = self.serve({e[LIB]['versions'][0]['url']: lib, e[QUEST]['versions'][0]['url']: quest,
                             e[MOD]['versions'][0]['url']: mod, e[MOD]['versions'][1]['url']: mod})
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(V.main(['--root', self.tmp, '--download']), 0, out.getvalue())
        self.assertEqual(len(served.asked), 4)

    @unittest.skipUnless(shutil.which('git'), 'git is not installed')
    def test_base_ref_downloads_only_the_change(self):
        lib = H.DLL
        e = H.examples()
        del e[MOD]
        e[LIB] = H.pinned(e[LIB], lib)
        H.write_repo(self.tmp, e)
        git = ['git', '-C', self.tmp, '-c', 'user.name=test', '-c', 'user.email=test@example.invalid',
               '-c', 'commit.gpgsign=false']
        subprocess.run(git + ['init', '-q'], check=True)
        subprocess.run(git + ['add', '-A'], check=True)
        subprocess.run(git + ['commit', '-q', '-m', 'base'], check=True)
        quest = H.make_zip({'mod.json': json.dumps({'id': 'Mod_ExampleQuest'}).encode()})
        e[QUEST] = H.pinned(e[QUEST], quest)
        H.write_repo(self.tmp, e)
        served = self.serve({e[QUEST]['versions'][0]['url']: quest})
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(V.main(['--root', self.tmp, '--download', '--base-ref', 'HEAD']), 0, out.getvalue())
        self.assertEqual(served.asked, [e[QUEST]['versions'][0]['url']])


class Schema(unittest.TestCase):
    """the JSON Schemas say what the validator checks"""

    def load(self, name):
        with open(os.path.join(H.ROOT, 'schema', name), encoding='utf-8') as f:
            return json.load(f)

    def test_entry_schema_fields(self):
        s = self.load('mod.schema.json')
        self.assertEqual(set(s['properties']), set(V.ENTRY_KEYS))
        self.assertEqual(set(s['required']), {k for k, r in V.ENTRY_KEYS.items() if r})
        ver = s['$defs']['version']
        self.assertEqual(set(ver['properties']), set(V.VERSION_KEYS))
        self.assertEqual(set(ver['required']), {k for k, r in V.VERSION_KEYS.items() if r})
        self.assertEqual(s['properties']['tags']['items']['enum'], list(V.TAGS))
        self.assertEqual(s['properties']['kind']['enum'], list(V.KINDS))

    def test_index_schema_format(self):
        s = self.load('index.schema.json')
        self.assertEqual(s['properties']['format']['const'], V.FORMAT)


if __name__ == '__main__':
    unittest.main()
