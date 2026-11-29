"""Install or stop this user's local macOS review job."""

import argparse
import fcntl
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile

from .language import cli_language


LABEL = "local.aram-mayhem-coach.watch"
PACKAGE = Path(__file__).resolve().parent
PROJECT = PACKAGE.parents[1]
ROOT = Path.home() / "Library/Application Support/aram-mayhem-coach"
AGENTS = Path.home() / "Library/LaunchAgents"
PLIST = AGENTS / (LABEL + ".plist")
APP = ROOT / "app"
DATA = ROOT / "data"
DOMAIN = "gui/" + str(os.getuid())
JOB = DOMAIN + "/" + LABEL
TAG = ".aram-mayhem-coach-owner"
TAG_CONTENT = LABEL + "\n"
MAC_ENTRIES = ("Install.command", "Stop.command", "Open Latest Review.command",
               "安装.command", "停用.command", "打开最新复盘.command")
REQUIRED_MODULES = {"__init__", "__main__", "watcher", "coach", "gear_context", "collect_mayhem",
                    "manage", "demo", "language", "messages_zh"}
LEGACY_FILES = {"watcher.py", "coach.py", "collect_mayhem.py", "gear_context.py", "manage.py", "entry.zsh",
                "安装.command", "停用.command", "打开最新复盘.command"}


class ManagementError(Exception):
    def __init__(self, english, chinese=None):
        super().__init__(english)
        self.chinese = chinese or english



def marked(directory):
    marker = directory / TAG
    return (directory.is_dir() and not directory.is_symlink() and
            marker.is_file() and not marker.is_symlink() and
            marker.read_text(encoding="utf-8") == TAG_CONTENT)


def ensure_root():
    if not ROOT.exists() and not ROOT.is_symlink():
        ROOT.mkdir(mode=0o700, parents=True)
        (ROOT / TAG).write_text(TAG_CONTENT, encoding="utf-8")
    if not marked(ROOT) or ROOT.stat().st_uid != os.getuid():
        raise ManagementError("Install location belongs to another application.", "安装位置已有其他内容，已保留现有文件。")


def checked_plist():
    if PLIST.is_symlink():
        raise ManagementError("Refusing to replace a linked launch configuration.", "同名启动配置是链接，已保留现有配置。")
    if not PLIST.exists():
        return None
    try:
        raw = PLIST.read_bytes()
        conf = plistlib.loads(raw)
    except (OSError, ValueError, plistlib.InvalidFileException) as exc:
        raise ManagementError("Refusing to replace an unknown launch configuration.", "同名启动配置无法识别，已保留现有配置。") from exc
    args = conf.get("ProgramArguments", []) if isinstance(conf, dict) else []
    legacy = [str(APP / "watcher.py"), "--data-dir", str(DATA)]
    current = ["-m", "aram_mayhem_coach", "watch", "--data-dir", str(DATA)]
    tails = [current, current + ["--language", "en"], current + ["--language", "zh"]]
    owned = isinstance(args, list) and (args[1:] == legacy or (
        args[1:] in tails and conf.get("WorkingDirectory") == str(APP / "src")))
    if (not isinstance(conf, dict) or conf.get("Label") != LABEL or not owned or
            PLIST.stat().st_uid != os.getuid()):
        raise ManagementError("A launch configuration with this name belongs to another program.", "同名启动配置属于其他程序，已保留现有配置。")
    return raw


def launchctl(*args, check=True):
    proc = subprocess.run(["/bin/launchctl", *args], capture_output=True)
    if check and proc.returncode:
        raise ManagementError(f"launchctl {args[0]} failed (status {proc.returncode}).",
                              f"launchctl {args[0]} 未完成（状态 {proc.returncode}）。")
    return proc


def registered(config):
    proc = launchctl("print", JOB, check=False)
    if proc.returncode:
        return False
    lines = [line.strip() for line in proc.stdout.decode(errors="replace").splitlines()]
    if config is None or "path = " + str(PLIST) not in lines:
        raise ManagementError("macOS already has another job with this name.", "macOS 已载入同名的其他服务，已保留该服务。")
    return True


def write_plist(raw):
    with tempfile.NamedTemporaryFile(dir=AGENTS, delete=False) as file:
        tmp = Path(file.name)
        try:
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, PLIST)
    finally:
        tmp.unlink(missing_ok=True)


