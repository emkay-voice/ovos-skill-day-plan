"""The plans apart from OpenVoiceOS: lines, times, finding them by voice."""
import datetime

from conftest import ROOT, load

from ovos_skill_day_plan.plans import (Plans, clock, fold, make_plan, next_time, picture_for,
                                       read_number, read_step, read_time, step_line)


def test_a_line_with_minutes():
    assert read_step("Børst tænder 2") == {"text": "Børst tænder", "minutes": 2}
    assert read_step("Brush teeth, 2 min") == {"text": "Brush teeth", "minutes": 2}
    assert read_step("Eat breakfast (15 minutes)") == {"text": "Eat breakfast", "minutes": 15}
    assert read_step("  Pack the bag  ") == {"text": "Pack the bag"}
    assert read_step("") is None
    assert read_step("10") == {"text": "10"}                     # a number alone is a step
    assert read_step("Read 999") == {"text": "Read 999"}         # too long to be minutes


def test_a_step_back_as_a_line():
    for line in ("Børst tænder 2", "Pak tasken"):
        assert step_line(read_step(line)) == line


def test_times():
    assert read_time("7.15") == "07:15"
    assert read_time("07:15") == "07:15"
    assert read_time("25:00") == read_time("seven") == ""


def test_next_time_keeps_to_the_days():
    monday_6 = datetime.datetime(2026, 12, 7, 6, 0, tzinfo=datetime.timezone.utc)
    weekdays = make_plan("morgen", at="07:15", days="weekdays")
    assert next_time(weekdays, monday_6) == monday_6.replace(hour=7, minute=15)
    friday_8 = datetime.datetime(2026, 12, 11, 8, 0, tzinfo=datetime.timezone.utc)
    assert next_time(weekdays, friday_8).date() == datetime.date(2026, 12, 14)        # Monday
    weekend = make_plan("weekend", at="09:00", days="weekend")
    assert next_time(weekend, monday_6).date() == datetime.date(2026, 12, 12)          # Saturday
    assert next_time(make_plan("no time"), monday_6) is None


def test_finding_a_plan_by_what_was_said(tmp_path):
    plans = Plans(tmp_path / "plans.json")
    plans.put(make_plan("morgenrutinen", "Sofie", ["Tag tøj på"]))
    plans.put(make_plan("morgenrutinen", "Emil", ["Tag tøj på"]))
    plans.put(make_plan("sengetid", "", ["Godnat"]))
    assert sorted(p["person"] for p in plans.find("morgenrutinen")) == ["Emil", "Sofie"]
    assert [p["person"] for p in plans.find("sofies morgenrutine", "start sofies morgenrutine")] == ["Sofie"]
    assert plans.find("morgen rutinen")[0]["name"] == "morgenrutinen"
    assert plans.find("sengetiden")[0]["name"] == "sengetid"
    assert plans.find("fodbold") == []
    # kept, and read again
    again = Plans(tmp_path / "plans.json")
    assert sorted(p["id"] for p in again.items) == ["emil-morgenrutinen", "sengetid", "sofie-morgenrutinen"]


def test_a_plan_is_replaced_by_name_and_person(tmp_path):
    plans = Plans(tmp_path / "plans.json")
    plans.put(make_plan("Sengetid", "Sofie", ["Godnat"]))
    plans.put(make_plan("sengetid", "sofie", ["Tag nattøj på", "Godnat"]))
    assert len(plans.items) == 1 and len(plans.items[0]["steps"]) == 2
    assert plans.delete("sofie-sengetid") and not plans.items


def test_finding_a_step(tmp_path):
    plan = make_plan("morgen", steps=["Tag tøj på", "Børst tænder 2", "Pak tasken"])
    plans = Plans(tmp_path / "plans.json")
    assert plans.find_step(plan, "børst tænder") == 1
    assert plans.find_step(plan, "tasken") == 2
    assert plans.find_step(plan, "fodbold") is None


def test_pictures_follow_the_words():
    pictures = load(ROOT / "locale" / "da-DK" / "dayplan.json")["pictures"]
    assert picture_for("Børst tænder", pictures) == "toothbrush"
    assert picture_for("Tag nattøj på", pictures) == "t-shirt"
    assert picture_for("Godnathistorie", pictures) == "open book"
    assert picture_for("Godnat", pictures) == "crescent moon"
    assert picture_for("Sluk spillet", pictures) == "video game"
    assert picture_for("Noget helt andet", pictures) is None


def test_numbers_in_words():
    da = load(ROOT / "locale" / "da-DK" / "dayplan.json")["numbers"]
    en = load(ROOT / "locale" / "en-US" / "dayplan.json")["numbers"]
    assert read_number("fem", da) == 5
    assert read_number("om et kvarter", da) == 15
    assert read_number("om en halv time", da) == 30
    assert read_number("10", da) == 10
    assert read_number("in half an hour", en) == 30
    assert read_number("in a quarter of an hour", en) == 15
    assert read_number("twenty five", en) == 25
    assert read_number("a while", en) is None


def test_clock_and_fold():
    assert clock(125) == "2:05" and clock(-3) == "0:00"
    assert fold("Sofies  Morgen-rutine!") == "sofies morgen rutine"
    assert fold("Børst tænder") == fold("børst tænder")


def test_a_step_can_name_a_teacher():
    assert read_step("Maths 15 teacher:math") == {"text": "Maths", "minutes": 15, "teacher": "math"}
    assert read_step("Læs teacher:reading 10") == {"text": "Læs", "minutes": 10, "teacher": "reading"}
    assert step_line({"text": "Maths", "minutes": 15, "teacher": "math"}) == "Maths 15 teacher:math"
    assert read_step(step_line(read_step("Maths 15 teacher:math"))) == read_step("Maths 15 teacher:math")
