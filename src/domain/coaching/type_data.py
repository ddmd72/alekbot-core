"""What composition hands a type's descriptor factory (COACHING_PLATFORM_RFC §4.1, §5.5.1): the text of the type
package's data files, as the host's package loader read them, the type's packs and the host's YAML loader. Pure: the
factory reads no file and imports no YAML library; it parses these with its own code and the kernel's parsers, and raises
`ValueError` (or a subclass) on data that does not parse, which refuses startup.

`packs` has two forms. The bot runs on the packs it read from the store (`stored_pack.py`). The text of the package's
`packs/` folder is what the upload command proves a new pack in, and what tests build a type from
(decisions/coaching_packs_in_firestore.md).

Public interface:
    TypeData(coaching, packs, load)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Tuple, Union

from .stored_pack import StoredPack


@dataclass(frozen=True)
class TypeData:
    coaching: Mapping[str, str]          # `coaching/`: relative path -> text
    packs: Union[Mapping[str, str], Tuple[StoredPack, ...]]      # `packs/`: relative path (`<code>/<file>`) -> text; or stored
    load: Callable[[str, str], Any]      # (text, where) -> the parsed YAML
