"""Day 14: the report standard, enforced by the schema rather than by review.

Every test here is one sentence from CLAUDE.md's report rules turned into an
assertion. The point is that an incomplete report cannot be *constructed*, so
no renderer, endpoint or eval has to re-check the same rule.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from football_ai.scouting.render import render_markdown
from football_ai.scouting.report import (
    XG_REGRESSION_NOTE,
    CoverageCheck,
    DataCoverage,
    ReportCategory,
    ReportMetric,
    ReportNarrative,
    ScoutingReport,
    SimilaritySection,
    SimilarProfile,
    XgAssessment,
    attach_narrative,
    evidence_numbers,
    unsupported_numbers,
)
from football_ai.scouting.similarity import SIMILARITY_NOTE


def metric(**overrides: object) -> ReportMetric:
    base = {
        "key": "npxg_per90",
        "label": "npxG/90",
        "category": "shooting",
        "value": 0.55,
        "unit": "per90",
        "higher_is_better": True,
        "percentile": 87.5,
        "comparison_scope": "league_role",
        "comparison_comp": "eng",
        "comparison_group_size": 42,
        "definition": "Penaltısız xG, 90 dakikaya normalize edilmiş.",
        "formula": "sum(npxg) / sum(minutes_played) * 90",
    }
    return ReportMetric(**{**base, **overrides})


def report(**overrides: object) -> ScoutingReport:
    base = {
        "player_id": 1,
        "player": "Test Oyuncu",
        "teams": "Test FC",
        "comp": "eng",
        "comp_name": "Premier League",
        "season": "2526",
        "season_label": "2025/26",
        "position_group": "FW",
        "position_group_broad": "ATT",
        "position_source": "starts",
        "position_share": 0.9,
        "minutes_played": 1800,
        "matches": 22,
        "min_minutes_threshold": 900,
        "qualified": True,
        "sample_warning": None,
        "avg_opponent_possession_pct": 48.5,
        "possession_adjustment_note": None,
        "categories": [
            ReportCategory(
                category="shooting",
                label="Bitiricilik ve şut üretimi",
                score=80.0,
                metrics=[metric()],
            )
        ],
        "similarity": SimilaritySection(
            profiles=[
                SimilarProfile(
                    rank=1,
                    player_id=2,
                    player="Benzer Oyuncu",
                    teams="Other FC",
                    comp="La Liga",
                    position_group="FW",
                    minutes_played=2000,
                    similarity=0.912,
                    imputed_dimensions=0,
                )
            ],
            weighting="role",
            comparison_pool_size=320,
            metric_count=24,
        ),
        "xg": XgAssessment(applicable=True, metrics=[metric()]),
        "coverage": DataCoverage(
            data_tag="data-v0.1.0",
            checks=[
                CoverageCheck(
                    metric="shot_xg_filled_pct",
                    value=100.0,
                    target=99.0,
                    critical_floor=90.0,
                    status="pass",
                )
            ],
        ),
        "limitations": ["Per-90 yalnızca OpenPlay içinde karşılaştırılır."],
    }
    return ScoutingReport(**{**base, **overrides})


# --------------------------------------------------------------------------
# A percentile is not reportable without its population
# --------------------------------------------------------------------------


def test_percentile_requires_a_comparison_group_size() -> None:
    with pytest.raises(ValidationError, match="comparison group size"):
        metric(comparison_group_size=0)


def test_percentile_requires_a_comparison_scope() -> None:
    with pytest.raises(ValidationError, match="comparison scope"):
        metric(comparison_comp=None)


def test_absent_percentile_needs_no_group() -> None:
    assert metric(percentile=None, comparison_group_size=0, comparison_comp=None).percentile is None


# --------------------------------------------------------------------------
# Below the minutes threshold: warned, unranked, still a full report
# --------------------------------------------------------------------------


def test_below_threshold_report_is_produced_with_a_warning() -> None:
    low = report(
        minutes_played=200,
        qualified=False,
        sample_warning="200 dakika, 900 eşiğinin altında",
        categories=[
            ReportCategory(
                category="shooting",
                label="Bitiricilik",
                score=None,
                metrics=[
                    metric(
                        percentile=None,
                        comparison_scope="below_minutes_threshold",
                        comparison_comp=None,
                        comparison_group_size=0,
                    )
                ],
            )
        ],
        xg=XgAssessment(
            applicable=True,
            metrics=[
                metric(
                    percentile=None,
                    comparison_scope="below_minutes_threshold",
                    comparison_comp=None,
                    comparison_group_size=0,
                )
            ],
        ),
        similarity=SimilaritySection(unavailable_reason="900 dakika eşiğinin altında"),
    )
    assert low.sample_warning
    assert low.metrics  # the metrics are still there, just unranked
    assert all(m.percentile is None for m in low.metrics)


def test_below_threshold_without_a_warning_is_refused() -> None:
    with pytest.raises(ValidationError, match="without a sample warning"):
        report(minutes_played=200, qualified=False, sample_warning=None)


def test_below_threshold_with_percentiles_is_refused() -> None:
    with pytest.raises(ValidationError, match="percentiles were given"):
        report(minutes_played=200, qualified=False, sample_warning="az dakika")


def test_qualified_flag_must_agree_with_the_threshold() -> None:
    with pytest.raises(ValidationError, match="qualified does not agree"):
        report(qualified=False)


# --------------------------------------------------------------------------
# No section is silently empty
# --------------------------------------------------------------------------


def test_empty_similarity_section_needs_a_reason() -> None:
    with pytest.raises(ValidationError, match="empty without saying why"):
        SimilaritySection()


def test_similarity_section_cannot_be_both() -> None:
    with pytest.raises(ValidationError, match="both profiles and an unavailable reason"):
        SimilaritySection(
            profiles=[
                SimilarProfile(
                    rank=1,
                    player_id=2,
                    player="x",
                    teams="y",
                    comp="eng",
                    position_group="FW",
                    minutes_played=1000,
                    similarity=0.5,
                    imputed_dimensions=0,
                )
            ],
            weighting="role",
            comparison_pool_size=10,
            unavailable_reason="?",
        )


def test_mandatory_similarity_note_cannot_be_reworded() -> None:
    with pytest.raises(ValidationError, match="mandatory similarity note"):
        report(
            similarity=SimilaritySection(
                profiles=[
                    SimilarProfile(
                        rank=1,
                        player_id=2,
                        player="x",
                        teams="y",
                        comp="eng",
                        position_group="FW",
                        minutes_played=1000,
                        similarity=0.5,
                        imputed_dimensions=0,
                    )
                ],
                weighting="role",
                comparison_pool_size=10,
                note="Benzerlik kalite demektir.",
            )
        )


def test_inapplicable_xg_needs_a_reason() -> None:
    with pytest.raises(ValidationError, match="absent without saying why"):
        XgAssessment(applicable=False)


def test_empty_coverage_needs_a_note() -> None:
    with pytest.raises(ValidationError, match="empty without saying why"):
        DataCoverage()


def test_report_without_limitations_is_refused() -> None:
    with pytest.raises(ValidationError, match="must state its limitations"):
        report(limitations=[])


def test_report_without_metrics_is_refused() -> None:
    with pytest.raises(ValidationError, match="at least one metric"):
        report(
            categories=[
                ReportCategory(category="shooting", label="Bitiricilik", score=None, metrics=[])
            ]
        )


# --------------------------------------------------------------------------
# "The LLM produces no numbers", made checkable
# --------------------------------------------------------------------------


def test_evidence_numbers_cover_every_printed_figure() -> None:
    numbers = evidence_numbers(report())
    for expected in (1800.0, 22.0, 900.0, 0.55, 87.5, 42.0, 0.912, 320.0, 48.5):
        assert expected in numbers


def test_quoted_evidence_passes_in_both_decimal_conventions() -> None:
    narrated = attach_narrative(
        report(),
        ReportNarrative(
            summary="npxG/90 değeri 0,55 ve yüzdelik 87,5.",
            role="Aynı sayı nokta ile: 0.55.",
            strengths=["1800 dakikada 22 maç oynadı."],
        ),
    )
    assert narrated.narrative_unsupported_numbers == []


def test_rounding_the_evidence_is_allowed() -> None:
    narrated = attach_narrative(
        report(),
        ReportNarrative(
            summary="npxG/90 yaklaşık 0,6.",
            role="Yüzdeliği 88 civarında.",
            strengths=["Havuz 320 oyuncu."],
        ),
    )
    assert narrated.narrative_unsupported_numbers == []


def test_a_fabricated_number_is_flagged() -> None:
    narrated = attach_narrative(
        report(),
        ReportNarrative(
            summary="Sezonda 14 gol attı.",
            role="Santrfor.",
            strengths=["npxG/90 0,55."],
        ),
    )
    assert narrated.narrative_unsupported_numbers == ["14"]


def test_the_audit_runs_on_every_prose_field() -> None:
    narrated = attach_narrative(
        report(),
        ReportNarrative(
            summary="İyi bir forvet.",
            role="Santrfor.",
            strengths=["Güçlü."],
            weaknesses=["7 kez top kaybetti."],
            sample_comment="Örneklem 1800 dakika.",
        ),
    )
    assert narrated.narrative_unsupported_numbers == ["7"]


def test_audit_is_empty_without_a_narrative() -> None:
    assert unsupported_numbers(report()) == []


def test_attach_narrative_does_not_mutate_the_evidence_report() -> None:
    evidence = report()
    attach_narrative(evidence, ReportNarrative(summary="x", role="y", strengths=["12345 gol"]))
    assert evidence.narrative is None
    assert evidence.narrative_unsupported_numbers == []


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------


def test_markdown_carries_every_mandatory_element() -> None:
    text = render_markdown(report())
    for fragment in (
        "Test Oyuncu",
        "Premier League",
        "2025/26",
        "FW",
        "1800",
        "22",
        "900",
        "Grup n",
        "| 42 |",
        SIMILARITY_NOTE,
        XG_REGRESSION_NOTE,
        "Metrik tanımları",
        "npxg_per90",
        "sum(npxg)",
        "Sınırlamalar",
        "openplay (Noah Bair)",
        "shot_xg_filled_pct",
    ):
        assert fragment in text, fragment


def test_markdown_states_the_sample_warning_and_the_missing_similarity() -> None:
    text = render_markdown(
        report(
            minutes_played=200,
            qualified=False,
            sample_warning="200 dakika, 900 eşiğinin altında",
            categories=[
                ReportCategory(
                    category="shooting",
                    label="Bitiricilik",
                    score=None,
                    metrics=[
                        metric(
                            percentile=None,
                            comparison_scope="below_minutes_threshold",
                            comparison_comp=None,
                            comparison_group_size=0,
                        )
                    ],
                )
            ],
            xg=XgAssessment(applicable=False, reason="şut metriği yok"),
            similarity=SimilaritySection(unavailable_reason="900 dakika eşiğinin altında"),
        )
    )
    assert "Örneklem uyarısı" in text
    assert "900 eşiğinin altında" in text
    assert "Yok: 900 dakika eşiğinin altında" in text
    assert "Uygulanmadı: şut metriği yok" in text
    # No percentile, so the cell is a dash rather than a zero.
    assert "| — |" in text


def test_markdown_shouts_about_unsupported_numbers_before_the_prose() -> None:
    narrated = attach_narrative(
        report(),
        ReportNarrative(summary="Sezonda 14 gol attı.", role="Santrfor.", strengths=["Güçlü."]),
    )
    text = render_markdown(narrated)
    assert "Sayısal doğrulama başarısız" in text
    assert text.index("Sayısal doğrulama") < text.index("Sezonda 14 gol")
