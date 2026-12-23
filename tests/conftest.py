"""Shared fixtures. The package is installed (pip install -e .), so it is
imported as ovos_skill_day_plan."""
import datetime
import itertools
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# keep the tests' configuration and data out of the user's folders
_TMP = tempfile.mkdtemp(prefix="day-plan-tests-")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_TMP, "config")
os.environ["XDG_DATA_HOME"] = os.path.join(_TMP, "data")

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
# Danish first: it is the original the others are checked against
#: Emkay's languages (emkay-voice/design's languages.json) have every text. Other
#: languages come one file at a time from OVOS Localize, so they may be partial.
LANGS = ["da-DK", "ca-ES", "de-DE", "en-US", "es-ES", "eu-ES", "fr-FR", "gl-ES", "it-IT", "nb-NO", "nl-NL",
         "pt-BR", "pt-PT", "sv-SE"]
_ids = itertools.count(1)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class Clock:
    """A clock the tests move on by hand."""

    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make_skill(answers=None, hygge=False):
    from ovos_utils.fakebus import FakeBus
    from ovos_skill_day_plan import DayPlanSkill
    import ovos_skill_day_plan as package
    DayPlanSkill.__del__ = lambda self: None
    package.random.choice = lambda options: options[0]     # the first way of saying it
    s = DayPlanSkill(bus=FakeBus(), skill_id=f"ovos-skill-day-plan.test{next(_ids)}")
    s.said, s.pages, s.released, s.timers, s.sent = [], [], 0, [], []
    s.answers = list(answers or [])
    s.speak = lambda text, *a, **k: s.said.append(text)
    s.get_response = lambda dialog=None, *a, **k: (s.said.append(dialog), s.answers.pop(0) if s.answers else None)[1]
    s.gui.show_page = lambda page, **k: s.pages.append(page)

    def release():
        s.released += 1
    s.gui.release = release
    s._later = lambda seconds, fn, *args: s.timers.append((seconds, fn, args))
    s._clock = Clock()
    s._now = lambda: datetime.datetime(2026, 12, 7, 6, 0, tzinfo=datetime.timezone.utc)   # a Monday
    emit = s.bus.emit

    def sent(message):
        s.sent.append({"type": message.msg_type, "data": message.data})
        emit(message)
    s.bus.emit = sent

    def wait_for_response(message, reply_type=None, timeout=None):
        s.sent.append({"type": message.msg_type, "data": message.data})
        if hygge and message.msg_type == "ovos.hygge.show":
            from ovos_bus_client.message import Message
            return Message("ovos.hygge.show.response", {"shown": "aquarium"})
        return None
    s.bus.wait_for_response = wait_for_response
    return s


def run_timers(s, seconds=1.0, rounds=1):
    """Move the clock on and run what was waiting for it."""
    for _ in range(rounds):
        s._clock.t += seconds
        due, s.timers = s.timers, []
        for _, fn, args in due:
            fn(*args)


@pytest.fixture
def skill():
    s = make_skill()
    yield s
    s.shutdown()
