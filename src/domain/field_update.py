"""A field-level compare-and-set write (CONFIG_OVERRIDE_HIERARCHY_RFC §4.3): per dotted path of one stored document, the
value the writer expects to find and the value to write, or `UNSET` to remove the field (the key inherits again).

The expected side reads an absent field and a stored null alike as `None`: every inheritable setting treats both as
"not set", so a writer that saw nothing at a path expects `None` there.
"""
from typing import Any, Mapping, Optional, Tuple


class Unset:
    """The marker of a removed field; one instance, `UNSET`."""
    _instance: Optional["Unset"] = None

    def __new__(cls) -> "Unset":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "UNSET"

    def __bool__(self) -> bool:
        return False


UNSET = Unset()

# path -> (expected stored value, None = absent or null; the new value, or UNSET to remove the field)
FieldUpdates = Mapping[str, Tuple[Any, Any]]


def stored_at(data: Mapping[str, Any], path: str) -> Any:
    """The stored value at a dotted path of a document's data; None when any segment is absent."""
    value: Any = data
    for key in path.split("."):
        if not isinstance(value, Mapping) or key not in value:
            return None
        value = value[key]
    return value


def expectations_hold(data: Mapping[str, Any], updates: FieldUpdates) -> bool:
    """Whether every path of `updates` stores its expected value in `data`."""
    return all(stored_at(data, path) == expected for path, (expected, _new) in updates.items())
