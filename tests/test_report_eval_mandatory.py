"""Day 17: the mandatory-field check fails when a section leaves the screen.

Every test here removes one thing from the rendered markdown and asserts that
the check notices. That is the whole point of checking the output rather than
the object: day 14's validators already guarantee the *field* is populated, so
a check that cannot fail on a rendering change is a check that only restates
them.
"""

from __future__ import annotations

from test_scouting_report import metric, report

from football_ai.evals.reports.mandatory import check_report
from football_ai.scouting.render import render_markdown
from football_ai.scouting.report import ReportNarrative, attach_narrative
from football_ai.scouting.similarity import SIMILARITY_NOTE


def failures(markdown: str, **overrides: object) -> list[str]:
    built = report(**overrides)
    return [check.name for check in check_report(built, markdown) if not check.ok]


def test_a_complete_report_passes_every_check() -> None:
    built = report()
    assert failures(render_markdown(built)) == []


def test_removing_the_attribution_fails() -> None:
    built = report()
    markdown = render_markdown(built).replace("openplay (Noah Bair)", "a mystery")
    assert "attribution" in failures(markdown)


def test_removing_the_limitations_fails() -> None:
    built = report()
    markdown = render_markdown(built).replace(built.limitations[0], "")
    assert "limitations" in failures(markdown)


def test_removing_the_similarity_sentence_fails() -> None:
    built = report()
    markdown = render_markdown(built).replace(SIMILARITY_NOTE, "benzer oyuncular")
    assert "similarity.note" in failures(markdown)


def test_removing_a_comparison_group_size_fails() -> None:
    built = report()
    markdown = render_markdown(built).replace("| 42 |", "| |")
    assert any(name.endswith(".group_size") for name in failures(markdown))


def test_removing_a_metric_definition_fails() -> None:
    built = report()
    markdown = render_markdown(built).replace(metric().definition, "")
    assert any(name.endswith(".definition") for name in failures(markdown))


def test_dropping_a_section_heading_fails() -> None:
    built = report()
    markdown = render_markdown(built).replace("## Sınırlamalar", "## Notlar")
    assert "section.Sınırlamalar" in failures(markdown)


def test_a_sub_threshold_report_must_render_its_warning() -> None:
    overrides = {
        "minutes_played": 350,
        "qualified": False,
        "sample_warning": "350 dakika yüzdelik için yetersiz.",
        "categories": [
            report()
            .categories[0]
            .model_copy(
                update={
                    "score": None,
                    "metrics": [
                        metric(
                            percentile=None,
                            comparison_comp=None,
                            comparison_scope="below_minutes_threshold",
                        )
                    ],
                }
            )
        ],
        "xg": report().xg.model_copy(
            update={
                "metrics": [
                    metric(
                        percentile=None,
                        comparison_comp=None,
                        comparison_scope="below_minutes_threshold",
                    )
                ]
            }
        ),
    }
    built = report(**overrides)
    assert failures(render_markdown(built), **overrides) == []
    stripped = render_markdown(built).replace(built.sample_warning or "", "")
    assert "sample.warning" in failures(stripped, **overrides)


def test_an_unsupported_number_must_be_declared_in_the_markdown() -> None:
    built = attach_narrative(
        report(),
        ReportNarrative(
            summary="Oyuncu 7 gol attı.",
            role="Santrfor.",
            strengths=["Bitiricilik."],
            weaknesses=["Hava topu."],
            sample_comment=None,
        ),
    )
    assert built.narrative_unsupported_numbers == ["7"]
    markdown = render_markdown(built)
    assert [c.name for c in check_report(built, markdown) if not c.ok] == []
    hidden = markdown.replace("7", "yedi")
    assert "narrative.audit_declared" in [
        check.name for check in check_report(built, hidden) if not check.ok
    ]
