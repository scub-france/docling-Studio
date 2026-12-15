"""The proof of a citation (#490): what "uncertain" means, reason by reason,
and how a whole answer is proved; and where a citation stands against its
document when it is read again (#493)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from itertools import product

import pytest

from domain.chat_proving import check_claims, prove_citations
from domain.claims import split_claims
from domain.evidence import PassageProof
from domain.extraction import ExtractionProof
from domain.figures import FiguresVerdict
from domain.proof import (
    JUST_READ,
    AnchorCheck,
    Certainty,
    CitationProof,
    CloserPassage,
    DocumentStanding,
    Rechecked,
    RelatesProof,
    judge_anchor,
    judge_certainty,
    judge_relates,
)
from tests.chat_samples import make_citation

SOUND = CitationProof(
    passage=PassageProof("exact", "sha256:feed", on_page=True),
    extraction=ExtractionProof("sound"),
    figures="match",
    relates=RelatesProof("related"),
)
WEAK = RelatesProof("weak", CloserPassage("#/texts/9", "D2"))
# The document as a citation read it: analysis "a1", three edits saved.
READ = DocumentStanding("a1", 3)
EDITED = DocumentStanding("a1", 5)
SUPERSEDED = DocumentStanding("a2", 0)
CHECKED_AT = datetime(2026, 12, 14, 10, tzinfo=UTC)


def _rechecked(result: str, against: DocumentStanding = EDITED) -> Rechecked:
    return Rechecked(result, CHECKED_AT, against)


def _with(**changes) -> CitationProof:
    return replace(SOUND, **changes)


# --- Uncertain: exactly when one of five reasons holds ------------------------------

REASONS = [
    pytest.param(
        _with(passage=PassageProof("mismatch", "sha256:feed", on_page=False, claimed="x")),
        JUST_READ,
        "words_not_in_document",
        id="link 1: the document does not hold the words",
    ),
    pytest.param(_with(figures="mismatch"), JUST_READ, "figure_mismatch", id="link 2a: a figure"),
    pytest.param(_with(relates=WEAK), JUST_READ, "weak_relation", id="link 2b: a closer passage"),
    pytest.param(
        _with(extraction=ExtractionProof("fragile", ("ocr_low",))),
        JUST_READ,
        "fragile_extraction",
        id="link 3: the reading of the page",
    ),
    pytest.param(
        SOUND,
        AnchorCheck("edited", _rechecked("changed")),
        "changed_since",
        id="re-checked: changed",
    ),
    pytest.param(SOUND, AnchorCheck("gone"), "changed_since", id="the document is gone"),
]


@pytest.mark.parametrize(("proof", "anchor", "reason"), REASONS)
def test_each_reason_alone_makes_a_citation_uncertain(proof, anchor, reason: str):
    assert judge_certainty(proof, anchor) == Certainty("uncertain", (reason,))


SOLID = [
    pytest.param(SOUND, JUST_READ, id="every link sound"),
    pytest.param(
        _with(passage=PassageProof("relocated", "h", on_page=True)), JUST_READ, id="relocated"
    ),
    pytest.param(
        _with(passage=PassageProof("selected", "h", on_page=False)), JUST_READ, id="selected"
    ),
    pytest.param(_with(figures="none"), JUST_READ, id="no figure"),
    pytest.param(_with(figures="unchecked"), JUST_READ, id="a figure left unchecked"),
    pytest.param(_with(figures=None, relates=None), JUST_READ, id="link 2 not known yet"),
    pytest.param(_with(relates=RelatesProof()), JUST_READ, id="relation unmeasured"),
    pytest.param(_with(extraction=ExtractionProof("unmeasured")), JUST_READ, id="unmeasured"),
    pytest.param(
        _with(extraction=ExtractionProof("checked", ("ocr_low",))), JUST_READ, id="checked"
    ),
    pytest.param(_with(extraction=ExtractionProof("corrected")), JUST_READ, id="corrected"),
    pytest.param(SOUND, AnchorCheck("edited"), id="edited since, not re-checked"),
    pytest.param(SOUND, AnchorCheck("superseded"), id="analysed again, not re-checked"),
    pytest.param(SOUND, AnchorCheck("edited", _rechecked("unchanged")), id="re-checked: unchanged"),
    pytest.param(SOUND, AnchorCheck("superseded", _rechecked("moved")), id="re-checked: moved"),
]


@pytest.mark.parametrize(("proof", "anchor"), SOLID)
def test_without_one_of_the_five_reasons_a_citation_is_solid(proof, anchor):
    assert judge_certainty(proof, anchor) == Certainty("solid")


def test_every_reason_that_holds_is_given_in_the_order_of_the_links():
    worst = CitationProof(
        passage=PassageProof("mismatch", "h", on_page=False),
        extraction=ExtractionProof("fragile"),
        figures="mismatch",
        relates=WEAK,
    )

    assert judge_certainty(worst, AnchorCheck("gone")).reasons == (
        "words_not_in_document",
        "figure_mismatch",
        "weak_relation",
        "fragile_extraction",
        "changed_since",
    )


# --- Where a citation stands against its document -----------------------------------

ANCHORS = [
    pytest.param(READ, None, AnchorCheck("current"), id="the analysis and the edits it read"),
    pytest.param(EDITED, None, AnchorCheck("edited"), id="an edit saved since"),
    pytest.param(DocumentStanding("a1", 4), None, AnchorCheck("edited"), id="one edit is an edit"),
    pytest.param(SUPERSEDED, None, AnchorCheck("superseded"), id="another analysis is current"),
    pytest.param(
        DocumentStanding("a2", 9),
        None,
        AnchorCheck("superseded"),
        id="another analysis, itself edited",
    ),
    pytest.param(None, None, AnchorCheck("gone"), id="the document is gone"),
    pytest.param(
        EDITED,
        _rechecked("unchanged"),
        AnchorCheck("edited", _rechecked("unchanged")),
        id="re-checked against the document as it is: the result is kept",
    ),
    pytest.param(
        DocumentStanding("a1", 6),
        _rechecked("unchanged"),
        AnchorCheck("edited"),
        id="edited again since the re-check: it says nothing any more",
    ),
    pytest.param(
        SUPERSEDED,
        _rechecked("changed"),
        AnchorCheck("superseded"),
        id="analysed again since the re-check: it says nothing any more",
    ),
    pytest.param(
        SUPERSEDED,
        _rechecked("moved", SUPERSEDED),
        AnchorCheck("superseded", _rechecked("moved", SUPERSEDED)),
        id="re-checked in the analysis that replaced the one read",
    ),
    pytest.param(
        READ,
        _rechecked("unchanged", READ),
        AnchorCheck("current", _rechecked("unchanged", READ)),
        id="re-checked though nothing moved",
    ),
    pytest.param(
        None,
        _rechecked("unchanged"),
        AnchorCheck("gone"),
        id="gone since the re-check: nothing of it is kept",
    ),
    pytest.param(
        DocumentStanding("a1", 2),
        None,
        AnchorCheck("current"),
        id="a sequence under the one read is no edit since",
    ),
]


@pytest.mark.parametrize(("standing", "rechecked", "expected"), ANCHORS)
def test_an_anchor_is_judged_from_what_the_document_is_now(standing, rechecked, expected):
    assert judge_anchor("a1", 3, standing, rechecked) == expected


def test_a_citation_just_made_stands_on_the_text_it_read():
    assert AnchorCheck("current") == JUST_READ
    assert judge_certainty(SOUND, judge_anchor("a1", 3, READ)) == Certainty("solid")


@pytest.mark.parametrize(
    ("standing", "rechecked", "uncertain"),
    [
        (EDITED, None, False),
        (SUPERSEDED, None, False),
        (EDITED, _rechecked("unchanged"), False),
        (EDITED, _rechecked("moved"), False),
        (EDITED, _rechecked("changed"), True),
        # The re-check that said "changed" is of a document that moved since.
        (DocumentStanding("a1", 6), _rechecked("changed"), False),
        (None, None, True),
    ],
)
def test_only_a_passage_that_is_gone_or_changed_makes_a_sound_citation_uncertain(
    standing, rechecked, uncertain
):
    certainty = judge_certainty(SOUND, judge_anchor("a1", 3, standing, rechecked))

    assert certainty == (
        Certainty("uncertain", ("changed_since",)) if uncertain else Certainty("solid")
    )


# --- The proof never takes a doubt back ---------------------------------------------

PASSAGES = [PassageProof(a, "h", on_page=True) for a in ("exact", "selected", "mismatch")]
EXTRACTIONS = [ExtractionProof(s) for s in ("checked", "sound", "fragile", "unmeasured")]
FIGURES = [FiguresVerdict(s) for s in ("none", "match", "unchecked", "mismatch")]
RELATIONS = [RelatesProof(), RelatesProof("related"), WEAK]


@pytest.mark.parametrize(
    ("passage", "extraction", "figures", "relates"),
    list(product(PASSAGES, EXTRACTIONS, FIGURES, RELATIONS)),
)
def test_the_second_link_never_turns_an_uncertain_citation_solid(
    passage, extraction, figures, relates
):
    born = replace(make_citation(), proof=CitationProof(passage, extraction))
    born = replace(born, certainty=judge_certainty(born.proof))

    (proved,) = prove_citations([born], {1: figures}, {1: relates})

    assert set(born.certainty.reasons) <= set(proved.certainty.reasons)
    if born.certainty.level == "uncertain":
        assert proved.certainty.level == "uncertain"


# --- The relation, by rank ----------------------------------------------------------


@pytest.mark.parametrize(
    ("scores", "cited", "expected"),
    [
        ([9.0, 2.0, 1.0, 0.0], [0], ("related", None)),
        ([5.0, 9.0, 1.0, 0.0], [0], ("related", None)),
        ([4.4, 9.0, 1.0, 0.0], [0], ("weak", 1)),
        ([0.0, 9.0, 1.0, 8.5], [0, 3], ("related", None)),
        ([0.0, 9.0, 1.0, 2.0], [0, 3], ("weak", 1)),
        ([3.0, 3.0, 3.0, 3.0], [2], ("related", None)),
        ([-9.0, -2.0, -8.0, -7.0, -6.0], [0], ("weak", 1)),
        ([9.0, 2.0, 1.0], [2], ("unmeasured", None)),
        ([9.0, 2.0, 1.0, 0.0], [], ("unmeasured", None)),
        ([], [], ("unmeasured", None)),
    ],
)
def test_a_passage_is_judged_by_where_it_stands_among_those_read(scores, cited, expected):
    assert judge_relates(scores, cited) == expected


# --- A whole answer -----------------------------------------------------------------

M1, M2 = "\u27e61\u27e7", "\u27e62\u27e7"
TEXTS = {
    1: "Either party ends the contract with a notice of 60 days.",
    2: "Covered for five years.",
}


def _figures(answer: str, texts=TEXTS) -> dict[int, tuple[str, tuple]]:
    verdicts = check_claims(split_claims(answer), texts)
    return {n: (verdict.status, verdict.missing) for n, verdict in verdicts.items()}


def test_a_sentence_stating_30_that_cites_a_passage_holding_60_is_a_mismatch():
    assert _figures(f"The notice is 30 days {M1}.") == {1: ("mismatch", ("30",))}
    assert _figures(f"The notice is 60 days {M1}.") == {1: ("match", ())}


def test_a_sentence_is_checked_against_everything_it_cites():
    assert _figures(f"60 days of notice, 5 years of cover {M1}{M2}.") == {
        1: ("match", ()),
        2: ("match", ()),
    }


def test_a_figure_that_is_in_what_the_next_sentence_cites_is_left_unchecked():
    answer = f"The cover lasts 5 years {M1}. It is said there {M2}."

    assert _figures(answer) == {1: ("unchecked", ("5",)), 2: ("none", ())}
    # Two sentences away, it excuses nothing.
    far = f"The cover lasts 5 years {M1}. A remark. It is said there {M2}."
    assert _figures(far)[1] == ("mismatch", ("5",))


def test_a_citation_given_for_several_sentences_takes_the_worst_they_find():
    answer = f"The notice is 60 days {M1}. It is 30 days {M1}. It is 45 days {M1}. Also {M1}."

    assert _figures(answer) == {1: ("mismatch", ("30", "45"))}


def test_a_sentence_without_a_citation_is_checked_against_nothing():
    assert _figures("The notice is 30 days.") == {}


def test_a_citation_no_sentence_carries_states_no_figure_and_is_unmeasured():
    (proved,) = prove_citations([make_citation()], {}, {})

    assert (proved.figures, proved.missing_figures, proved.relates) == ("none", (), RelatesProof())
    assert proved.certainty == Certainty("solid")


def test_a_figure_mismatch_makes_its_citation_uncertain():
    figures = check_claims(split_claims(f"The notice is 30 days {M1}."), TEXTS)

    (proved,) = prove_citations([make_citation()], figures, {})

    assert (proved.figures, proved.missing_figures) == ("mismatch", ("30",))
    assert proved.certainty == Certainty("uncertain", ("figure_mismatch",))
