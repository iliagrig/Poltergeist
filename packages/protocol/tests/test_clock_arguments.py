from pydantic import BaseModel

from felix_protocol import TwelveHour, Weekdays


class Alarm(BaseModel):
    twelve_hour: TwelveHour = False


def test_a_twelve_hour_flag_names_its_parser() -> None:
    schema = Alarm.model_json_schema()["properties"]["twelve_hour"]
    assert (schema["type"], schema["format"]) == ("boolean", "twelve_hour")
    assert "sooner" in schema["description"]


class Repeating(BaseModel):
    days: Weekdays = frozenset()


def test_weekdays_are_written_monday_first_and_name_their_parser() -> None:
    days = Repeating(days=frozenset({"sunday", "monday", "wednesday"}))
    assert days.model_dump(mode="json") == {"days": ["monday", "wednesday", "sunday"]}
    schema = Repeating.model_json_schema()
    assert schema["properties"]["days"]["format"] == "weekdays"
    assert schema["$defs"]["Weekday"]["enum"][0] == "monday"
