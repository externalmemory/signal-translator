import pytest

from signal_translator.echo import Speech, remove

OUT = "The meeting is on Thursday the fourteenth of March at half past three"  # 13 words
PLAYED = Speech(OUT, 100.0, 5.2)


@pytest.mark.parametrize("text, start, seconds, rest", [
    (OUT, 100.5, 5.2, ""),
    ("The meeting is on thirsty the fourteenth of march at half has three", 100.8, 5.2, ""),
    ("the fourteenth of March at half past three.", 102.6, 3.2, ""),  # Only the end came back.
    (OUT + ". Хорошо, я приду вовремя", 100.5, 7.0, "Хорошо, я приду вовремя"),
])
def test_an_echo_is_removed(text, start, seconds, rest):
    assert remove(Speech(text, start, seconds), PLAYED) == rest


@pytest.mark.parametrize("text, start, seconds", [
    (OUT, 106.0, 5.2),  # Someone repeats it to confirm.
    ("Is the meeting on Thursday or on Friday this week?", 105.8, 3.0),
    ("Я не смогу прийти на эту встречу", 101.0, 3.0),
    ("Can you tell me the address of the office?", 101.0, 3.0),
    ("...", 101.0, 1.0),
])
def test_people_are_not_mistaken_for_an_echo(text, start, seconds):
    assert remove(Speech(text, start, seconds), PLAYED) is None


def test_a_short_echo_is_told_from_a_short_answer():
    yes = Speech("Yes.", 100.0, 0.6)
    assert remove(Speech("Yes", 100.5, 0.6), yes) == ""
    assert remove(Speech("Yes", 102.0, 0.6), yes) is None


def test_a_common_word_does_not_stretch_the_echo():
    text = "Он не заказал материалы, так что нам придется найти другого"
    rest = "Если бы мы знали, что дорогу перекроют, мы бы выехали раньше"
    played = Speech(text, 100.0, 4.0)
    heard = Speech("Он не заказал материалы. " + rest, 100.5, 7.0)
    assert remove(heard, played) == rest


def test_a_piece_of_the_echo_out_of_order_is_removed():
    played = Speech("Он не заказал материалы, так что придется найти кого-то другого", 100.0, 4.0)
    rest = "Если бы нас предупредили, мы бы выехали раньше."
    heard = Speech(f"Он не заказал материалы. {rest} Придётся найти кого-то другого.", 100.5, 7.0)
    assert remove(heard, played) == rest
