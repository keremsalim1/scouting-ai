"""Unit tests for the shot-level xG layer: aggregation and the simulation.

No database here. The two things worth pinning without one are (a) which
shots count towards which total, because npxG has a definition the project
repeats in three places, and (b) that the simulation's mean lands on the xG
total, because that is day 15's acceptance criterion and it is a property of
the sampler rather than of the data.
"""

from __future__ import annotations

import pytest

from football_ai.scouting.xg import (
    MAX_DRAWS,
    MAX_SIMULATIONS,
    Shot,
    aggregate,
    required_simulations,
    simulate,
)


def shot(
    *,
    xg: float | None = 0.1,
    is_goal: bool = False,
    is_penalty: bool = False,
    x: float = 90.0,
    y: float = 50.0,
) -> Shot:
    return Shot(
        match_id=1,
        minute=10,
        x=x,
        y=y,
        xg=xg,
        is_goal=is_goal,
        is_penalty=is_penalty,
        is_on_target=is_goal,
        is_header=False,
        is_big_chance=False,
        is_set_piece=False,
        body_part=None,
        play_pattern=None,
        result="Goal" if is_goal else "MissedShots",
        distance_m=12.0,
        opponent=None,
    )


class TestAggregate:
    def test_penalties_leave_the_npxg_side_of_every_total(self) -> None:
        totals = aggregate(
            [
                shot(xg=0.76, is_goal=True, is_penalty=True),
                shot(xg=0.2, is_goal=True),
                shot(xg=0.05),
            ]
        )
        assert totals.shots == 3
        assert totals.penalty_shots == 1
        assert totals.non_penalty_shots == 2
        assert totals.goals == 2
        assert totals.penalty_goals == 1
        assert totals.non_penalty_goals == 1
        assert totals.npxg == pytest.approx(0.25)

    def test_goals_minus_npxg_uses_the_non_penalty_sides(self) -> None:
        totals = aggregate(
            [
                shot(xg=0.9, is_goal=True, is_penalty=True),
                shot(xg=0.1, is_goal=True),
                shot(xg=0.1, is_goal=True),
            ]
        )
        # Two non-penalty goals against 0.2 npxG; the penalty touches neither.
        assert totals.goals_minus_npxg == pytest.approx(1.8)

    def test_npxg_per_shot_divides_by_non_penalty_shots_only(self) -> None:
        totals = aggregate([shot(xg=0.3), shot(xg=0.1), shot(xg=0.9, is_penalty=True)])
        assert totals.npxg_per_shot == pytest.approx(0.2)

    def test_npxg_per_shot_is_null_rather_than_zero_without_shots(self) -> None:
        # Day 4's rule: a zero denominator yields null, never 0. A 0.0 here
        # would read as "shoots and never threatens".
        totals = aggregate([shot(xg=0.9, is_penalty=True, is_goal=True)])
        assert totals.non_penalty_shots == 0
        assert totals.npxg_per_shot is None

    def test_a_shot_without_xg_still_counts_as_a_shot(self) -> None:
        # 56 of the season's 28 348 non-own-goal shots carry no xg. Dropping
        # them from the shot count would inflate npxG per shot; counting them
        # in the npxG sum would mean treating unknown as zero.
        totals = aggregate([shot(xg=None, is_goal=True), shot(xg=0.2)])
        assert totals.non_penalty_shots == 2
        assert totals.shots_without_xg == 1
        assert totals.npxg == pytest.approx(0.2)
        assert totals.non_penalty_goals == 1

    def test_empty_input_reports_zeros_and_no_ratio(self) -> None:
        totals = aggregate([])
        assert totals.shots == 0
        assert totals.npxg == 0.0
        assert totals.npxg_per_shot is None
        assert totals.goals_minus_npxg == 0.0


class TestRequiredSimulations:
    def test_sample_size_grows_as_the_xg_total_shrinks(self) -> None:
        # Relative precision is what the criterion asks for, and the standard
        # error of the mean is absolute - so a striker on 20 xG needs far
        # fewer runs than a full-back on 0.5.
        assert required_simulations([0.1] * 200) < required_simulations([0.1] * 5)

    def test_zero_probability_input_needs_no_runs(self) -> None:
        assert required_simulations([]) == 0
        assert required_simulations([0.0, 0.0]) == 0

    def test_the_seasons_worst_case_fits_inside_the_caps(self) -> None:
        # The hardest player-season in 2025/26 is a single shot worth 0.0092
        # xG. The caps exist so that case converges rather than being
        # reported as a failure of the sampler.
        needed = required_simulations([0.0092])
        assert needed <= MAX_SIMULATIONS
        assert needed * 1 <= MAX_DRAWS


