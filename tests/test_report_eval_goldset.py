"""Day 17: the subject file refuses to be wrong quietly.

The checked-in file is loaded as part of the suite, because a benchmark whose
subject list is malformed measures nothing - and the shape rules (20 subjects,
one per cell, named edge cases) are the sampling design, not decoration. The
database half of the validation lives in the `_db` file.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from football_ai.evals.reports.goldset import (
    EXPECTED_SUBJECTS,
    GoldSetError,
    load,
)


def test_the_checked_in_file_loads() -> None:
    gold = load()
    assert len(gold.subjects) == EXPECTED_SUBJECTS
    assert gold.season == "2526"


def test_thresholds_are_the_plans_numbers() -> None:
    gold = load()
    assert gold.thresholds.numeric_accuracy == pytest.approx(0.98)
    assert gold.thresholds.mandatory_fields == pytest.approx(1.0)
    assert gold.thresholds.faithfulness == pytest.approx(0.85)


def test_every_cell_subject_covers_a_different_cell() -> None:
    gold = load()
    cells = [s.cell for s in gold.subjects if s.rule == "cell_mean_minutes"]
    assert len(cells) == len(set(cells))


def test_edge_cases_are_named_and_explained() -> None:
    gold = load()
    edges = [s for s in gold.subjects if s.rule == "edge_case"]
    assert len(edges) >= 3
    # An edge case without a reason is a hand-picked player (day 14).
    assert all(subject.note for subject in edges)


def test_leagues_are_normalised_to_stored_codes() -> None:
    gold = load()
    assert {subject.comp for subject in gold.subjects} <= {"eng", "esp", "ita"}


def _write(tmp_path: Path, document: dict[str, object]) -> Path:
    path = tmp_path / "players.yaml"
    path.write_text(yaml.safe_dump(document, allow_unicode=True), encoding="utf-8")
    return path


def _subjects(count: int) -> list[dict[str, object]]:
    return [
        {
            "id": f"cell-{index}",
            "player_id": index,
            "comp": "eng",
            "position_group": f"G{index}",
            "qualified": True,
            "rule": "cell_mean_minutes",
        }
        for index in range(count)
    ]


def _document(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "season": "2025/26",
        "thresholds": {
            "numeric_accuracy": 0.98,
            "mandatory_fields": 1.0,
            "faithfulness": 0.85,
        },
        "subjects": _subjects(EXPECTED_SUBJECTS),
    }
    return {**base, **overrides}


def test_a_shrunken_sample_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, _document(subjects=_subjects(5)))
    with pytest.raises(GoldSetError, match="expected 20 subjects"):
        load(path)


def test_duplicate_ids_are_refused(tmp_path: Path) -> None:
    subjects = _subjects(EXPECTED_SUBJECTS)
    subjects[1]["id"] = subjects[0]["id"]
    path = _write(tmp_path, _document(subjects=subjects))
    with pytest.raises(GoldSetError, match="duplicate subject id"):
        load(path)


def test_the_same_player_twice_in_one_league_is_refused(tmp_path: Path) -> None:
    subjects = _subjects(EXPECTED_SUBJECTS)
    subjects[1]["player_id"] = subjects[0]["player_id"]
    path = _write(tmp_path, _document(subjects=subjects))
    with pytest.raises(GoldSetError, match="repeats player"):
        load(path)


def test_two_subjects_in_one_cell_are_refused(tmp_path: Path) -> None:
    subjects = _subjects(EXPECTED_SUBJECTS)
    subjects[1]["position_group"] = subjects[0]["position_group"]
    path = _write(tmp_path, _document(subjects=subjects))
    with pytest.raises(GoldSetError, match="share one cell"):
        load(path)


def test_an_unknown_selection_rule_is_refused(tmp_path: Path) -> None:
    subjects = _subjects(EXPECTED_SUBJECTS)
    subjects[0]["rule"] = "vibes"
    path = _write(tmp_path, _document(subjects=subjects))
    with pytest.raises(GoldSetError, match="unknown rule"):
        load(path)


def test_a_threshold_outside_the_unit_interval_is_refused(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        _document(
            thresholds={
                "numeric_accuracy": 98,
                "mandatory_fields": 1.0,
                "faithfulness": 0.85,
            }
        ),
    )
    with pytest.raises(GoldSetError, match="numeric_accuracy must be in"):
        load(path)


def test_a_missing_threshold_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, _document(thresholds={"numeric_accuracy": 0.98}))
    with pytest.raises(GoldSetError, match="thresholds must declare"):
        load(path)


def test_only_edge_cases_would_be_a_hand_picked_sample(tmp_path: Path) -> None:
    subjects = _subjects(EXPECTED_SUBJECTS)
    for subject in subjects:
        subject["rule"] = "edge_case"
    path = _write(tmp_path, _document(subjects=subjects))
    with pytest.raises(GoldSetError, match="hand-picked"):
        load(path)


def test_a_missing_file_says_so(tmp_path: Path) -> None:
    with pytest.raises(GoldSetError, match="not found"):
        load(tmp_path / "nope.yaml")
