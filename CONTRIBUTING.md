# Contributing

Back to the [front page](README.md).

## The rules

A mod on this list must follow every rule below. A mod that breaks one is refused, or removed when it is found later.

### Who may submit

- **The author, or someone with the author's permission.** Say which in the submission. A reviewer may ask the author to confirm.
- **The author's own release.** The download is a file on the author's own GitHub release page. Not a copy, a mirror, or a repack.

### What a mod may not contain

- **Files of the game.** Nothing of H3VR2's own files, its code, its assets, or its saves, in any form. A Quest mod's recipe names the game's content. It does not copy it.
- **Files of the first game.** Nothing of H3VR's files, code, or assets.
- **Other people's work without permission.** Models, textures, sounds, code, or anything else. Credit what you use with permission.
- **BepInEx itself.** RETUBED installs BepInEx. A mod does not ship it.
- **Malware.** Nothing that harms the player's computer, reads their files or accounts, or hides what it does.
- **Hidden network use.** A mod that connects to the internet says so in its description, and says what it sends. Online play, telemetry, and update checks all count.
- **Anything that is not a mod.** Programs, installers, and scripts that run outside the game.

### What a mod must have

- **A description that says what the mod changes.** One line on this list. More on the home page.
- **A home page** where players can read about it and reach the author.
- **A license, or "none stated".** A mod with no license is listed as "none stated". The list never hosts the file, so no license is needed to be listed.
- **A version that matches the file.** The version on the Mods page in RETUBED, and the one in the entry, are the same.
- **The ID RETUBED shows.** A BepInEx plugin's GUID from `[BepInPlugin]`. A package with no plugin attribute uses its folder name, such as `Author-Name`. A Quest mod's `id` from its `mod.json`. The ID is how RETUBED matches an installed mod to its entry. It never changes once listed.

### What RETUBED supports

BepInEx 5 plugins and Quest `.h3mod` mods. Mods for H3VR, BepInEx 6 plugins, and native Quest mods are refused. See [Making mods](https://github.com/TimBuckrue/RETUBED/blob/main/docs/MODDING.md).

## Submitting

### By pull request

1. Fork this repository.
2. Add `mods/<your mod's ID>.json`. Copy the example in the [README](README.md#an-entry).
3. Run `python tools/validate.py --download` and fix what it reports.
4. Open the pull request. Change nothing outside your own file. Do not edit `index.json`.

### By issue

Fill in [Submit a mod](../../issues/new?template=submit-a-mod.yml). A reviewer writes the entry and links the pull request in your issue.

## How reviews go

1. The checks run. A submission with problems waits until they are fixed.
2. A reviewer installs the file in RETUBED and checks that the Mods page shows the same ID, name, and version as the entry.
3. The reviewer reads the release page and the file list against the rules, and starts the game with the mod.
4. The reviewer merges the pull request, or says what must change. A submission with no answer from its author for 30 days is closed. It can be submitted again.

A review does not read a mod's code line by line. It cannot prove a mod is safe.

## Updates

Add the new version to the top of `versions` in your entry, by pull request or by a new [Submit a mod](../../issues/new?template=submit-a-mod.yml) issue that names the mod's ID. Keep the older versions unless they are broken.

- **A new game build.** When a version still works after a game update, add the build to its `game_builds`. The file stays the same.
- **A replaced file.** A file on a release page that changes no longer matches its entry. Release it as a new version instead.
- **A new ID** is a new mod. Ask for the old entry's removal at the same time.

A version not tested on the newest game build stays on the list. It is marked as untested on that build.

## Removal

- **The author asks.** Open a [removal request](../../issues/new?template=remove-a-mod.yml). It is always granted.
- **A rule is broken.** The mod is removed, or the broken versions are. The author is told in an issue.
- **Harmful mods** are removed at once, without waiting for the author. See [Security](SECURITY.md).
- **A dead download.** A version whose file is gone is removed. A mod with no versions left is removed.

A removed mod can be submitted again once the problem is fixed.
