# 海克斯大乱斗复盘教练

[English](README.md) · **简体中文**

打完一局海克斯大乱斗，用自己以前玩同一英雄的战绩作对照。复盘里能看见每分钟英雄伤害、参团率、敌我阵容、终局装备和海克斯，以及下一局值得试的一项调整。

## 选哪个版本？

| 形态 | 适合的用法 | 下载 |
| --- | --- | --- |
| **独立 Mac 项目** | 希望每局打完自动存档，用浏览器打开本地复盘。Python 3.9 及以上即可直接运行。 | [Mac 项目 ZIP](https://github.com/xuzm15/aram-mayhem-coach/releases/latest/download/aram-mayhem-coach-macos.zip) |
| **Agent Skill** | 希望在 ChatGPT、Codex 或 Claude Code 里追问某局表现。提供脱敏 JSON，或在 Mac 上指定本地档案。 | [Skill ZIP](https://github.com/xuzm15/aram-mayhem-coach/releases/latest/download/aram-mayhem-coach-skill.zip) |
| **插件** | 希望从仓库插件市场安装、给团队分发，或准备提交到插件目录。包内包含 OpenAI 与 Claude Code 清单。 | [插件 ZIP](https://github.com/xuzm15/aram-mayhem-coach/releases/latest/download/aram-mayhem-coach-plugin.zip) |

Mac 项目负责采集。Skill 和插件负责对话复盘。如果手里已有兼容的战绩导出，单用 Skill 或插件就能分析。

## 先看一局

下载并解压 Mac 项目，或克隆仓库，在目录里运行：

```sh
./coach demo demo.html --language zh
open demo.html
```

演示使用虚构的布隆对局，离线即可运行。要保存真实战绩，在 Mac 上登录英雄联盟客户端，再运行 `./coach install --language zh`。用 `./coach open` 打开最新报告，`./coach stop` 停止自动采集。英文复盘使用 `--language en`。真实比赛中的英雄、装备和强化名称沿用游戏客户端的语言。

## 仓库目录

| 路径 | 用途 |
| --- | --- |
| `src/aram_mayhem_coach/` | 采集、复盘、CLI 和 macOS 后台服务的 Python 源码 |
| `macos/` | 可双击的中英文启动入口 |
| `plugins/aram-mayhem-coach/` | 可独立分发的插件、平台清单，以及 `skills/` 下的 Skill 唯一源文件 |
| `.agents/plugins/`、`.claude-plugin/` | 两个平台的仓库级插件市场目录 |
| `docs/` | 中英文安装、使用与发布文档 |
| `scripts/`、`tests/` | 发布构建脚本及回归测试 |

[安装与使用](docs/guide.zh-CN.md) · [构建与发布](docs/releases.zh-CN.md) · [GitHub Releases](https://github.com/xuzm15/aram-mayhem-coach/releases)

这是玩家开发的独立项目，与 Riot Games 无隶属关系。
