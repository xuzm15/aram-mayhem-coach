# Build and publish a version

[简体中文](releases.zh-CN.md) · [Usage guide](guide.md)

From a **source checkout**, run:

```sh
python3 -m unittest discover -s tests -v
python3 scripts/build_release.py
(cd dist && shasum -a 256 -c SHA256SUMS)
```

The builder reads the application version from `src/aram_mayhem_coach/__init__.py` and checks the plugin identity, version and marketplace targets. It assembles three ZIPs with stable member order, timestamps and executable permissions. The same checkout built with the same Python/compression implementation produces identical artifacts. Keep the canonical Skill under `plugins/aram-mayhem-coach/skills/aram-mayhem-coach/`; changes there flow into both agent-facing packages.

| File in `dist/` | Archive layout | Quick acceptance check after extraction |
| --- | --- | --- |
| `aram-mayhem-coach-macos.zip` | One project directory with `coach`, `src/`, `macos/` and bilingual documentation | Run `./coach --version`, then generate English and Chinese demos. |
| `aram-mayhem-coach-skill.zip` | One `aram-mayhem-coach/` folder containing `SKILL.md`, the review helper and a fictional export | From the skill folder, run `python3 scripts/review.py --export assets/example-export.json`. Braum’s selected DPM should be 1,200; the one earlier game is 900. |
| `aram-mayhem-coach-plugin.zip` | Root `plugin.json`, host compatibility manifests, icon and bundled skill | Run `claude plugin validate --strict /path/to/extracted-plugin`, then run the bundled skill against its sample. |

Before a new release, set the application and plugin versions consistently, run tests, push the reviewed commit and create a GitHub release for its tag. Attach the three ZIPs and `SHA256SUMS`. The download links in both READMEs resolve to the latest release using these stable filenames. The GitHub source archives are separate from the three edition-specific downloads.

## Plugin distribution

The repository can already act as a marketplace. Validate both the plugin directory and the repository marketplace with `claude plugin validate --strict`. The OpenAI layout uses a portable root manifest, and both host catalogs refer to the same plugin directory. [OpenAI packaging](https://developers.openai.com/plugins/build/plugins) · [Claude Code marketplaces](https://code.claude.com/docs/en/plugin-marketplaces)

To seek an OpenAI public-directory listing, the publisher uploads the plugin ZIP with their verified developer identity, completes the portal checks, submits for review and chooses publication after approval. This repo distributes a skills-only plugin. The Mac collector is a separate, opt-in local project. [Official submission process](https://developers.openai.com/plugins/deploy/submission)
