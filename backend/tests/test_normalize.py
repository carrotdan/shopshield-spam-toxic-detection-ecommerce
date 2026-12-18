"""Normalization cases from docs/03 §Normalization unit cases."""

from app.moderation.normalize import clean_text_v1, normalize
from app.moderation.patterns import PHONE_RE
from app.moderation.rules import digits_glued


def test_folded_norm_has_dm():
    views = normalize("Đ.M shop")
    assert "dm" in views.norm_text.split()


def test_spaced_single_letters_join():
    assert normalize("n g u").norm_text == "ngu"


def test_in_token_leet_applies():
    assert normalize("d1t").norm_text == "dit"


def test_repeat_collapse_forms():
    views = normalize("ngoooon")
    assert views.norm_text == "ngoon"
    assert views.norm_text_compact == "ngon"


def test_html_is_stripped_for_the_model_text():
    assert normalize("<p>Hàng ok</p>").model_text == "Hàng ok"


def test_zero_width_characters_are_removed():
    assert "\u200b" not in clean_text_v1("Hàng\u200bok")


def test_model_text_keeps_case_and_diacritics():
    assert clean_text_v1("Hàng  ĐẸP!!!!!!!") == "Hàng ĐẸP!!!"


def test_teencode_expands_whole_tokens():
    assert normalize("ko dc").norm_text == "khong duoc"


def test_spaced_digits_form_a_phone():
    glued = digits_glued("0 9 0 1 2 3 4 5 6 7")
    assert PHONE_RE.search(glued) is not None


def test_phone_in_plain_text_is_found():
    assert PHONE_RE.search("goi 0901234567 nhe") is not None


def test_emoji_only_text_is_empty():
    assert normalize("😀😀").is_empty is True
