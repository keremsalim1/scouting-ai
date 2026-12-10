"""Day 17: the numeric verifier's own arithmetic.

Two things are tested here and the second one matters more. The first is that
the formula parser reads every shape `config/metrics.yaml` actually uses -
and that it reads *the file*, so a new metric with a new shape fails here
rather than being silently skipped at measurement time. The second is that
the comparison population is keyed the way `player_season` is keyed: the
first implementation merged a league-switcher's two seasons into one entry
and the FW/eng group came out 51 instead of 48, which moved every percentile
in it while leaving the subject's own value correct. That is the shape of
benchmark bug this project keeps finding, so it gets a regression test.
"""

from __future__ import annotations

import pytest

from football_ai.evals.reports.verify import (
    Cell,
    FormulaError,
    PlayerTotals,
    _accumulate,
    formulas_for,
    midrank,
    parse_formula,
    rank,
    required_columns,
)
from football_ai.metrics import Metric
from football_ai.metrics import load as load_metrics


def totals(**values: float) -> dict[str, float]:
    return dict(values)


# --------------------------------------------------------------------------
# The parser reads the live file, not a copy of it
# --------------------------------------------------------------------------


def test_every_declared_formula_parses() -> None:
    config = load_metrics()
    parsed = formulas_for(config)
    assert set(parsed) == config.keys


def test_required_columns_include_minutes_and_touches() -> None:
    config = load_metrics()
    columns = required_columns(config)
    assert "minutes_played" in columns
    # touches is not in any formula; it is what the possession proxy needs.
    assert "touches" in columns
    assert "npxg" in columns


def test_unknown_shape_is_refused_rather_than_guessed() -> None:
    with pytest.raises(FormulaError, match="unrecognised formula"):
        parse_formula("Σ npxg ÷ Σ shots")


# --------------------------------------------------------------------------
# The four shapes
# --------------------------------------------------------------------------


def test_per90_divides_by_real_minutes() -> None:
    formula = parse_formula("Σ npxg / Σ minutes_played × 90")
    assert formula.evaluate(totals(npxg=10.0, minutes_played=1800.0)) == pytest.approx(0.5)


def test_per90_of_a_sum() -> None:
    formula = parse_formula("(Σ npxg + Σ xa) / Σ minutes_played × 90")
    value = formula.evaluate(totals(npxg=6.0, xa=4.0, minutes_played=900.0))
    assert value == pytest.approx(1.0)


def test_percentage_is_a_ratio_of_sums() -> None:
    formula = parse_formula("Σ passes_completed / Σ passes × 100")
    assert formula.evaluate(totals(passes_completed=80.0, passes=100.0)) == pytest.approx(80.0)


def test_ratio_with_a_corrected_denominator() -> None:
    formula = parse_formula("Σ npxg / Σ (shots − penalties_taken)")
    value = formula.evaluate(totals(npxg=5.0, shots=60.0, penalties_taken=10.0))
    assert value == pytest.approx(0.1)


def test_difference_of_sums() -> None:
    formula = parse_formula("Σ non_penalty_goals − Σ npxg")
    assert formula.evaluate(totals(non_penalty_goals=12.0, npxg=9.5)) == pytest.approx(2.5)


def test_zero_denominator_is_null_not_zero() -> None:
    per90 = parse_formula("Σ npxg / Σ minutes_played × 90")
    percent = parse_formula("Σ crosses_completed / Σ crosses × 100")
    assert per90.evaluate(totals(npxg=1.0, minutes_played=0.0)) is None
    assert percent.evaluate(totals(crosses_completed=0.0, crosses=0.0)) is None


# --------------------------------------------------------------------------
# Aggregation grain
# --------------------------------------------------------------------------


def test_a_league_switcher_is_two_entries_not_one() -> None:
    rows = [
        {"player_id": 7, "comp": "eng", "team_id": 1, "match_id": 1, "minutes_played": 90.0},
        {"player_id": 7, "comp": "esp", "team_id": 2, "match_id": 2, "minutes_played": 80.0},
    ]
    grouped = _accumulate(rows, ["player_id", "comp", "team_id", "match_id", "minutes_played"])
    assert set(grouped) == {(7, "eng"), (7, "esp")}
    assert grouped[(7, "eng")].totals["minutes_played"] == 90.0
    assert grouped[(7, "esp")].matches == 1


