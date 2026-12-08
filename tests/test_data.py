"""Every language has every text, with the same {fields} as the Danish,
and what the skill needs from the files is there."""
import re

import pytest
from conftest import LANGS, ROOT, load

from ovos_skill_day_plan.drawing import FEELINGS, has_picture
from ovos_skill_day_plan.plans import read_step

FIELD = re.compile(r"{(\w+)}")
DA = ROOT / "locale" / "da-DK"


def fields(text):
    if isinstance(text, list):
        found = {frozenset(FIELD.findall(t)) for t in text}
        assert len(found) == 1, f"variants with different fields: {text}"
        return set(next(iter(found)))
    return set(FIELD.findall(text))


def test_every_emkay_language():
    assert sorted(LANGS) == ["ca-ES", "da-DK", "de-DE", "en-US", "es-ES", "eu-ES", "fr-FR", "gl-ES",
                             "it-IT", "nb-NO", "nl-NL", "pt-BR", "pt-PT", "sv-SE"]


@pytest.mark.parametrize("lang", LANGS)
def test_dayplan_json(lang):
    da, own = load(DA / "dayplan.json"), load(ROOT / "locale" / lang / "dayplan.json")
    assert own.keys() == da.keys()
    for part in ("say", "screen", "days", "panel"):
        assert own[part].keys() == da[part].keys(), (lang, part)
        for key, text in da[part].items():
            assert fields(own[part][key]) == fields(text), (lang, part, key)
    assert own["feelings"].keys() == da["feelings"].keys() == {k for k, _ in FEELINGS}
    for key, feeling in own["feelings"].items():
        assert feeling["name"] and feeling["words"] and feeling["reply"], (lang, key)
    assert fields(own["of"]) == {"plan", "person"} and own["and"] and own["everyone"]
    assert own["pictures"].keys() == da["pictures"].keys()
    assert all(isinstance(v, int) and v > 0 for v in own["numbers"].values())
    assert len(own["examples"]) == len(da["examples"])
    for example in own["examples"]:
        steps = [read_step(line) for line in example["steps"]]
        assert example["name"] and all(steps), (lang, example)


def test_the_pictures_exist():
    for name in load(DA / "dayplan.json")["pictures"]:
        assert has_picture(name), name
    for _, picture in FEELINGS:
        assert has_picture(picture), picture


@pytest.mark.parametrize("lang", LANGS)
def test_intents_and_vocabulary(lang):
    folder = ROOT / "locale" / lang
    for suffix in ("intent", "voc"):
        names = sorted(p.name for p in DA.glob(f"*.{suffix}"))
        assert sorted(p.name for p in folder.glob(f"*.{suffix}")) == names, (lang, suffix)
        for name in names:
            lines = [x for x in (folder / name).read_text(encoding="utf-8").splitlines() if x.strip()]
            assert lines, (lang, name)
            if suffix == "intent":
                da_fields = set(FIELD.findall((DA / name).read_text(encoding="utf-8")))
                own = set(FIELD.findall("\n".join(lines)))
                assert own <= da_fields and bool(own) == bool(da_fields), (lang, name, own)


@pytest.mark.parametrize("lang", LANGS)
def test_skill_json(lang):
    skill = load(ROOT / "locale" / lang / "skill.json")
    assert skill["skill_id"] == "ovos-skill-day-plan.emkay-voice"
    assert skill["author"] == "emkay-voice" and skill["license"] == "Apache-2.0"
    assert skill["name"] and skill["description"] and len(skill["examples"]) >= 5
    assert "emkay" in skill["tags"]
    assert skill["icon"].endswith("/ovos-skill-day-plan/main/icon.png")


def _labels(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("title", "heading", "text", "label", "hint", "meta", "empty", "done", "confirm") \
                    and isinstance(value, str) and value.startswith("dayplan."):
                yield value
            yield from _labels(value)
    elif isinstance(node, list):
        for item in node:
            yield from _labels(item)


@pytest.mark.parametrize("lang", LANGS)
def test_control_panel_texts(lang):
    page = load(ROOT / "controlpanel.json")
    own = load(ROOT / "locale" / lang / "controlpanel.json")
    da = load(DA / "controlpanel.json")
    for label in _labels(page):
        assert own.get(label), (lang, label)
    for key, text in da.items():
        if key.startswith("dayplan."):
            assert fields(own[key]) == fields(text), (lang, key)
