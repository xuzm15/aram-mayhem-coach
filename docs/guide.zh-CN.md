# 安装与使用

[English](guide.md) · [下载发布包](https://github.com/xuzm15/aram-mayhem-coach/releases/latest)

## 独立 Mac 项目

1. 解压 Mac 包。在目录里运行 `./coach demo demo.html --language zh`，再用 `open demo.html` 打开虚构示例。体验示例可以离线，也无需登录游戏。
2. 在这台 Mac 上登录想要复盘的英雄联盟账号。双击 **macos/安装.command** 或运行 `./coach install --language zh`。后台任务绑定首次成功读到的已登录账号，在你登录 macOS 期间每 60 秒检查一次。
3. 结算后双击 **macos/打开最新复盘.command** 或运行 `./coach open`，也可以从报告翻阅历史。双击 **macos/停用.command** 或运行 `./coach stop`，会停止后台任务并保留档案。

运行需要 Python 3.9 或更新版本，仅使用标准库。报告和 SQLite 档案位于 `~/Library/Application Support/aram-mayhem-coach/data/`。即使关闭 macOS 通知也能打开报告。要在前台采集一轮，可用 `./coach watch --data-dir "/自己的档案目录" --language zh`。

### 导出一份用于聊天的战绩

打开 Mac 上的英雄联盟客户端，运行：

```sh
./coach collect --game-logs -o mayhem_export.json
```

默认按伦敦日期取今天至此前 30 天，含首尾。用 `--start YYYY-MM-DD --end YYYY-MM-DD` 指定范围。采集器只向本机 LCU 发送 GET 请求。实际历史范围由客户端决定，可能遇到翻页重复、缺少购买事件等情况。工具也会用游戏日志里的对局编号补查并核对本人身份。JSON 保留开局时间、阵容和赛后统计，省去玩家姓名、账号标识和认证信息。把文件附在聊天中时，会向该聊天平台分享其中的对局数据。

## 单独安装 Skill

**ChatGPT**：在已开放 Skill 上传的账号中，进入 **Plugins → Skills → Add → Upload from your computer**，选择 *Skill* ZIP，待平台扫描后使用。附上你导出的战绩，也可以先用 Skill 目录中的虚构示例 `assets/example-export.json` 体验。云端聊天通过你提供的文件复盘。[OpenAI 官方 Skills 指南](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

**Codex**：解压后确保存在 `~/.agents/skills/aram-mayhem-coach/SKILL.md`，或装在单个项目的 `.agents/skills/` 下。在新会话中调用 `$aram-mayhem-coach`，指定战绩 JSON；在本机也可明确要求读取已有复盘档案。[Codex Skills 文档](https://developers.openai.com/codex/skills/)

**Claude Code（CC）**：把同一个 Skill 文件夹放到 `~/.claude/skills/`，或放入单个项目的 `.claude/skills/`。启动会话后调用 `/aram-mayhem-coach`。[Claude Code Skills 文档](https://code.claude.com/docs/en/skills)

可以问：“复盘我最近一场布隆。和我以前的布隆相比，每分钟英雄伤害、每十分钟死亡各是多少？下一局我最值得换哪一件装备或哪类海克斯，为什么？”若只有一场可比历史，结论会注明样本量。提问和回答均可使用中英文。

## 安装插件

插件内置同一份教练 Skill。两个宿主的仓库市场指向同一版本。

**Claude Code**：在 Claude Code 内执行：

```text
/plugin marketplace add xuzm15/aram-mayhem-coach
/plugin install aram-mayhem-coach@aram-mayhem-tools
```

加载后调用 `/aram-mayhem-coach:aram-mayhem-coach`。也可以将插件 ZIP 解压到空目录，用 `claude --plugin-dir /插件解压目录` 预览。[Claude Code 插件指南](https://code.claude.com/docs/en/plugins/install)

**Codex**：在支持插件的 CLI 中执行：

```sh
codex plugin marketplace add xuzm15/aram-mayhem-coach
codex plugin add aram-mayhem-coach@aram-mayhem-tools
```

支持仓库市场的 ChatGPT 桌面端也可以在 Plugins 目录中选择已配置的仓库来源。入口取决于客户端版本及工作区权限。GitHub 上可直接分发这个版本；进入 OpenAI 的官方公共目录另有审核流程。[OpenAI 插件打包](https://developers.openai.com/plugins/build/plugins) · [官方目录送审](https://developers.openai.com/plugins/deploy/submission)

## 怎样读复盘

每分钟英雄伤害取对英雄伤害除以比赛分钟数；队伍伤害占比取本人英雄伤害除以队伍英雄伤害；参团率取击杀加助攻除以本队击杀。基线只查本局之前的同队列、同英雄记录，优先同补丁，并标明短局、字段缺失和样本量。装备栏记录的是终局持有物。站位、技能命中率、某个强化究竟多打了多少伤害，需要结合额外证据判断。
