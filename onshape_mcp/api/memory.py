"""What Onshape already answered, kept on this computer so that it is not paid for twice.

A version or a microversion never changes, so its answers are always good. The answers of a
workspace serve only inside `remembering`, which the reading tools use, and only until this
plugin changes that document. What a person changes by hand is not seen here: each use says
when the answer was read, and `fresh` reads again.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, List, Literal, Optional
from ..lang import say

MEMORY_DIR = Path.home() / ".jarvis-onshape-mcp" / "memory"
_PLACE = re.compile(r"/([\w-]+)/d/([\w-]+)/([wvm])/([\w-]+)(?:/e/([\w-]+))?(?=/|$)")


class NotRemembered(RuntimeError):
    """This answer is not on this computer, and the caller asked for no calls."""


@dataclass
class Recall:
    """How one tool uses the memory. `mode`: read it, skip it (fresh), or use nothing else (only)."""

    mode: Literal["read", "fresh", "only"] = "read"
    dates: List[str] = field(default_factory=list)


_recall: ContextVar[Optional[Recall]] = ContextVar("onshape_recall", default=None)


@contextmanager
def remembering(mode: Literal["read", "fresh", "only"] = "read") -> Iterator[Recall]:
    token = _recall.set(recall := Recall(mode))
    try:
        yield recall
    finally:
        _recall.reset(token)


def _file(path: str, params: Any, body: Any) -> Optional[Path]:
    place = _PLACE.search(path)
    if not place:
        return None
    kind, document, wvm, where, element = place.groups()
    key = hashlib.sha256(json.dumps([path, params, body], sort_keys=True, default=str).encode()).hexdigest()[:24]
    folder = "w" if wvm == "w" else "fixed"
    return MEMORY_DIR / document / folder / f"{kind}.{element or 'document'}.{key}.json.gz"


def recall(path: str, params: Any = None, body: Any = None) -> Any:
    """The answer of an earlier request, or None."""
    scope, file = _recall.get(), _file(path, params, body)
    if file and (file.parent.name == "fixed" or scope and scope.mode != "fresh"):
        try:
            saved = json.loads(gzip.decompress(file.read_bytes()))
            if scope and file.parent.name == "w":
                scope.dates.append(saved["read"])
            return saved["answer"]
        except (OSError, ValueError, KeyError, EOFError):
            pass
    if scope and scope.mode == "only":
        raise NotRemembered(f"not on this computer yet: {path}")
    return None


def remember(answer: Any, path: str, params: Any = None, body: Any = None) -> None:
    file = _file(path, params, body)
    if file is None or not isinstance(answer, (dict, list)):
        return
    try:
        text = json.dumps({"read": datetime.now().isoformat(timespec="minutes"), "path": path, "answer": answer})
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(gzip.compress(text.encode(), 5))
    except (OSError, TypeError, ValueError):
        pass  # the memory must never break a call


def forget(path: str) -> None:
    """A write to `path` makes old answers wrong: a Part Studio also changes every assembly that shows it."""
    place = _PLACE.search(path)
    if not place:
        return
    kind, document, _, _, element = place.groups()
    only_assemblies = kind == "assemblies" and element
    for file in (MEMORY_DIR / document / "w").glob("*.gz"):
        if not only_assemblies or file.name.startswith("assemblies.") or f".{element}." in file.name:
            file.unlink(missing_ok=True)


def memory_note(dates: List[str]) -> str:
    """What a tool says when part of its answer did not come from Onshape now."""
    when = min(dates).replace("T", " ")
    return say(f"Read from the memory of the plugin, without a call: data of {when}. If someone changed the CAD by hand after that, "
               "repeat with `fresh: true`.",
               f"Lido da memória do plugin, sem gastar chamada: dados de {when}. Se alguém mudou o CAD à mão depois disso, "
               "repita com `fresh: true`.")