def configuration():
    # Store the base interpreter so a temporary checkout virtualenv can be removed.
    interpreter = Path(getattr(sys, "_base_executable", sys.executable)).resolve()
    if PROJECT in interpreter.parents or not os.access(interpreter, os.X_OK):
        raise ManagementError("Use a Python installation outside this checkout.", "请使用项目目录以外安装的 Python。")
    args = [str(interpreter), "-m", "aram_mayhem_coach", "watch", "--data-dir", str(DATA)]
    return {
        "Label": LABEL,
        "ProgramArguments": args,
        "WorkingDirectory": str(APP / "src"),
        "ProcessType": "Background",
        "StartInterval": 60,
        "RunAtLoad": True,
        "Umask": 0o077,
    }


def say(language, english, chinese):
    print(chinese if (language or cli_language([])) == "zh" else english, flush=True)


def stage_bundle(stage):
    modules = sorted(PACKAGE.glob("*.py"))
    if not REQUIRED_MODULES.issubset({path.stem for path in modules}):
        raise ManagementError("Incomplete Python package.", "工具包缺少运行模块。")
    files = [PROJECT / "coach", *modules, *(PROJECT / "macos" / name for name in MAC_ENTRIES)]
    for path in files:
        if not path.is_file() or path.is_symlink():
            raise ManagementError(f"Missing or invalid package file: {path.name}", f"文件缺失或无效：{path.name}")
        destination = stage / path.relative_to(PROJECT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
    # Keep Finder aliases to the original installed Chinese entry points working.
    for name in MAC_ENTRIES:
        if not name.isascii():
            shortcut = stage / name
            shortcut.write_text('#!/bin/sh\nexec "$(dirname "$0")/macos/' + name + '" "$@"\n', encoding="utf-8")
            shortcut.chmod(0o755)


def preserve_files(old, stage, legacy=False):
    """Carry forward private exports, including JSON written beside the old collector."""
    for path in old.iterdir():
        if path.name in {TAG, "__pycache__"} or (legacy and path.name in LEGACY_FILES):
            continue
        dest = stage / path.name
        if dest.exists() or dest.is_symlink():
            if legacy:
                raise ManagementError(f"New program path conflicts with an existing file: {path.name}",
                                      f"新版程序与已有文件重名：{path.name}")
            if path.is_dir() and not path.is_symlink() and dest.is_dir():
                preserve_files(path, dest)
        elif path.is_symlink():
            dest.symlink_to(os.readlink(path))
        elif path.is_dir():
            shutil.copytree(path, dest, symlinks=True, copy_function=os.link)
        else:
            os.link(path, dest)


def keep_legacy_cli(stage):
    for name, command in (("collect_mayhem.py", "collect"), ("watcher.py", "watch"), ("manage.py", None)):
        if not (APP / name).is_file():
            continue
        args = "[%r] + sys.argv[1:]" % command if command else "sys.argv[1:]"
        (stage / name).write_text(
            '"""Compatibility entry point for an existing installation."""\n'
            'from pathlib import Path\nimport sys\n'
            'sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))\n'
            'from aram_mayhem_coach.__main__ import main\n'
            f'if __name__ == "__main__":\n    sys.exit(main({args}))\n', encoding="utf-8")


def install(language=None):
    old_plist = checked_plist()
    loaded = registered(old_plist)
    if (APP.exists() or APP.is_symlink()) and not marked(APP):
        raise ManagementError("App directory has an unknown owner.", "程序目录包含未知内容，已保留该目录。")
    if DATA.is_symlink() or (DATA.exists() and not DATA.is_dir()):
        raise ManagementError("Archive path is not a regular directory.", "档案目录不是普通文件夹，已保留现有内容。")
    DATA.mkdir(exist_ok=True, mode=0o700)
    AGENTS.mkdir(exist_ok=True, mode=0o700)
    new_config = configuration()
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".install-") as folder:
        stage = Path(folder) / "app"
        backup = Path(folder) / "previous-app"
        stage.mkdir(mode=0o700)
        stage_bundle(stage)
        if APP.is_dir():
            legacy = not (APP / "src/aram_mayhem_coach/manage.py").is_file()
            keep_legacy_cli(stage)
            preserve_files(APP, stage, legacy)
        (stage / TAG).write_text(TAG_CONTENT, encoding="utf-8")
        if loaded:
            launchctl("bootout", JOB)
        moved_new = wrote_config = bootstrapped = False
        try:
            if APP.exists():
                APP.rename(backup)
            stage.rename(APP)
            moved_new = True
            # Persist any language choice once; the scheduled process reads that setting.
            initialize = new_config["ProgramArguments"] + ["--offline", "--no-notify"]
            if language:
                initialize.extend(["--language", language])
            result = subprocess.run(initialize, cwd=new_config["WorkingDirectory"], capture_output=True)
            if result.returncode:
                raise ManagementError(f"Offline initialization failed ({result.returncode}).", f"离线初始化失败（{result.returncode}）。")
            write_plist(plistlib.dumps(new_config))
            wrote_config = True
            say(language, "On first connection, the coach binds to the account signed into this Mac’s League client.",
                "首次连接会绑定本机英雄联盟客户端当时登录的账号。")
            launchctl("enable", JOB)
            launchctl("bootstrap", DOMAIN, str(PLIST))
            bootstrapped = True
            saved = checked_plist()
            if not registered(saved) or plistlib.loads(saved) != new_config:
                raise ManagementError("macOS did not confirm the new job configuration.", "macOS 没有确认本次服务配置。")
        except BaseException:
            if bootstrapped:
                launchctl("bootout", JOB)
            if wrote_config:
                if old_plist is None:
                    PLIST.unlink(missing_ok=True)
                else:
                    write_plist(old_plist)
            if moved_new:
                APP.rename(stage)
            if backup.exists():
                backup.rename(APP)
            if loaded:
                launchctl("bootstrap", DOMAIN, str(PLIST))
            raise
    say(language, f"Installed {LABEL}. The coach checks every 60 seconds while you are signed in.",
        f"已安装 {LABEL}。登录 macOS 期间每 60 秒检查一次。")
    say(language, f"Local records: {DATA}", f"本机档案：{DATA}")