class TestSimulate:
    def test_mean_lands_on_the_xg_total_within_one_percent(self) -> None:
        probs = [0.08, 0.12, 0.33, 0.05, 0.21, 0.6, 0.02, 0.15]
        result = simulate(probs, actual_goals=2, seed=7)
        assert result is not None
        assert result.xg_total == pytest.approx(sum(probs))
        assert result.pct_error <= 1.0
        assert result.within_tolerance is True
        assert result.converged is True

    def test_a_tiny_xg_total_raises_the_sample_size_instead_of_failing(self) -> None:
        # The criterion is relative, so it is the small totals that are hard.
        # Fixing n at 10 000 would make this player fail a check about the
        # sampler for a reason that is about his shot count.
        probs = [0.04, 0.03, 0.05]
        result = simulate(probs, actual_goals=0, seed=7, n_simulations=1000)
        assert result is not None
        assert result.n_simulations > 1000
        assert result.pct_error <= 1.0

    def test_a_capped_run_budget_reports_itself_as_unconverged(self) -> None:
        # The first version capped runs flat at 200 000 and a real one-shot
        # player (0.034 xG, needing 2.6 M) came back inside tolerance by
        # luck, with nothing saying the guarantee had lapsed. The cap is now
        # on draws, and when it binds the result says so.
        result = simulate([0.02], actual_goals=0, seed=7, max_draws=5_000)
        assert result is not None
        assert result.n_simulations == 5_000
        assert result.required_simulations > 5_000
        assert result.converged is False

    def test_the_run_count_never_drops_below_one(self) -> None:
        result = simulate([0.1] * 10, actual_goals=1, seed=7, max_draws=1)
        assert result is not None
        assert result.n_simulations == 1

    def test_the_same_seed_gives_the_same_numbers(self) -> None:
        probs = [0.1, 0.2, 0.3]
        first = simulate(probs, actual_goals=1, seed=11)
        second = simulate(probs, actual_goals=1, seed=11)
        assert first is not None
        assert second is not None
        assert first.model_dump() == second.model_dump()

    def test_a_different_seed_moves_the_mean_but_not_past_tolerance(self) -> None:
        probs = [0.1, 0.2, 0.3, 0.4, 0.5]
        a = simulate(probs, actual_goals=1, seed=1)
        b = simulate(probs, actual_goals=1, seed=2)
        assert a is not None
        assert b is not None
        assert a.mean_goals != b.mean_goals
        assert a.pct_error <= 1.0
        assert b.pct_error <= 1.0

    def test_overperformance_shows_up_as_a_small_tail_probability(self) -> None:
        probs = [0.05] * 10  # 0.5 xG
        result = simulate(probs, actual_goals=4, seed=3)
        assert result is not None
        assert result.prob_at_least_actual < 0.05
        assert result.prob_at_most_actual > 0.95

    def test_tail_probabilities_bracket_the_actual_goal_count(self) -> None:
        probs = [0.3, 0.3, 0.3, 0.3]
        result = simulate(probs, actual_goals=1, seed=5)
        assert result is not None
        # P(X >= k) + P(X <= k) = 1 + P(X == k) >= 1 for a discrete variable.
        assert result.prob_at_least_actual + result.prob_at_most_actual >= 1.0

    def test_percentiles_are_ordered(self) -> None:
        result = simulate([0.2] * 30, actual_goals=6, seed=5)
        assert result is not None
        assert result.p05 <= result.p50 <= result.p95

    def test_no_shots_with_xg_returns_nothing_to_simulate(self) -> None:
        assert simulate([], actual_goals=0, seed=1) is None
        assert simulate([0.0, 0.0], actual_goals=0, seed=1) is None

    def test_probabilities_outside_zero_one_are_refused(self) -> None:
        # An xg of 1.4 would make a Bernoulli draw silently certain and the
        # mean would stop matching the total it is checked against.
        with pytest.raises(ValueError, match="probability"):
            simulate([0.5, 1.4], actual_goals=1, seed=1)

    def test_the_independence_assumption_is_stated(self) -> None:
        result = simulate([0.2, 0.2], actual_goals=1, seed=1)
        assert result is not None
        assert "bağımsız" in result.independence_note
