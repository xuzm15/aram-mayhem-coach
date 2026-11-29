"""Local language selection. No network translation or account information is used."""
from contextlib import contextmanager
from contextvars import ContextVar
import locale
import os
import sys

from .messages_zh import MESSAGES

# Retain the original Chinese API default. CLI entry points follow their saved or system language.
_language = ContextVar("review_language", default="zh")


def get_language():
    return _language.get()


def set_language(language):
    if language not in ("en", "zh"):
        raise ValueError("Expected language 'en' or 'zh'.")
    return _language.set(language)


@contextmanager
def use_language(language):
    token = set_language(language)
    try:
        yield
    finally:
        _language.reset(token)


def cli_language(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    for i, arg in enumerate(args):
        if arg in ("--language", "--lang") and i + 1 < len(args) and args[i + 1] in ("en", "zh"):
            return args[i + 1]
        if arg.startswith(("--language=", "--lang=")) and arg.split("=", 1)[1] in ("en", "zh"):
            return arg.split("=", 1)[1]
    preferred = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or
                 os.environ.get("LANG") or locale.getlocale()[0] or "en")
    return "zh" if preferred.lower().startswith("zh") else "en"


def t(message, *values):
    template = MESSAGES.get(message, message) if get_language() == "zh" else message
    return template.format(*values) if values else template
