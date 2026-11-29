#!/bin/zsh
set -u
bundle_dir=${0:A:h}
for interpreter in "${commands[python3]:-}" /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  [[ "$interpreter" = /* && -x "$interpreter" ]] || continue
  if "$interpreter" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
    exec "$interpreter" "$bundle_dir/manage.py" "$@"
  fi
done
print -u2 '需要可运行的 Python 3.9 或更高版本。请安装后重新打开此入口。'
exit 1
