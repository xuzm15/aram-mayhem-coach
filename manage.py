"""Install or stop this user's local macOS review job."""

import fcntl
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile


LABEL = "local.aram-mayhem-coach.watch"
PACKAGE = Path(__file__).absolute().parent
ROOT = Path.home() / "Library/Application Support/aram-mayhem-coach"
AGENTS = Path.home() / "Library/LaunchAgents"
PLIST = AGENTS / (LABEL + ".plist")
APP = ROOT / "app"
DATA = ROOT / "data"
DOMAIN = "gui/" + str(os.getuid())
JOB = DOMAIN + "/" + LABEL
TAG = ".aram-mayhem-coach-owner"
TAG_CONTENT = LABEL + "\n"
FILES = ("watcher.py", "coach.py", "collect_mayhem.py", "gear_context.py",
         "manage.py", "entry.zsh", "安装.command", "停用.command", "打开最新复盘.command")


class ManagementError(Exception):
    pass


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
        raise ManagementError("安装位置已有其他内容，已保留现有文件。")


def checked_plist():
    if PLIST.is_symlink():
        raise ManagementError("同名启动配置是链接，已保留现有配置。")
    if not PLIST.exists():
        return None
    try:
        raw = PLIST.read_bytes()
        conf = plistlib.loads(raw)
    except (OSError, ValueError, plistlib.InvalidFileException) as exc:
        raise ManagementError("同名启动配置无法识别，已保留现有配置。") from exc
    args = conf.get("ProgramArguments", []) if isinstance(conf, dict) else []
    if (not isinstance(conf, dict) or conf.get("Label") != LABEL or
            not isinstance(args, list) or args[1:] != [str(APP / "watcher.py"), "--data-dir", str(DATA)] or
            PLIST.stat().st_uid != os.getuid()):
        raise ManagementError("同名启动配置属于其他程序，已保留现有配置。")
    return raw


def launchctl(*args, check=True):
    proc = subprocess.run(["/bin/launchctl", *args], capture_output=True)
    if check and proc.returncode:
        raise ManagementError(f"macOS 未完成 launchctl {args[0]}（状态 {proc.returncode}）。")
    return proc


def registered(config):
    proc = launchctl("print", JOB, check=False)
    if proc.returncode:
        return False
    lines = [line.strip() for line in proc.stdout.decode(errors="replace").splitlines()]
    if config is None or "path = " + str(PLIST) not in lines:
        raise ManagementError("macOS 已载入同名的其他服务，已保留该服务。")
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
    return {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(APP / "watcher.py"), "--data-dir", str(DATA)],
        "WorkingDirectory": str(APP),
        "ProcessType": "Background",
        "StartInterval": 60,
        "RunAtLoad": True,
        "Umask": 0o077,
    }


def install():
    old_plist = checked_plist()
    loaded = registered(old_plist)
    if (APP.exists() or APP.is_symlink()) and not marked(APP):
        raise ManagementError("程序目录包含未知内容，已保留该目录。")
    if DATA.is_symlink() or (DATA.exists() and not DATA.is_dir()):
        raise ManagementError("档案目录不是普通文件夹，已保留现有内容。")
    for name in FILES:
        if not (PACKAGE / name).is_file():
            raise ManagementError(f"安装包缺少 {name}，请从完整工具包运行安装。")
    DATA.mkdir(exist_ok=True, mode=0o700)
    AGENTS.mkdir(exist_ok=True, mode=0o700)
    new_config = configuration()
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".install-") as folder:
        stage = Path(folder) / "app"
        backup = Path(folder) / "previous-app"
        stage.mkdir(mode=0o700)
        for name in FILES:
            shutil.copy2(PACKAGE / name, stage / name)
        (stage / TAG).write_text(TAG_CONTENT, encoding="utf-8")
        if loaded:
            launchctl("bootout", JOB)
        moved_new = wrote_config = bootstrapped = False
        try:
            if APP.exists():
                APP.rename(backup)
            stage.rename(APP)
            moved_new = True
            write_plist(plistlib.dumps(new_config))
            wrote_config = True
            print("首次连接会绑定本机英雄联盟客户端当时登录的账号，并在本机保存该账号的复盘。", flush=True)
            launchctl("enable", JOB)
            launchctl("bootstrap", DOMAIN, str(PLIST))
            bootstrapped = True
            saved = checked_plist()
            if not registered(saved) or plistlib.loads(saved) != new_config:
                raise ManagementError("macOS 没有确认本次服务配置。")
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
    print(f"已安装并确认服务 {LABEL}。登录后每 {new_config['StartInterval']} 秒检查一次。")
    print(f"运行程序：{APP / 'watcher.py'}\n数据文件夹：{DATA}")


def stop():
    config = checked_plist()
    if registered(config):
        launchctl("bootout", JOB)
    if config is not None:
        PLIST.unlink()
    print(f"已停用自动复盘，历史仍保存在 {DATA}。")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("install", "stop", "open"):
        raise ManagementError("请使用安装、停用或打开最新复盘入口。")
    action = sys.argv[1]
    if action == "open":
        report = DATA / "最新复盘.html"
        if not report.is_file():
            if not PLIST.is_file():
                print("尚无复盘。请双击「安装.command」启用自动采集，再登录想要复盘的英雄联盟账号。")
            else:
                print("尚无复盘。请在本机英雄联盟客户端登录想要复盘的账号，并打开游戏大厅。")
                print("工具每 60 秒检查一次。读到绑定账号的首场海克斯大乱斗后，请再次打开此入口。")
            return
        subprocess.run(["/usr/bin/open", str(report)], check=True)
        return
    if action == "stop" and not ROOT.exists() and not PLIST.exists():
        print("尚未安装自动复盘。")
        return
    ensure_root()
    lock_path = ROOT / ".management.lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action == "install":
            install()
        else:
            stop()


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (ManagementError, OSError, subprocess.CalledProcessError) as err:
        print(f"操作未完成。{err}", file=sys.stderr)
        sys.exit(1)
