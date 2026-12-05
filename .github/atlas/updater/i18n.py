# SPDX-License-Identifier: GPL-2.0-or-later
"""Spanish / English texts for the Hunter's Atlas updater.

The language follows Windows, or the session's locale on Linux (Spanish -> Spanish,
anything else -> English).
``--lang es|en`` or the HUNTERS_ATLAS_LANG environment variable override it.
Every text is written in place as ``tr("español", "English")``.
"""
from __future__ import annotations

import ctypes
import os

LANGS = ("es", "en")


def _windows_language() -> str:
    try:
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    except (AttributeError, OSError):
        return "en"
    return "es" if (lang_id & 0x3FF) == 0x0A else "en"  # LANG_SPANISH


def _posix_language() -> str:
    for name in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        value = os.environ.get(name, "")
        if value:
            return "es" if value.lower().startswith("es") else "en"
    return "en"


def _initial() -> str:
    forced = os.environ.get("HUNTERS_ATLAS_LANG", "").strip().lower()[:2]
    if forced in LANGS:
        return forced
    return _windows_language() if os.name == "nt" else _posix_language()


LANG = _initial()


def set_language(lang: str | None) -> None:
    global LANG
    if lang and lang.lower()[:2] in LANGS:
        LANG = lang.lower()[:2]


def tr(es: str, en: str) -> str:
    return es if LANG == "es" else en
