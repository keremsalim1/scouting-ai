"""One player's xG analysis as text plus a shot map, or a whole-season audit.

    make xg PLAYER="Erling Haaland"
    make xg PLAYER="Rodrigo" COMP=esp
    make xg-audit

Name resolution is day 13's `resolve_player`, reused for the same reason
`scripts/report.py` reuses it: an ambiguous name comes back with the
candidate list instead of being resolved to the highest-minutes row.

`--audit` is where day 15's first acceptance criterion is measured. It runs
the simulation for every player-season with at least one non-penalty shot
and reports how many converge inside ±1% - over the whole population rather
than for a chosen striker, because the hard cases are the players with
almost no shots and a hand-picked example would never include one.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import matplotlib

# Forced at the process entry point, not in the library: a module that picks
# a backend on import decides for every caller, including the API.
matplotlib.use("Agg")

from football_ai.agents.tools import ToolContext, ToolError, resolve_player
from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT, connect, readonly_dsn
from football_ai.naming import normalize_season
from football_ai.scouting.shotmap import plot_shotmap
from football_ai.scouting.xg import PlayerNotFoundError, XgAnalysis, xg_analysis

OUT_DIR = REPO_ROOT / "reports" / "xg"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("player", nargs="*", help="player name or numeric player_id")
    parser.add_argument("--comp", default="", help="eng | esp | ita, only to disambiguate")
    parser.add_argument("--season", default="2025/26")
    parser.add_argument("--out", default=None, help="shot map path; default reports/xg/")
    parser.add_argument("--no-chart", action="store_true", help="skip the shot map")
    parser.add_argument(
        "--audit",
        action="store_true",
        help="run every player-season and report simulation convergence",
    )
    return parser.parse_args()


def _slug(text: str) -> str:
    keep = [c if c.isalnum() else "-" for c in text.lower()]
    return "".join(keep).strip("-").replace("--", "-")


def _render(analysis: XgAnalysis) -> str:
    totals = analysis.totals
    lines = [
        f"{analysis.player} — {analysis.teams} · {analysis.comp_name} {analysis.season_label}",
        f"{analysis.position_group} · {analysis.minutes_played} dakika · {analysis.matches} maç",
        "",
        f"Şut (penaltı dışı)   {totals.non_penalty_shots}"
        f"   · penaltı {totals.penalty_shots}"
        f"   · isabetli {totals.shots_on_target}",
        f"npxG                 {totals.npxg:.2f}",
        "npxG/şut             "
        + (f"{totals.npxg_per_shot:.3f}" if totals.npxg_per_shot is not None else "—"),
        f"Penaltı dışı gol     {totals.non_penalty_goals}",
        f"G − xG               {totals.goals_minus_npxg:+.2f}",
    ]
    if totals.shots_without_xg:
        lines.append(f"xG'si olmayan şut    {totals.shots_without_xg}")
    if totals.own_goals_excluded:
        lines.append(f"Kendi kalesine (hariç) {totals.own_goals_excluded}")

    simulation = analysis.simulation
    lines += ["", "Simülasyon"]
    if simulation is None:
        lines.append(f"  yapılamadı: {analysis.simulation_unavailable_reason}")
    else:
        lines += [
            f"  {simulation.n_simulations:,} sezon tekrarı (gereken "
            f"{simulation.required_simulations:,}, seed {simulation.seed})",
            f"  ortalama {simulation.mean_goals:.3f} gol · xG toplamı "
            f"{simulation.xg_total:.3f} · sapma %{simulation.pct_error:.3f}"
            f" ({'±%1 içinde' if simulation.within_tolerance else 'HEDEF DIŞI'})",
            f"  dağılım: %5 {simulation.p05:.0f} · medyan {simulation.p50:.0f} · "
            f"%95 {simulation.p95:.0f} (sd {simulation.sd_goals:.2f})",
            f"  gerçek {simulation.actual_goals} gol · "
            f"P(≥ {simulation.actual_goals}) = {simulation.prob_at_least_actual:.1%}",
        ]
        if not simulation.converged:
            lines.append("  UYARI: koşu bütçesi ±%1 hedefine yetmedi")

    reconciliation = analysis.reconciliation
    lines += [
        "",
        "Mutabakat (şut olayları ↔ sezon toplamları): "
        + ("tutuyor" if reconciliation.agrees else "TUTMUYOR"),
    ]
    if reconciliation.note:
        lines.append(f"  {reconciliation.note}")
    lines += ["", "Sınırlamalar"]
    lines += [f"  - {item}" for item in analysis.limitations]
    lines += ["", f"Veri: {analysis.data_attribution}"]
    return "\n".join(lines)


def _audit(conn, season: str) -> int:
    """Measure the acceptance criterion over every player-season."""
    with conn.cursor() as cur:
        cur.execute(
            "select distinct s.player_id, s.comp from football.shots s "
            "where s.season = %s and not coalesce(s.is_own_goal, false) "
            "order by 1, 2",
            (season,),
        )
        targets = cur.fetchall()

    started = time.perf_counter()
    simulated = skipped = converged = within = 0
    disagreements: list[str] = []
    worst: tuple[float, str] | None = None
    for player_id, comp in targets:
        try:
            analysis = xg_analysis(conn, player_id, comp, season)
        except PlayerNotFoundError:
            # A shot without a player_season row would be an ETL defect; it
            # is counted rather than crashing the audit.
            disagreements.append(f"player {player_id} ({comp}) has shots but no season row")
            continue
        if not analysis.reconciliation.agrees:
            disagreements.append(f"{analysis.player}: {analysis.reconciliation.model_dump()}")
        simulation = analysis.simulation
        if simulation is None:
            skipped += 1
            continue
        simulated += 1
        converged += simulation.converged
        within += simulation.within_tolerance
        if worst is None or simulation.pct_error > worst[0]:
            worst = (simulation.pct_error, analysis.player)

    elapsed = time.perf_counter() - started
    print(f"Oyuncu-sezon (şutu olan): {len(targets)}")
    print(f"Simüle edilen            : {simulated}   (atlanan: {skipped})")
    print(f"±%1 içinde               : {within}/{simulated}")
    print(f"Koşu bütçesiyle yakınsadı: {converged}/{simulated}")
    if worst:
        print(f"En kötü sapma            : %{worst[0]:.3f} ({worst[1]})")
    print(f"Mutabakat tutmayan       : {len(disagreements)}")
    for line in disagreements[:10]:
        print(f"  - {line}")
    print(f"Süre                     : {elapsed:.1f} sn")
    return 0 if within == simulated and not disagreements else 1


def main() -> int:
    force_utf8()
    args = _parse_args()
    season = normalize_season(args.season)
    conn = connect(readonly_dsn(), autocommit=True)
    try:
        if args.audit:
            return _audit(conn, season)
        if not args.player:
            print("a player name is required (or use --audit)", file=sys.stderr)
            return 2

        ctx = ToolContext(read_conn=conn, season=season)
        try:
            row = resolve_player(ctx, " ".join(args.player), args.comp)
            analysis = xg_analysis(conn, row["player_id"], row["comp"], season)
        except (ToolError, PlayerNotFoundError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
    finally:
        conn.close()

    print(_render(analysis))

    if not args.no_chart:
        path = (
            Path(args.out)
            if args.out
            else OUT_DIR / f"{_slug(analysis.player)}-{analysis.comp}-{analysis.season}.png"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        plot_shotmap(analysis).savefig(path, dpi=140, bbox_inches="tight")
        print(f"\nŞut haritası: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
