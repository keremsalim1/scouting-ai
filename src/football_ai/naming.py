"""The one place display names become stored codes.

The data stores `comp` as `eng` / `esp` / `ita` and `season` as `2526`, while
every human writes "Premier League" and "2025/26" (CLAUDE.md). Day 5 already
pays for this: the schema prompt has to list the real values because
`where comp = 'Premier League'` returns an empty result rather than an error,
and a silent empty result is worse than a failure.

So the translation happens exactly once, at the boundary where a human name
arrives, and it fails loudly. The alternative - letting each endpoint accept
whatever arrives - is the silent-empty-answer bug with a URL in front of it:
`/players/1/profile?comp=Premier%20League` would 404 a player who exists.

It sits at package root rather than under `api/` because it has two such
boundaries, not one: HTTP (day 12) and the agent's tool layer (day 13), which
resolves "Rodri, La Liga" against the stored codes. Moving it was forced by
the import cycle that appeared when the agent reached for it - `api/__init__`
imports the app, the app imports the agent, the agent needed this. No
compatibility alias was left behind under `api/`: a second import path is the
copy that drifts.
"""

from __future__ import annotations

import re

# Both directions of the same table, so there is no second list to drift.
COMP_NAMES: dict[str, str] = {
    "eng": "Premier League",
    "esp": "La Liga",
    "ita": "Serie A",
}

_COMP_ALIASES: dict[str, str] = {
    **{code: code for code in COMP_NAMES},
    **{name.casefold(): code for code, name in COMP_NAMES.items()},
    # The abbreviations people actually type.
    "pl": "eng",
    "epl": "eng",
    "laliga": "esp",
    "seriea": "ita",
}


# Every shape that unambiguously names one season. Each captures the start
# and end year so the consecutiveness check can run on both halves.
_SEASON_PATTERNS = [
    re.compile(r"(\d{2})(\d{2})"),  # 2526
    re.compile(r"(\d{4})[/\-_](\d{2})"),  # 2025/26
    re.compile(r"(\d{4})[/\-_](\d{4})"),  # 2025/2026
    re.compile(r"(\d{4})(\d{2})"),  # 202526
    re.compile(r"(\d{4})(\d{4})"),  # 20252026
]


class UnknownCompetitionError(ValueError):
    pass


class UnknownSeasonError(ValueError):
    pass


def normalize_comp(value: str) -> str:
    """`"Premier League"`, `"premier league"`, `"PL"`, `"eng"` -> `"eng"`."""
    key = value.strip().casefold()
    code = _COMP_ALIASES.get(key) or _COMP_ALIASES.get(key.replace(" ", ""))
    if code is None:
        msg = (
            f"unknown competition {value!r}; expected one of "
            f"{sorted(COMP_NAMES)} or {sorted(COMP_NAMES.values())}"
        )
        raise UnknownCompetitionError(msg)
    return code


def normalize_season(value: str) -> str:
    """`"2025/26"`, `"2025-26"`, `"2526"` -> `"2526"`.

    The accepted shapes are listed as patterns rather than derived by
    stripping separators, and the two years must be consecutive. Both rules
    came out of a test: stripping separators turned `"25/26/27"` into a valid
    season, and a bare four-digit check accepted `"2025"` - which could mean
    either half of a season boundary, so guessing one would invent a fact
    about which data the answer describes.
    """
    raw = value.strip()
    for pattern in _SEASON_PATTERNS:
        match = pattern.fullmatch(raw)
        if match is None:
            continue
        start, end = match.group(1), match.group(2)
        if (int(start) + 1) % 100 == int(end) % 100:
            return f"{start[-2:]}{end[-2:]}"
        break
    msg = f"unknown season {value!r}; expected '2025/26' or '2526' (consecutive years)"
    raise UnknownSeasonError(msg)


def comp_name(code: str) -> str:
    """Stored code to the name a report prints. Unknown codes pass through."""
    return COMP_NAMES.get(code, code)


def season_label(code: str) -> str:
    """`"2526"` -> `"2025/26"`. The inverse of normalize_season, for display."""
    if len(code) == 4 and code.isdigit():
        return f"20{code[:2]}/{code[2:]}"
    return code
