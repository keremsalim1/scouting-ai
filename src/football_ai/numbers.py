"""Reading numbers out of prose, and deciding whether evidence supports them.

Day 14 wrote this logic inside the scouting report to audit a narrative
against the report's own evidence fields. Day 16 needs exactly the same
reading to audit an agent's answer against what its tools returned, so it
lives here rather than being imported from `scouting.report` (the agent
importing a report module to parse a string is a dependency that says
something untrue about the code) and rather than being copied (a second copy
is a copy that will drift - day 13's `naming.py` lesson).

Two conventions are read at once on purpose. Turkish writes 0,55 and English
writes 0.55, and a model answering a Turkish question about English-keyed
metrics mixes both in one paragraph. Guessing per token would make the audit
depend on the locale of the prose.
"""

from __future__ import annotations

import re

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def number_tokens(text: str) -> list[str]:
    """Every numeric token in the text, in order, duplicates kept."""
    return NUMBER.findall(text)


def interpretations(token: str) -> list[float]:
    """Every plausible reading of a numeric token.

    Each token is read every way that parses and a match on any reading
    counts as supported. The failure mode this accepts (a number that happens
    to match under the wrong convention) is far rarer than the one it avoids
    (flagging every correctly quoted decimal).
    """
    candidates: set[float] = set()
    plain = token.replace(",", "").replace(".", "")
    if plain.isdigit():
        candidates.add(float(plain))
    for separator in (",", "."):
        if separator in token:
            head, _, tail = token.rpartition(separator)
            head = head.replace(",", "").replace(".", "")
            if head.isdigit() and tail.isdigit():
                candidates.add(float(f"{head}.{tail}"))
    return sorted(candidates)


def decimals(token: str) -> int:
    """How many decimal places the prose chose to write."""
    for separator in (",", "."):
        if separator in token:
            tail = token.rpartition(separator)[2]
            if tail.isdigit():
                return len(tail)
    return 0


def _truncate(value: float, places: int) -> float:
    factor = 10**places
    return int(value * factor) / factor if value >= 0 else -(int(-value * factor) / factor)


def supports(token: str, allowed: set[float]) -> bool:
    """Does any allowed value support this token under any reading?

    Shortening is allowed in the direction the prose chose: 0.55 supports
    "0,55" and "0,6" and "1", because a text that shortens a number it was
    given has still not invented one.

    **Both rounding and truncation count**, and the second one was added after
    it produced a false flag on a real answer: the profile tool returned
    `shot_accuracy_pct = 28.235294...` and the agent wrote "28.23%", which
    rounds to 28.24 and so failed a rounding-only check. Dropping digits is
    not inventing a number, and a rule that accepts 0.6 for 0.55 while
    rejecting 28.23 for 28.2352 is policing arithmetic style. The window this
    widens is one unit in the last written place.

    Nothing else is allowed: there is no exemption for small integers, so
    "5 gol" is unsupported unless five is in evidence.
    """
    places = decimals(token)
    readings = interpretations(token)
    return any(
        round(value, places) == reading or _truncate(value, places) == reading
        for reading in readings
        for value in allowed
    )


def unsupported_tokens(text: str, allowed: set[float]) -> list[str]:
    """Numeric tokens in the text that no allowed value supports, deduplicated."""
    unsupported: list[str] = []
    for token in number_tokens(text):
        if supports(token, allowed) or token in unsupported:
            continue
        unsupported.append(token)
    return unsupported
