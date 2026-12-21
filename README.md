# RETUBED-Mods

A list of mods for [RETUBED](https://github.com/TimBuckrue/RETUBED), the PC VR rebuild of H3VR2. RETUBED 0.2.20 and newer show it in the **Mod browser** on the Mods page.

The list holds one small entry per mod. It does not hold the mods' files. Each file stays on its author's own GitHub release page, and the entry pins it by size and SHA-256.

## For players

- **Mods are other people's code.** A BepInEx plugin runs with the same rights as the game. Install only mods you trust.
- **A person reviews every entry** before it is added. The review reads the entry, the release page, and the file list. It is not a security audit of the mod's code.
- **The pin protects the file, not the mod.** A file that changes after review no longer matches its entry, so a changed download is caught. A mod that was harmful when it was reviewed matches its pin like any other.
- **Problems with a mod** go to its author. Turn mods off and check that the problem still happens before you report it to RETUBED. To report a listed mod that is broken or misleading, open a [problem report](../../issues/new?template=report-a-problem.yml). For a mod that does harm, see [Security](SECURITY.md).

## For mod authors

Release your mod on your own GitHub repository first. Then submit it one of two ways.

- **A pull request.** Add one file, `mods/<your mod's ID>.json`, and nothing else. The checks run by themselves.
- **An issue.** Fill in [Submit a mod](../../issues/new?template=submit-a-mod.yml). A reviewer writes the entry for you.

To update, add the new version to the top of your entry's `versions`, the same two ways. To have your mod taken off the list, open a [removal request](../../issues/new?template=remove-a-mod.yml). An author's request is always granted.

### What a submission needs

- You are the mod's author, or you have the author's permission.
- The file is the author's own GitHub release, a `.dll`, `.zip`, or `.h3mod`.
- The ID is the one RETUBED's Mods page shows for the mod. A BepInEx plugin's ID is its GUID. A Quest mod's ID is the `id` in its `mod.json`.
- A one-line description that says what the mod changes.
- The game build you tested it on, such as `v200599`, and the lowest RETUBED version it needs.

The full rules, and what gets a mod refused or removed, are in [Contributing](CONTRIBUTING.md).

### An entry

`mods/example.author.examplemod.json`:

```json
{
  "id": "example.author.examplemod",
  "kind": "bepinex",
  "name": "Example Mod",
  "author": "example.author",
  "description": "Adds a button to the Hub that writes a line to the log.",
  "home": "https://github.com/example/example-mod",
  "license": "MIT",
  "picture": "https://raw.githubusercontent.com/example/example-mod/main/picture.png",
  "tags": ["tools"],
  "versions": [
    {
      "version": "1.1.0",
      "url": "https://github.com/example/example-mod/releases/download/v1.1.0/ExampleAuthor-Example_Mod-1.1.0.zip",
      "file": "ExampleAuthor-Example_Mod-1.1.0.zip",
      "size": 48213,
      "sha256": "44d713dfb9c558e65f34cb0b09455213efbfb45a8ea70ce5a8ad14a0c3efa07c",
      "game_builds": ["v200599"],
      "retubed_min": "0.2.20",
      "dependencies": [
        {"id": "example.author.examplelib", "min_version": "1.0.0"}
      ]
    }
  ]
}
```

| Field | What it holds |
|---|---|
| `id` | The mod's ID, as above. The file is named after it. |
| `kind` | `bepinex` or `h3mod`. |
| `name`, `author` | Up to 60 characters each. |
| `description` | One line, up to 200 characters. |
| `home` | The mod's home page. |
| `license` | The mod's license, such as `MIT`, or `none stated`. |
| `picture` | Optional. A picture on GitHub. |
| `tags` | Optional. Up to three of `weapons`, `items`, `levels`, `gameplay`, `interface`, `visuals`, `audio`, `tools`, and `library`. |
| `provides` | Optional, BepInEx only. The GUIDs of other plugins in the same file. |
| `versions` | Newest first. Each has the fields below. |
| `version` | The mod's version, as the Mods page shows it. |
| `url` | `https://github.com/<owner>/<repo>/releases/download/<tag>/<file>` |
| `file`, `size`, `sha256` | The file's name, its size in bytes, and its SHA-256 in lowercase. |
| `game_builds` | The game builds this version was tested on. Add a build after testing a game update. The file stays the same. |
| `retubed_min` | The lowest RETUBED version it needs. |
| `dependencies` | Optional. Mods this version needs, by ID, each with an optional `min_version`. Each must be in the list. BepInEx itself is not listed. |

Get the size and hash in PowerShell:

```powershell
(Get-Item .\ExampleAuthor-Example_Mod-1.1.0.zip).Length
(Get-FileHash .\ExampleAuthor-Example_Mod-1.1.0.zip -Algorithm SHA256).Hash.ToLower()
```

The formats are in [schema](schema). `index.json` is built from the entries after each change. Do not edit it.

## What the checks do

Every pull request runs `tools/validate.py`. It needs Python 3 and nothing else.

- **The entry.** Required fields, their form, the ID against the file name, an `https` release URL on GitHub, versions listed once, IDs used once across the list, and dependencies that are in the list.
- **The file.** It downloads each new or changed file, compares its size and SHA-256, and reads a zip's file list without unpacking it. It refuses absolute paths, `..`, drive letters, links, encrypted files, more than 5,000 files or 1 GB unpacked, BepInEx itself, and files of the game. A `.h3mod`'s `mod.json` must have the entry's ID.
- **Never run.** Nothing in a download is run.

The checks do not read a mod's code. They do not find malware.

Run them yourself from this repository's folder:

```powershell
python tools/validate.py --download
python -m unittest
```

## License

The list, its scripts, and its documents are under the [MIT license](LICENSE). Each mod keeps its own author's license. No mod is covered by this repository's license.
