"""The rule that makes two typed labels one tag (#485)."""

from __future__ import annotations

import pytest

from domain.tags import TAG_MAX_LENGTH, TagError, fold_text, normalise_tag


@pytest.mark.parametrize("typed", ["Contrats", "contrats", "CONTRATS", "Contrâts", " contrats  "])
def test_case_accents_and_outer_spaces_do_not_make_another_tag(typed: str):
    assert normalise_tag(typed).key == "contrats"


def test_the_label_keeps_the_case_and_accents_typed():
    assert normalise_tag("  Contrâts ").label == "Contrâts"


def test_spaces_inside_collapse_in_the_label_and_in_the_key():
    tag = normalise_tag("Appel   d'offres\t2026")

    assert tag.label == "Appel d'offres 2026"
    assert tag.key == "appel d'offres 2026"


def test_two_writings_of_one_character_are_one_tag():
    composed, decomposed = "Séc", "Séc"

    assert normalise_tag(composed) == normalise_tag(decomposed)


def test_a_text_is_folded_as_a_tag_key_is_whatever_its_length():
    assert fold_text("  Contrâts   DE  service ") == "contrats de service"
    assert fold_text("") == ""
    assert fold_text("x" * (TAG_MAX_LENGTH + 1)) == "x" * (TAG_MAX_LENGTH + 1)


def test_a_compatibility_form_is_folded():
    # Full-width `RFP` and the `fi` ligature, as pasted from a PDF.
    assert normalise_tag("\uff32\uff26\uff30 \ufb01nal").key == "rfp final"


def test_the_sharp_s_and_its_two_letters_are_one_tag():
    assert normalise_tag("Straße").key == normalise_tag("STRASSE").key


def test_different_words_stay_different_tags():
    assert normalise_tag("contrat").key != normalise_tag("contrats").key


@pytest.mark.parametrize("typed", ["", "   ", "\t\n"])
def test_an_empty_text_is_not_a_tag(typed: str):
    with pytest.raises(TagError):
        normalise_tag(typed)


def test_the_length_is_counted_on_the_label_once_trimmed():
    longest = "é" * TAG_MAX_LENGTH

    assert normalise_tag(f"  {longest}  ").label == longest
    with pytest.raises(TagError):
        normalise_tag(longest + "x")
