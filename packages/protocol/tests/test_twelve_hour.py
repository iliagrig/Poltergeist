from pydantic import BaseModel

from felix_protocol import TwelveHour


class Alarm(BaseModel):
    twelve_hour: TwelveHour = False


def test_a_twelve_hour_flag_names_its_parser() -> None:
    schema = Alarm.model_json_schema()["properties"]["twelve_hour"]
    assert (schema["type"], schema["format"]) == ("boolean", "twelve_hour")
    assert "sooner" in schema["description"]
