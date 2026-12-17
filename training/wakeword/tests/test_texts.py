from felix_training_wakeword.designs import designs
from felix_training_wakeword.texts import CONFUSABLES, commands, held_out, lines, pool


def test_positives_say_the_word_alone_and_before_commands() -> None:
    said = lines("positive", ("Ф+еликс",), 200, pool(evals=False), seed=0)

    assert len(said) == 200
    assert all(line.phrase == "Феликс" and "Ф+еликс" in line.text for line in said)
    assert any(line.text == "Ф+еликс!" for line in said)
    assert any(line.text.startswith("Ф+еликс ") for line in said), "some run the command in"


def test_confusables_take_the_words_place() -> None:
    said = lines("confusable", CONFUSABLES["феликс"], 50, pool(evals=False), seed=0)

    assert {line.phrase for line in said} == set(CONFUSABLES["феликс"])
    assert not any("еликс" in line.text for line in said)


def test_commands_alone_name_nothing() -> None:
    said = lines("speech", (), 10, pool(evals=False), seed=0)

    assert all(line.phrase == "" and line.kind == "speech" for line in said)


def test_evals_hear_commands_training_doesnt() -> None:
    trained, evals = pool(evals=False), pool(evals=True)

    assert trained
    assert evals
    assert not set(trained) & set(evals)
    assert all(held_out(c) for _, c in evals)


def test_silero_gets_only_russian() -> None:
    assert {language for language, _ in pool(evals=False, english=False)} == {"ru"}


def test_commands_include_the_intent_evals() -> None:
    assert "который час" in commands()["ru"]


def test_designs_are_distinct_and_avoid_others() -> None:
    trained = designs(50, seed=0)
    held = designs(10, seed=1, avoid=frozenset(trained))

    assert len(set(trained)) == 50
    assert not set(held) & set(trained)
