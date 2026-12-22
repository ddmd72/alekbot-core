"""Extension point 5, `views` (COACHING_PLATFORM_RFC §5.5.5, §5.3.3, §5.3.4; kernel concept §8.5). Pure.

Page renderers under `client/`, the summary's type sections with their byte budgets (the kernel cuts a section that
exceeds its budget and says so), `page_by` (the typed field gate pages are split by), the client artefacts (files they
keep), and feeds: named renders a host consumer pulls through hook 6.

This module holds the frozen shapes of one extension point, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional, Tuple

from ..facts import Facts


@dataclass(frozen=True)
class Page:
    name: str                                   # under `client/`; a folder ends with `/`
    render: Callable[[Facts], str]


@dataclass(frozen=True)
class SummarySection:
    id: str
    budget: int                                 # bytes
    render: Callable[[Facts, str], str]         # (facts, run kind)


@dataclass(frozen=True)
class FeedRender:
    name: str
    render: Callable[[Facts], str]


@dataclass(frozen=True)
class Views:
    pages: Tuple[Page, ...] = ()
    sections: Tuple[SummarySection, ...] = ()
    page_by: Optional[str] = None
    artefacts: Tuple[str, ...] = ()
    feeds: Tuple[FeedRender, ...] = ()
