# Copyright 2026 emkay-voice
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""The plans themselves, apart from OpenVoiceOS: what a plan is, how it is
kept, found by what someone says, and how a step's line is read.

A plan is a dict:

    {"id": "sofie-morgenrutinen", "name": "Morgenrutinen", "person": "Sofie",
     "at": "07:15", "days": "weekdays",
     "steps": [{"text": "Børst tænder", "minutes": 2}, {"text": "Tag tøj på"}]}

`person` may be empty (a plan for everyone), `at` too (started by voice or
from the control panel only). Nothing else is kept about anyone.
"""
import datetime
import difflib
import json
import re
import unicodedata
from pathlib import Path

DAYS = ("all", "weekdays", "weekend")
MAX_STEPS = 30
MAX_TEXT = 80
MAX_MINUTES = 180

#: "Brush teeth 2", "Brush teeth, 2 min", "Brush teeth (2 minutes)"
_MINUTES = re.compile(r"^(.*?)[\s,(]+(\d{1,3})\s*[^\d\s)]*\)?\.?\s*$")
#: "Maths 15 teacher:math": the step is a lesson with that teacher (#1)
_TEACHER = re.compile(r"\s*\bteacher:([a-z0-9_-]+)\b", re.I)
_TIME = re.compile(r"^\s*(\d{1,2})[:.](\d{2})\s*$")


def fold(text):
    """Lower case, no accents, only letters, digits and single spaces:
    what two ways of saying a name are compared on."""
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


def slug(*parts):
    return "-".join(p for p in (fold(x).replace(" ", "-") for x in parts) if p) or "plan"


def clean_text(text):
    return " ".join(str(text or "").split())[:MAX_TEXT]


def read_step(line):
    """One line of a plan, as written in the control panel: the step and,
    when the line ends in a number, its minutes."""
    line = clean_text(line)
    if not line:
        return None
    teacher = _TEACHER.search(line)
    if teacher:
        line = clean_text(_TEACHER.sub("", line))
        if not line:
            return None
    step = {"text": line}
    match = _MINUTES.match(line)
    if match and match.group(1).strip():
        minutes = int(match.group(2))
        if 0 < minutes <= MAX_MINUTES:
            step = {"text": match.group(1).strip(" ,-"), "minutes": minutes}
    if teacher:
        step["teacher"] = teacher.group(1).lower()
    return step


def step_line(step):
    """The other way: a step as a line in the control panel."""
    line = f'{step["text"]} {step["minutes"]}' if step.get("minutes") else step["text"]
    return f'{line} teacher:{step["teacher"]}' if step.get("teacher") else line


def read_time(text):
    """"07:15" or "7.15" -> "07:15"; anything else -> ""."""
    match = _TIME.match(str(text or ""))
    if not match:
        return ""
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return ""
    return f"{hour:02d}:{minute:02d}"


def runs_on(plan, day):
    """Is a plan with a time meant for this date?"""
    days = plan.get("days") or "all"
    weekend = day.weekday() >= 5
    return days == "all" or (days == "weekend") == weekend


def next_time(plan, now):
    """The next moment a plan with a time starts, after `now`; or None."""
    at = read_time(plan.get("at"))
    if not at:
        return None
    hour, minute = map(int, at.split(":"))
    for days_ahead in range(8):
        day = (now + datetime.timedelta(days=days_ahead)).date()
        when = datetime.datetime.combine(day, datetime.time(hour, minute), tzinfo=now.tzinfo)
        if when > now and runs_on(plan, day):
            return when
    return None


def make_plan(name, person="", steps=(), at="", days="all"):
    plan = {"name": clean_text(name), "person": clean_text(person),
            "at": read_time(at), "days": days if days in DAYS else "all",
            "steps": [s for s in (read_step(x) if isinstance(x, str) else x for x in steps) if s][:MAX_STEPS]}
    plan["id"] = slug(plan["person"], plan["name"])
    return plan


class Plans:
    """The house's plans, kept in one JSON file."""

    def __init__(self, path):
        self.path = Path(path)
        self.items = []
        self.load()

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.items = [p for p in data if isinstance(p, dict) and p.get("name") and p.get("id")]
            return True
        except FileNotFoundError:
            self.items = []
            return False
        except Exception:
            self.items = []
            return True

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def get(self, plan_id):
        return next((p for p in self.items if p["id"] == plan_id), None)

    def put(self, plan):
        """Add a plan, or replace the one with the same name and person."""
        self.items = [p for p in self.items if p["id"] != plan["id"]]
        self.items.append(plan)
        self.save()
        return plan

    def delete(self, plan_id):
        before = len(self.items)
        self.items = [p for p in self.items if p["id"] != plan_id]
        if len(self.items) != before:
            self.save()
            return True
        return False

    def persons(self):
        return sorted({p["person"] for p in self.items if p.get("person")}, key=fold)

    # -- finding a plan by what was said ---------------------------------------

    def person_in(self, utterance):
        """A person named in what was said ("Sofie's morning routine" names
        Sofie): the longest name that begins a word of it."""
        words = fold(utterance).split()
        found = [p for p in self.persons()
                 if any(w.startswith(fold(p)) for w in words) and len(fold(p)) >= 2]
        return max(found, key=lambda p: len(fold(p)), default="")

    def find(self, name, utterance=""):
        """The plans whose name matches `name` (the part of what was said that
        names the plan), best first; narrowed to the person named, if one is."""
        said = fold(name)
        if not said:
            return []
        person = self.person_in(utterance or name)
        if person:
            said = " ".join(w for w in said.split() if not w.startswith(fold(person))) or said
        scored = []
        for plan in self.items:
            own = fold(plan["name"])
            if not own:
                continue
            if own == said:
                score = 1.0
            elif own in said or said in own:
                score = 0.9
            else:
                score = difflib.SequenceMatcher(None, own, said).ratio()
            if score >= 0.75:
                scored.append((score, plan))
        if person:
            mine = [(s, p) for s, p in scored if fold(p.get("person")) == fold(person)]
            scored = mine or scored
        scored.sort(key=lambda sp: -sp[0])
        best = scored[0][0] if scored else 0
        return [p for s, p in scored if s >= best - 0.05]

    def find_step(self, plan, text):
        """The step of a plan that `text` names, or None."""
        said = fold(text)
        best, found = 0.0, None
        for i, step in enumerate(plan["steps"]):
            own = fold(step["text"])
            score = 1.0 if own == said else 0.9 if (own in said or said in own) and said else \
                difflib.SequenceMatcher(None, own, said).ratio()
            if score > best:
                best, found = score, i
        return found if best >= 0.7 else None


def picture_for(text, pictures):
    """The picture for a step: the first picture with a word the step's text
    has (pictures: {"toothbrush": ["teeth", "tooth"], ...}, in the step's
    language), or None."""
    said = fold(text)
    words = said.split()
    for name, keys in pictures.items():
        for key in keys:
            key = fold(key)
            if not key:
                continue
            if (" " in key and key in said) or any(w.startswith(key) for w in words):
                return name
    return None


def clock(seconds):
    """Seconds left as the screen shows them: 4:05, or 0:59."""
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60}:{seconds % 60:02d}"


def read_number(text, numbers):
    """The first number in `text`: digits, or a word from `numbers`
    ({"five": 5, ...}, in the language spoken)."""
    match = re.search(r"\d{1,3}", str(text or ""))
    if match:
        return int(match.group(0))
    words = fold(text).split()
    folded = {fold(k): v for k, v in numbers.items()}
    # the longest first: "half an hour" before "an hour", "twenty five" before "five"
    for i in range(len(words)):
        for n in (4, 3, 2, 1):
            phrase = " ".join(words[i:i + n])
            if len(words[i:i + n]) == n and phrase in folded:
                return folded[phrase]
    return None
