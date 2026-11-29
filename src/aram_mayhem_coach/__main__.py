"""Command-line dispatcher. Each command owns its own options and help."""

import argparse
import sys

from . import __version__


COMMANDS = {
    "demo": "Generate a fictional, offline review / 生成虚构对局复盘",
    "collect": "Export anonymized matches from the local client / 导出本机脱敏战绩",
    "watch": "Run one collection and reporting cycle / 执行一轮采集与复盘",
    "install": "Install or update the macOS background job / 安装或更新后台任务",
    "stop": "Stop the job and keep saved reports / 停用后台任务，保留档案",
    "open": "Open the latest saved review / 打开最新复盘",
}


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    summary = "\n".join(f"  {name:<9}{description}" for name, description in COMMANDS.items())
    parser = argparse.ArgumentParser(
        prog="coach", description="ARAM Mayhem Coach · 海克斯大乱斗复盘",
        usage="coach [--version] <command> [options]",
        epilog=summary + "\n\nUse 'coach <command> --help' for options. / 使用子命令的 --help 查看选项。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"ARAM Mayhem Coach {__version__}")
    parser.add_argument("command", choices=COMMANDS, metavar="<command>")
    if not args:
        parser.print_help()
        return 0
    command = parser.parse_args(args[:1]).command
    options = args[1:]
    if command == "demo":
        from . import demo
        return demo.main(options)
    if command == "collect":
        from . import collect_mayhem
        return collect_mayhem.main(options)
    if command == "watch":
        from . import watcher
        try:
            return watcher.main(options)
        except (ValueError, OSError, watcher.sqlite3.Error, KeyError, watcher.lcu.ReadError) as exc:
            print(f"Watch cycle could not finish / 本轮未完成 ({type(exc).__name__}).", file=sys.stderr)
            return 1
    from . import manage
    return manage.main(command, options)


if __name__ == "__main__":
    sys.exit(main())