def stop(language=None):
    config = checked_plist()
    if registered(config):
        launchctl("bootout", JOB)
    if config is not None:
        PLIST.unlink()
    say(language, f"Stopped. Your reports remain in {DATA}.", f"已停用自动复盘，历史仍保存在 {DATA}。")


def manage(action, language):
    if sys.platform != "darwin":
        raise ManagementError("This command requires macOS.", "此命令需要 macOS。")
    if action == "open":
        report = DATA / "最新复盘.html"
        if report.is_file():
            subprocess.run(["/usr/bin/open", str(report)], check=True)
        elif not PLIST.is_file():
            say(language, "No review yet. Run ./coach install and sign in to the League client.",
                "尚无复盘。请先运行 ./coach install，再登录想要复盘的英雄联盟账号。")
        else:
            say(language, "No review yet. Sign in to the League lobby. Check again after a Mayhem match is available.",
                "尚无复盘。请在本机登录游戏大厅，读到海克斯大乱斗战绩后再打开。")
        return
    if action == "stop" and not ROOT.exists() and not PLIST.exists():
        say(language, "The background job is not installed.", "尚未安装自动复盘。")
        return
    ensure_root()
    fd = os.open(ROOT / ".management.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action == "install":
            install(language)
        else:
            stop(language)


def main(action, argv=None):
    ui = cli_language(argv)
    descriptions = {
        "install": "Install or upgrade the macOS job. / 安装或更新 macOS 后台任务。",
        "stop": "Stop the macOS job and keep your reports. / 停用后台任务并保留历史。",
        "open": "Open the latest local review. / 打开本机最新复盘。",
    }
    parser = argparse.ArgumentParser(prog=f"coach {action}", description=descriptions[action].split(" / ")[int(ui == "zh")])
    parser.add_argument("--language", "--lang", choices=("en", "zh"),
                        help=("提示语言，安装时也设置报告语言" if ui == "zh" else
                              "Message language (install also sets the report language)"))
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        manage(action, args.language)
    except (ManagementError, OSError, subprocess.CalledProcessError) as err:
        reason = err.chinese if ui == "zh" and isinstance(err, ManagementError) else str(err)
        print(("操作未完成。" if ui == "zh" else "Could not complete. ") + reason, file=sys.stderr)
        return 1
    return 0
