"""What composition hands a type's descriptor factory (COACHING_PLATFORM_RFC §4.1, §5.5.1): the text of the type
package's data files, as the host's package loader read them, and the host's YAML loader. Pure: the factory reads no
file and imports no YAML library; it parses these with its own code and the kernel's parsers, and raises `ValueError`
(or a subclass) on data that does not parse, which refuses startup.

Public interface:
    TypeData(coaching, packs, load)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping


@dataclass(frozen=True)
class TypeData:
    coaching: Mapping[str, str]          # `coaching/`: relative path -> text
    packs: Mapping[str, str]             # `packs/`: relative path (`<code>/<file>`) -> text
    load: Callable[[str, str], Any]      # (text, where) -> the parsed YAML
