# ARAM Mayhem Coach

**English** · [简体中文](README.zh-CN.md)

Review a League of Legends ARAM Mayhem match against your own earlier games on the same champion. See how often you joined kills, how much champion damage you dealt per minute, who you were facing, and which items and augments might be worth changing next time.

## Choose an edition

| Edition | Use it when you want to… | Download |
| --- | --- | --- |
| **Standalone Mac project** | Save matches automatically and open a private HTML review after each game. Run it directly with Python 3.9+. | [Mac ZIP](https://github.com/xuzm15/aram-mayhem-coach/releases/latest/download/aram-mayhem-coach-macos.zip) |
| **Agent Skill** | Ask ChatGPT, Codex, or Claude Code a coaching question about a match. Supply a sanitized JSON export or select the local archive on your Mac. | [Skill ZIP](https://github.com/xuzm15/aram-mayhem-coach/releases/latest/download/aram-mayhem-coach-skill.zip) |
| **Plugin** | Install the coaching skill from this repository’s marketplace, distribute it to a team, or prepare a directory submission. Includes OpenAI and Claude Code manifests. | [Plugin ZIP](https://github.com/xuzm15/aram-mayhem-coach/releases/latest/download/aram-mayhem-coach-plugin.zip) |

The Mac edition collects the games. The Skill and Plugin review the data you choose. You can use either integration on its own if you already have a compatible export.

## Try a match

From a checkout or the extracted Mac ZIP, run:

```sh
./coach demo demo.html --language en
open demo.html
```

The demo uses a fictional Braum match and runs offline. To start collecting real games, sign in to the League client on your Mac and run `./coach install --language en`. Use `./coach open` for the latest review and `./coach stop` to stop background collection. Use `--language zh` for Chinese reports. Champion, item and augment names in real matches follow the game client’s catalog language.

## Repository guide

| Path | Contents |
| --- | --- |
| `src/aram_mayhem_coach/` | Python package for local collection, reports and macOS service management |
| `macos/` | Double-click launchers in English and Chinese |
| `plugins/aram-mayhem-coach/` | Distributable plugin, host manifests and the canonical portable Skill in `skills/` |
| `.agents/plugins/`, `.claude-plugin/` | Repository marketplace catalogs |
| `docs/` | Installation, usage and release guides in both languages |
| `scripts/`, `tests/` | Reproducible release builder and regression tests |

[Installation and examples](docs/guide.md) · [Build and publish](docs/releases.md) · [GitHub Releases](https://github.com/xuzm15/aram-mayhem-coach/releases)

An independent player project, unaffiliated with Riot Games.
