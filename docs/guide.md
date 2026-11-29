# Install and use the coach

[简体中文](guide.zh-CN.md) · [Download an edition](https://github.com/xuzm15/aram-mayhem-coach/releases/latest)

## Standalone Mac project

1. Extract the Mac ZIP. From the extracted directory run `./coach demo demo.html --language en`, then `open demo.html`. The fictional match needs neither a login nor a network connection.
2. Open League of Legends and sign in to the account you want to archive. Double-click **macos/Install.command** or run `./coach install --language en`. The job binds to the first signed-in account it successfully reads. It checks the local client every 60 seconds while you are logged in to macOS.
3. After a match, double-click **macos/Open Latest Review.command** or run `./coach open`. The report links to your match history. Use **macos/Stop.command** or `./coach stop` to stop the job and keep your archive.

The runtime requires Python 3.9 or newer and uses the standard library. Reports and the SQLite archive live under `~/Library/Application Support/aram-mayhem-coach/data/`. If macOS notifications are off, you can still open saved reviews. For a single foreground collection cycle, use `./coach watch --data-dir "/path/to/your/archive" --language en`.

### Export matches for a chat

Run the following on the Mac with the League client open:

```sh
./coach collect --game-logs -o mayhem_export.json
```

The default window starts 30 days before today and includes both endpoints, using London calendar dates. Set `--start YYYY-MM-DD --end YYYY-MM-DD` to change it. The runtime reads only the loopback LCU integration using GET. The client supplies the accessible history; its list can repeat pages and timelines can omit purchases. The collector can also cross-check match references found in game logs. The export contains champion lineups, times and statistics, with player names, account IDs and credentials omitted. Attaching it to a chat shares the included match details with that host.

## Install just the Skill

**ChatGPT.** On an account with skill uploads enabled, use **Plugins → Skills → Add → Upload from your computer** and select the *Skill* ZIP. After the platform scan, attach your export and ask for a review. For a quick test, use the included fictional file at `assets/example-export.json` inside the skill folder. Hosted chats use files you provide. [OpenAI’s Skills guide](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

**Codex.** Extract the Skill ZIP so that `~/.agents/skills/aram-mayhem-coach/SKILL.md` exists, or use `.agents/skills/` inside a project. In a new session, ask `$aram-mayhem-coach` to review an export or, on your Mac, the existing local archive. [Codex Skills](https://developers.openai.com/codex/skills/)

**Claude Code.** Extract the same folder under `~/.claude/skills/` for your account, or `.claude/skills/` for one project. Start a session and invoke `/aram-mayhem-coach`. [Claude Code Skills](https://code.claude.com/docs/en/skills)

Try: “Review my latest Braum match. Compare champion damage per minute and deaths per ten minutes with my earlier Braum games. Which gear or augment choice should I try changing next game, and why?” When only one comparison exists, expect a sample-size note. The assistant can answer in English or Chinese.

## Install the Plugin

The plugin contains the same self-contained coaching workflow. The two repo catalogs point to the same version.

**Claude Code** — run inside Claude Code:

```text
/plugin marketplace add xuzm15/aram-mayhem-coach
/plugin install aram-mayhem-coach@aram-mayhem-tools
```

Invoke `/aram-mayhem-coach:aram-mayhem-coach` after loading the plugin. For a local preview, extract the Plugin ZIP into an empty folder and start `claude --plugin-dir /path/to/extracted-plugin`. [Claude Code plugins](https://code.claude.com/docs/en/plugins/install)

**Codex** — in a CLI with plugin support:

```sh
codex plugin marketplace add xuzm15/aram-mayhem-coach
codex plugin add aram-mayhem-coach@aram-mayhem-tools
```

On supported ChatGPT desktop surfaces, use the configured repository marketplace in the Plugins directory. Availability depends on the client and workspace. The public GitHub release is available directly; a listing in OpenAI’s public directory has a separate review process. [OpenAI plugin packaging](https://developers.openai.com/plugins/build/plugins) · [Directory submission](https://developers.openai.com/plugins/deploy/submission)

## Reading the numbers

Champion DPM is damage to champions divided by match minutes. Damage share is your share of the team’s champion damage. Kill participation is (kills + assists) / team kills. For baselines, compare earlier games of the same champion and queue, preferring the same patch. Short games, missing fields and small samples are called out. Item slots show end-of-game inventory. Positioning, skillshot accuracy and the causal contribution of an augment each require additional evidence.
