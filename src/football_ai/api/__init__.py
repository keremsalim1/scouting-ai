"""HTTP surface over the day 4-11 engine.

The API adds no analysis of its own. Every number it returns comes from a
tool that was measured before it got an endpoint: `player_profile` (day 7),
`similar_players` (day 8), `methodology_search` (day 10) and the guarded
text-to-SQL path (day 5). What the API owns is the privilege boundary, the
error mapping and the lifetime of the two embedding models.
"""

from __future__ import annotations

from football_ai.api.app import create_app

__all__ = ["create_app"]
