# 构建和发布一个版本

[English](releases.md) · [使用指南](guide.zh-CN.md)

在 **Git 源码仓库**中执行：

```sh
python3 -m unittest discover -s tests -v
python3 scripts/build_release.py
(cd dist && shasum -a 256 -c SHA256SUMS)
```

构建器从 `src/aram_mayhem_coach/__init__.py` 读取版本，检查插件身份、版本及两个市场清单的目标，然后生成三个 ZIP。文件顺序、时间戳和启动器权限固定。同一份源码使用相同 Python 与压缩实现构建时，产物可以逐字节核对。Skill 的源文件统一维护在 `plugins/aram-mayhem-coach/skills/aram-mayhem-coach/`，独立 Skill 和插件都会带上同一份修改。

| `dist/` 下的文件 | 压缩包结构 | 解压后的验收方法 |
| --- | --- | --- |
| `aram-mayhem-coach-macos.zip` | 单个项目目录，含 `coach`、`src/`、`macos/` 和双语文档 | 运行 `./coach --version`，分别生成中、英文示例报告。 |
| `aram-mayhem-coach-skill.zip` | 单个 `aram-mayhem-coach/` 文件夹，含 `SKILL.md`、分析脚本和虚构战绩 | 在 Skill 目录运行 `python3 scripts/review.py --export assets/example-export.json`。布隆当局分均伤害应为 1,200，此前可比的 1 场为 900。 |
| `aram-mayhem-coach-plugin.zip` | 根目录下有 `plugin.json`、兼容清单、图标与 Skill | 运行 `claude plugin validate --strict /插件解压目录`，再用插件内置的 Skill 分析其示例。 |

新版本发布前，统一更新项目和插件版本，运行测试，推送核对后的提交，然后基于该提交创建 GitHub 标签和 Release。上传三个 ZIP 及 `SHA256SUMS`。两个 README 使用固定文件名链接最新版本；GitHub 自动生成的源码压缩包另行保留。

## 插件分发

仓库本身即可作为插件市场。可用 `claude plugin validate --strict` 分别检查插件目录与仓库市场。OpenAI 采用可移植的根清单；两个平台的市场目录均指向同一插件。[OpenAI 打包规范](https://developers.openai.com/plugins/build/plugins) · [Claude Code 插件市场](https://code.claude.com/docs/en/plugin-marketplaces)

如需进入 OpenAI 的官方公共目录，发布者须使用已验证的开发者身份上传插件 ZIP，完成平台检查并送审，通过后选择发布。此仓库发布只含 Skill 的插件。Mac 自动采集项目由使用者另行安装。[官方送审流程](https://developers.openai.com/plugins/deploy/submission)
