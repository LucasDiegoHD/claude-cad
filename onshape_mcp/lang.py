"""Language of the messages, drawings and feature names: English, or Portuguese."""

import ctypes
import locale
import os
import sys


def _portuguese() -> bool:
    """ONSHAPE_LANGUAGE wins (en or pt), then the option of the plugin, then the language of the computer."""
    for key in ("ONSHAPE_LANGUAGE", "ONSHAPE_LANGUAGE_OPTION"):
        chosen = os.environ.get(key, "").strip().lower()[:2]
        if chosen in ("en", "pt"):
            return chosen == "pt"
    if sys.platform == "win32":
        system = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage())
    else:
        system = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG")
    return (system or "").lower().startswith("pt")


PORTUGUESE = _portuguese()


def say(en: str, pt: str) -> str:
    """The text in the language of the person. Both are written side by side, so that neither is forgotten."""
    return pt if PORTUGUESE else en