def test_nulls_contribute_nothing_rather_than_breaking_the_sum() -> None:
    rows = [
        {"player_id": 1, "comp": "eng", "minutes_played": 90.0, "npxg": None},
        {"player_id": 1, "comp": "eng", "minutes_played": 45.0, "npxg": 0.4},
    ]
    grouped = _accumulate(rows, ["player_id", "comp", "minutes_played", "npxg"])
    entry = grouped[(1, "eng")]
    assert entry.matches == 2
    assert entry.totals["npxg"] == pytest.approx(0.4)


# --------------------------------------------------------------------------
# Percentiles
# --------------------------------------------------------------------------


def test_midrank_is_tie_aware() -> None:
    # Three players tied at 1.0 sit at the middle of the block they occupy,
    # not at its top or its bottom.
    assert midrank(1.0, [1.0, 1.0, 1.0]) == pytest.approx(50.0)
    assert midrank(2.0, [1.0, 2.0, 3.0, 4.0]) == pytest.approx(37.5)


def test_neither_the_worst_nor_the_best_gets_an_absolute() -> None:
    population = [float(i) for i in range(10)]
    assert midrank(0.0, population) == pytest.approx(5.0)
    assert midrank(9.0, population) == pytest.approx(95.0)


def _metric(*, higher_is_better: bool) -> Metric:
    return Metric(
        key="k",
        source_column="k",
        label="K",
        definition="d",
        formula="Σ k / Σ minutes_played × 90",
        unit="per90",
        higher_is_better=higher_is_better,
        category="shooting",
        sort_order=0,
    )


def test_a_lower_is_better_metric_is_oriented_so_100_is_best() -> None:
    population = [1.0, 2.0, 3.0, 4.0]
    good = rank(
        value=1.0,
        metric=_metric(higher_is_better=False),
        league_values=population,
        pooled_values=population,
        min_group_size=4,
    )
    bad = rank(
        value=4.0,
        metric=_metric(higher_is_better=False),
        league_values=population,
        pooled_values=population,
        min_group_size=4,
    )
    assert good.percentile > bad.percentile
    assert good.percentile == pytest.approx(87.5)


def test_a_thin_league_cell_pools_the_leagues_and_keeps_the_role() -> None:
    ranking = rank(
        value=1.0,
        metric=_metric(higher_is_better=True),
        league_values=[1.0, 2.0],
        pooled_values=[float(i) for i in range(30)],
        min_group_size=20,
    )
    assert ranking.scope == "position_pooled"
    assert ranking.group_size == 30


def test_too_few_players_anywhere_means_no_percentile() -> None:
    ranking = rank(
        value=1.0,
        metric=_metric(higher_is_better=True),
        league_values=[1.0, 2.0],
        pooled_values=[1.0, 2.0, 3.0],
        min_group_size=20,
    )
    assert ranking.percentile is None
    assert ranking.scope == "insufficient"
    assert ranking.group_size == 3


# --------------------------------------------------------------------------
# Cells
# --------------------------------------------------------------------------


def test_a_cell_tolerates_float32_noise_but_not_a_wrong_number() -> None:
    from football_ai.evals.reports.verify import _cell

    assert _cell("x", 19.191023, 19.19102267920971).ok
    assert not _cell("x", 19.2, 19.19102267920971).ok


def test_none_matches_only_none() -> None:
    from football_ai.evals.reports.verify import _cell

    assert _cell("x", None, None).ok
    assert not _cell("x", 0.0, None).ok
    assert not _cell("x", None, 0.0).ok


def test_unverified_cells_are_not_passes() -> None:
    from football_ai.evals.reports.verify import ReportVerification, _unverified

    verification = ReportVerification(subject_id="s", player_id=1)
    verification.cells.append(_unverified("similarity.scores", [0.9], "not re-ranked"))
    assert verification.total == 0
    assert verification.correct == 0
    assert len(verification.unverified) == 1


def test_player_totals_are_keyed_by_player_and_league() -> None:
    entry = PlayerTotals(player_id=5, comp="ita", matches=3, totals={"minutes_played": 270.0})
    assert entry.key == (5, "ita")


def test_cell_str_names_both_sides() -> None:
    text = str(Cell(name="metric.x.value", reported=1.0, expected=2.0, ok=False))
    assert "1.0" in text and "2.0" in text
