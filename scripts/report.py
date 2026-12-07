"""Write one scouting report to reports/ as markdown.

    make report PLAYER="Rodri"
    make report PLAYER="Rodri" COMP=eng NARRATIVE=1

Name resolution is day 13's `resolve_player`, reused rather than reimplemented:
it refuses an ambiguous name with the candidate list instead of picking the
highest-minutes row, and a report filed under the wrong player with the right
name is the failure no later check catches.

The commentary is opt-in. The evidence report is a database read - free,
deterministic, and the artefact the acceptance criteria are about; the
commentary is one provider call. With `--narrative`, a failure to produce
usable prose exits non-zero rather than quietly writing the evidence half,
because it was asked for explicitly here.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from football_ai.agents.tools import ToolContext, ToolError, resolve_player
from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT, connect, readonly_dsn
from football_ai.naming import normalize_season
from football_ai.scouting.narrative import NarrativeUnavailable, write_narrative
from football_ai.scouting.profile import PlayerNotFoundError
from football_ai.scouting.render import render_markdown
from football_ai.scouting.report import scouting_report
from football_ai.sql_agent.generate import QuotaExhausted

OUT_DIR = REPO_ROOT / "reports" / "scouting"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("player", nargs="+", help="player name or numeric player_id")
    parser.add_argument("--comp", default="", help="eng | esp | ita, only to disambiguate")
    parser.add_argument("--season", default="2025/26")
    parser.add_argument("--n-similar", type=int, default=5)
    parser.add_argument(
        "--narrative",
        action="store_true",
        help="add the model-written commentary (one LLM call)",
    )
    parser.add_argument("--out", default=None, help="output path; default reports/scouting/")
    return parser.parse_args()


def main() -> int:
    force_utf8()
    args = _parse_args()
    season = normalize_season(args.season)
    conn = connect(readonly_dsn(), autocommit=True)
    try:
        ctx = ToolContext(read_conn=conn, season=season)
        try:
            row = resolve_player(ctx, " ".join(args.player), args.comp)
        except ToolError as exc:
            print(f"name not resolved: {exc}")
            return 2

        try:
            report = scouting_report(
                conn,
                row["player_id"],
                row["comp"],
                row["season"],
                n_similar=args.n_similar,
            )
        except PlayerNotFoundError as exc:
            print(f"no report: {exc}")
            return 2

        if args.narrative:
            try:
                report = write_narrative(report)
            except QuotaExhausted as exc:
                print(f"daily quota exhausted: {exc}")
                return 2
            except NarrativeUnavailable as exc:
                print(f"narrative failed: {exc}")
                return 1
    finally:
        conn.close()

    markdown = render_markdown(report)
    path = (
        Path(args.out)
        if args.out
        else OUT_DIR / f"{report.player_id}_{report.comp}_{report.season}.md"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")

    print(f"{report.player} ({report.teams}, {report.comp_name} {report.season_label})")
    print(
        f"  {report.minutes_played} minutes, {report.matches} matches, "
        f"threshold {report.min_minutes_threshold} -> "
        f"{'ranked' if report.qualified else 'UNRANKED (sample warning)'}"
    )
    print(f"  {len(report.metrics)} metrics, {len(report.similarity.profiles)} similar profiles")
    if report.similarity.unavailable_reason:
        print(f"  similarity: {report.similarity.unavailable_reason}")
    if not report.xg.applicable:
        print(f"  xG: {report.xg.reason}")
    degraded = [check.metric for check in report.coverage.checks if check.status != "pass"]
    if degraded:
        print(f"  degraded data checks: {', '.join(degraded)}")
    print(f"  -> {path.relative_to(REPO_ROOT)}")

    if report.narrative_unsupported_numbers:
        # Non-zero exit: this is the project's one disqualifying failure, and
        # a script that treats the file as written would hide it.
        print(
            "  NUMERIC AUDIT FAILED - numbers in the prose with no tool behind them: "
            + ", ".join(report.narrative_unsupported_numbers)
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
