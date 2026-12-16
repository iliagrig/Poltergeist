from felix_training_wakeword.spelling import MOST, bare, candidates, latin


def test_stress_marks_are_for_silero_only() -> None:
    assert bare("Ф+еликс") == "Феликс"


def test_the_plainest_transliteration_comes_first() -> None:
    assert latin("Ф+еликс")[:2] == ["feliks", "felix"]


def test_transliterations_cover_how_people_spell_a_hard_e() -> None:
    assert {"polter", "poltehr", "polteur"} <= set(latin("П+олтэр"))


def test_the_word_as_written_is_tried_first() -> None:
    assert candidates("Ф+еликс")[0] == "феликс"


def test_candidates_stay_few() -> None:
    assert len(candidates("Х+ухуфэкс")) <= MOST  # noqa: RUF001 - Cyrillic


def test_a_latin_word_stays_itself() -> None:
    assert candidates("Jarvis") == ["jarvis"]
