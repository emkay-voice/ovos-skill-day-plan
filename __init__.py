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

"""Day plan: the day's routines on the screen, one step at a time.

A plan is a routine - the morning, after school, bedtime - with its steps,
each with a picture and, if it likes, minutes. The assistant says the step,
the screen shows it, and "done" moves on. It warns before a change ("in five
minutes we turn off the game") with a countdown on the screen, gives a break
when someone needs one, and helps put a feeling into words. For every family:
nothing in it is about a diagnosis, and nothing said about feelings is kept.
Made for Emkay, works on any OpenVoiceOS. See README.md.
"""
import base64
import datetime
import random
import threading
import time
from pathlib import Path

from ovos_bus_client.message import Message
from ovos_utils import classproperty
from ovos_utils.process_utils import RuntimeRequirements
from ovos_workshop.decorators import intent_handler

try:
    from ovos_workshop.skills.converse import ConversationalSkill
except ImportError:                                  # older ovos-workshop
    from ovos_workshop.skills import OVOSSkill as ConversationalSkill

from . import drawing
from .plans import (Plans, clock, fold, make_plan, next_time, picture_for,
                    read_number, read_step, step_line)

BUS = "ovos.day_plan."
DEFAULTS = {
    "show_pictures": True,
    "break_minutes": 5,
    "warn_minute": True,
    "use_hygge": True,
    "use_helpers": True,
}
#: how often the screen and the clocks are looked at while something counts down
TICK_SECONDS = 1.0
#: say "one minute left" only for a step or a warning at least this long
MINUTE_NOTE_FROM = 3 * 60
#: how long "all done" stays on the screen
DONE_SECONDS = 8.0
#: while a plan runs, what is said goes to it first; renewed this often
KEEP_ACTIVE_SECONDS = 60.0
COMMANDS = ("done", "again", "back", "skip", "pause", "resume", "left")
MAX_WARN_MINUTES = 180


class DayPlanSkill(ConversationalSkill):

    @classproperty
    def runtime_requirements(self):
        # everything is on the device
        return RuntimeRequirements(
            internet_before_load=False, network_before_load=False,
            requires_internet=False, requires_network=False,
            no_internet_fallback=True, no_network_fallback=True)

    def __init__(self, *args, **kwargs):
        # before OVOSSkill's own setup: OVOS may ask can_converse early
        self._run = None              # the plan running now
        self._warning = None          # a warning counting down
        self._break = None            # a break going on
        self._feelings = False        # the feelings are on the screen
        self._lock = threading.RLock()
        self._tick_id = 0
        self._ticking = False
        self._gui_shown = False
        self._last_svg = None
        self._hygge = False           # the hygge skill shows the break
        self._helpers = {}            # picture -> a skill that helps with such a step
        self._timed = set()           # names of the scheduled starts
        self._clock = time.monotonic
        self._now = lambda: datetime.datetime.now().astimezone()
        self.plans = None
        super().__init__(*args, **kwargs)

    def initialize(self):
        path = Path(self.file_system.path) / "plans.json"
        self.plans = Plans(path)
        if not path.exists():
            self._add_examples()
        for msg_type, handler in (("plans", self.handle_panel_plans),
                                  ("start", self.handle_panel_start),
                                  ("delete", self.handle_panel_delete),
                                  ("save", self.handle_panel_save),
                                  ("status", self.handle_panel_status),
                                  ("stop", self.handle_panel_stop)):
            self.add_event(BUS + msg_type, handler)
        # other skills that help with a step (the tooth teacher's brushing buddy
        # for "brush teeth"): they say so, and are asked again when we start
        self.add_event(BUS + "helper.register", self.handle_helper_register)
        self.bus.emit(Message(BUS + "helpers.ping"))
        self._schedule_plans()

    def _add_examples(self):
        """A first morning and bedtime, so there is something to start and to
        change: they are ordinary plans, and may be changed or deleted."""
        try:
            for example in self._texts().get("examples", []):
                self.plans.items.append(make_plan(example["name"], steps=example["steps"]))
            self.plans.save()
        except Exception:
            self.log.exception("Day plan: could not add the example plans")

    # -- settings and language ---------------------------------------------

    def _setting(self, key):
        return self.settings.get(key, DEFAULTS[key])

    def _flag(self, key):
        value = self._setting(key)
        if isinstance(value, str):
            return value.strip().lower() not in ("false", "0", "no", "off", "")
        return bool(value)

    def _minutes_setting(self, key, low, high):
        try:
            return int(max(low, min(high, float(self._setting(key)))))
        except (TypeError, ValueError):
            return DEFAULTS[key]

    def _texts(self):
        return self.resources.load_json_file("dayplan.json")

    def _line(self, key, **values):
        text = self._texts()["say"][key]
        if isinstance(text, list):
            text = random.choice(text)
        return text.format(**values)

    def _say(self, key, wait=False, **values):
        self.speak(self._line(key, **values), wait=wait)

    def _join(self, items):
        items = [str(i) for i in items]
        if len(items) < 2:
            return "".join(items)
        return f'{", ".join(items[:-1])} {self._texts()["and"]} {items[-1]}'

    def _title(self, plan):
        name = plan["name"][:1].upper() + plan["name"][1:]
        if plan.get("person"):
            return self._texts()["of"].format(plan=name, person=plan["person"])
        return name

    def _when(self, plan):
        texts = self._texts()
        if not plan.get("at"):
            return texts["panel"]["by_voice"]
        return f'{plan["at"]}, {texts["days"][plan.get("days") or "all"]}'

    # -- starting a plan --------------------------------------------------------

    def _choose(self, found, plan_name):
        """One plan of several with the same name: ask whose."""
        persons = [p["person"] or self._texts()["everyone"] for p in found]
        answer = self.get_response(self._line("which_person", plan=plan_name, persons=self._join(persons)))
        if not answer:
            return None
        person = fold(answer)
        for plan in found:
            if plan["person"] and fold(plan["person"]) in person:
                return plan
        return next((p for p in found if not p["person"]), None)

    def _plan_named(self, message, ask=True):
        name = message.data.get("plan") or ""
        utterance = message.data.get("utterance") or ""
        found = self.plans.find(name or utterance, utterance)
        if not found:
            if not self.plans.items:
                self._say("no_plans")
            else:
                self._say("unknown_plan", plan=name or utterance)
            return None
        if len(found) == 1 or not ask:
            return found[0]
        return self._choose(found, found[0]["name"])

    def _start(self, plan, why="asked"):
        if not plan["steps"]:
            self._say("empty_plan", plan=self._title(plan))
            return
        with self._lock:
            self._feelings = False
            self._run = {"plan": plan, "i": 0, "step_at": self._clock(), "paused": None,
                         "said_up": False, "said_minute": False, "active_at": self._clock()}
            self.bus.emit(Message(BUS + "started", {"plan": plan["id"], "why": why}))
            key = "time_for" if why == "time" else "starting"
            if plan.get("person"):
                key += "_person"
            self._say(key, plan=plan["name"], person=plan.get("person", ""), count=len(plan["steps"]))
            self._say_step("first")
            self._keep_active()
            self._draw()
            self._tick_soon()

    def _step(self):
        run = self._run
        return run["plan"]["steps"][run["i"]] if run and run["i"] < len(run["plan"]["steps"]) else None

    def _say_step(self, intro):
        """Say the step now: what comes, and its minutes."""
        run, step = self._run, self._step()
        if step is None:
            return
        if intro == "first":
            key = "first_step"
        elif run["i"] == len(run["plan"]["steps"]) - 1:
            key = "last_step"
        else:
            key = intro
        self._say(key, step=step["text"])
        if step.get("minutes"):
            self._say("step_minutes", minutes=step["minutes"])
        self.bus.emit(Message(BUS + "step", {"plan": run["plan"]["id"], "index": run["i"],
                                             "count": len(run["plan"]["steps"]), "step": step["text"],
                                             "minutes": step.get("minutes")}))
        self._helper_start()

    def _go(self, to, intro):
        """Move to step `to`, or finish when it is past the last."""
        run = self._run
        self._helper_stop()
        run.update(i=to, step_at=self._clock(), paused=None, said_up=False, said_minute=False)
        if to >= len(run["plan"]["steps"]):
            self._finish()
            return
        self._say_step(intro)
        self._keep_active()
        self._draw()
        self._tick_soon()

    def _finish(self):
        plan = self._run["plan"]
        self._say("all_done_person" if plan.get("person") else "all_done", person=plan.get("person", ""))
        self.bus.emit(Message(BUS + "ended", {"plan": plan["id"], "completed": True}))
        self._draw()
        self._later(DONE_SECONDS, self._after_done, plan["id"])

    def _after_done(self, plan_id):
        with self._lock:
            if self._run and self._run["plan"]["id"] == plan_id and self._run["i"] >= len(self._run["plan"]["steps"]):
                self._run = None
                self._draw()

    def _step_left(self):
        """Seconds left of a timed step, and its whole length; or (None, None)."""
        step = self._step()
        if not step or not step.get("minutes"):
            return None, None
        total = step["minutes"] * 60
        at = self._run["paused"] or self._clock()
        return total - (at - self._run["step_at"]), total

    # -- other skills that help with a step ------------------------------------
    #
    # A skill can help with a kind of step: the tooth teacher's brushing buddy
    # with "brush teeth". It registers for one of the step pictures (picked
    # from the step's words, in every language) with the messages that start
    # and stop it, and the one it sends when it is done:
    #
    #   ovos.day_plan.helper.register {"id", "picture": "toothbrush",
    #       "start": "ovos.tooth_teacher.brush.start", "stop": "...brush.stop",
    #       "ended": "ovos.tooth_teacher.brush.ended"}
    #
    # When a plan reaches such a step, Day Plan sends `start` with
    # {"source": "day_plan", "plan", "index"}, leaves the screen to the
    # helper, and goes on by itself when `ended` comes back with
    # "completed": true (else it shows the step again). "Done" or "skip"
    # meanwhile stop the helper. Off with the setting "use_helpers".

    def handle_helper_register(self, message):
        data = dict(message.data or {})
        if data.get("picture") and data.get("start") and data.get("ended"):
            self._helpers[data["picture"]] = data

    def _helper_for(self, step):
        if not step or not self._flag("use_helpers"):
            return None
        if step.get("teacher"):
            # "Maths 15 teacher:math": a lesson with that teacher for the
            # plan's person; teacher-core says when it is over (#1)
            tid = step["teacher"]
            person = ((self._run or {}).get("plan") or {}).get("person") or ""
            return {"id": f"teacher:{tid}", "start": f"ovos.teacher.{tid}.request",
                    "stop": f"ovos.teacher.{tid}.stop", "ended": f"ovos.teacher.{tid}.request.done",
                    "data": {"mode": "lesson", **({"learner": person} if person else {})}}
        return self._helpers.get(picture_for(step["text"], self._texts()["pictures"]))

    def _helper_start(self):
        run, step = self._run, self._step()
        helper = self._helper_for(step)
        if not run or not helper:
            return
        run["helper"] = helper
        index = run["i"]

        def ended(message):
            if (message.data or {}).get("source") != "day_plan":
                return
            self.bus.remove(helper["ended"], ended)
            self._helper_ended(index, bool((message.data or {}).get("completed")))

        run["helper_ended"] = ended
        self.bus.on(helper["ended"], ended)
        self._draw()              # the helper's screen, not ours
        self.bus.emit(Message(helper["start"], {**(helper.get("data") or {}),
                                                "source": "day_plan", "plan": run["plan"]["id"], "index": index}))

    def _helper_ended(self, index, completed):
        with self._lock:
            run = self._run
            if not run or run["i"] != index or not run.get("helper"):
                return
            run["helper"] = None
            run.pop("helper_ended", None)
            if completed:
                self._go(index + 1, "next_step")
            else:
                run["step_at"] = self._clock()
                self._draw()
                self._tick_soon()

    def _helper_stop(self):
        """The plan moves on (or stops) while a helper still runs: stop it."""
        run = self._run
        helper = run.pop("helper", None) if run else None
        if not helper:
            return
        ended = run.pop("helper_ended", None)
        if ended:
            self.bus.remove(helper["ended"], ended)
        if helper.get("stop"):
            self.bus.emit(Message(helper["stop"], {"source": "day_plan"}))

    def _helping(self):
        return bool(self._run and self._run.get("helper"))

    # -- what you can say ----------------------------------------------------

    @intent_handler("start.intent")
    def handle_start(self, message):
        """"Start the morning routine", "Sofie's bedtime"."""
        plan = self._plan_named(message)
        if plan:
            self._start(plan)

    @intent_handler("show.intent")
    def handle_show(self, message):
        """"What is in the morning routine?" - the steps, read out."""
        plan = self._plan_named(message, ask=False)
        if not plan:
            return
        if not plan["steps"]:
            self._say("empty_plan", plan=self._title(plan))
            return
        self._say("plan_steps", plan=self._title(plan), count=len(plan["steps"]),
                  steps=self._join(s["text"] for s in plan["steps"]))

    @intent_handler("list.intent")
    def handle_list(self, message):
        """"Which plans do we have?\""""
        if not self.plans.items:
            self._say("no_plans")
            return
        self._say("plans_list", plans=self._join(self._title(p) for p in self.plans.items))

    @intent_handler("add.intent")
    def handle_add(self, message):
        """"Add brushing teeth to the morning routine" - a new plan, if there is
        none of that name."""
        text = read_step(message.data.get("step") or "")
        name = message.data.get("plan") or ""
        if not text or not name.strip():
            self._say("not_understood")
            return
        found = self.plans.find(name, message.data.get("utterance") or "")
        if found:
            plan = found[0] if len(found) == 1 else self._choose(found, found[0]["name"])
            if not plan:
                return
            plan["steps"].append(text)
            self.plans.put(plan)
            self._say("added", step=text["text"], plan=self._title(plan))
        else:
            plan = self.plans.put(make_plan(name, steps=[text]))
            self._say("created", step=text["text"], plan=self._title(plan))
        self._redraw_if_running(plan)

    @intent_handler("remove.intent")
    def handle_remove(self, message):
        """"Take brushing teeth off the morning routine\""""
        plan = self._plan_named(message)
        if not plan:
            return
        step = message.data.get("step") or ""
        i = self.plans.find_step(plan, step)
        if i is None:
            self._say("not_in_plan", step=step, plan=self._title(plan))
            return
        removed = plan["steps"].pop(i)
        self.plans.put(plan)
        self._say("removed", step=removed["text"], plan=self._title(plan))
        self._redraw_if_running(plan, removed_at=i)

    def _redraw_if_running(self, plan, removed_at=None):
        with self._lock:
            run = self._run
            if not run or run["plan"]["id"] != plan["id"]:
                return
            run["plan"] = plan
            if removed_at is not None and removed_at < run["i"]:
                run["i"] -= 1
            if run["i"] >= len(plan["steps"]):
                self._finish()
            else:
                self._draw()

    @intent_handler("warn.intent")
    def handle_warn(self, message):
        """"In five minutes we turn off the game" - a countdown on the screen,
        a word when one minute is left, and one when it is time."""
        numbers = self._texts()["numbers"]
        minutes = read_number(message.data.get("minutes"), numbers) \
            or read_number(message.data.get("utterance"), numbers)
        if not minutes:
            answer = self.get_response(self._line("how_long"))
            minutes = read_number(answer, numbers)
            if not minutes:
                return
        minutes = max(1, min(MAX_WARN_MINUTES, minutes))
        what = " ".join((message.data.get("what") or "").split())
        with self._lock:
            self._warning = {"what": what, "until": self._clock() + minutes * 60,
                             "total": minutes * 60, "said_minute": False}
            self._say("warn_set" if what else "warn_set_plain", minutes=minutes, what=what)
            self.bus.emit(Message(BUS + "warning", {"minutes": minutes, "what": what, "state": "set"}))
            self._draw()
            self._tick_soon()

    @intent_handler("break.intent")
    def handle_break(self, message):
        """"I need a break": a calm screen - the fish, if the hygge skill is
        there - and a word when the break is over. A plan running waits."""
        numbers = self._texts()["numbers"]
        minutes = read_number(message.data.get("minutes"), numbers) \
            or self._minutes_setting("break_minutes", 1, 60)
        minutes = max(1, min(60, minutes))
        self._begin_break(minutes)

    def _begin_break(self, minutes):
        with self._lock:
            run = self._run
            if run and run["paused"] is None:
                run["paused"] = self._clock()
            self._break = {"until": self._clock() + minutes * 60, "total": minutes * 60,
                           "plan": bool(run)}
            self._feelings = False
        self._say("break_start", wait=True, minutes=minutes)
        self.bus.emit(Message(BUS + "break", {"minutes": minutes, "state": "started"}))
        self._hygge = self._show_hygge()
        with self._lock:
            self._draw()
            self._tick_soon()

    def _show_hygge(self):
        """Ask the hygge skill to show the aquarium; True if it does."""
        if not self._flag("use_hygge"):
            return False
        answer = self.bus.wait_for_response(Message("ovos.hygge.show", {"id": "aquarium"}),
                                            "ovos.hygge.show.response", timeout=1.5)
        return bool(answer and not answer.data.get("error"))

    def _end_break(self, early=False):
        with self._lock:
            brk, self._break = self._break, None
            if brk is None:
                return
            if self._hygge:
                self.bus.emit(Message("ovos.hygge.hide", {}))
                self._hygge = False
            self.bus.emit(Message(BUS + "break", {"state": "ended", "early": early}))
            step = self._step() if brk["plan"] else None
            if step:
                self._say("break_over_plan", step=step["text"])
                self._keep_active()
            elif not early:
                self._say("break_over")
            self._draw()

    @intent_handler("feelings.intent")
    def handle_feelings(self, message):
        """"I want to say how I feel": the feelings with their faces, to pick
        one. The answer is said back and never kept."""
        texts = self._texts()["feelings"]
        names = {key: texts[key]["name"] for key, _ in drawing.FEELINGS}
        with self._lock:
            self._feelings = True
            self._draw(names=names)
        answer = self.get_response(self._line("feelings_ask"))
        # the first feeling with a word the answer has (as a step finds its picture)
        feeling = picture_for(answer, {key: texts[key]["words"] for key, _ in drawing.FEELINGS}) if answer else None
        if feeling:
            reply = texts[feeling]["reply"]
            self.speak(random.choice(reply) if isinstance(reply, list) else reply)
        else:
            self._say("feelings_unsure")
        with self._lock:
            self._feelings = False
            self._draw()

    # -- while a plan runs: "done", "what now", "back", "pause" ...------------

    def _command(self, utterance):
        for name in COMMANDS:
            if self.voc_match(utterance, name):
                return name
        return None

    def can_converse(self, message=None):
        if message is None or not (self._run or self._break):
            return False
        return any(self._command(u) for u in message.data.get("utterances") or [])

    def converse(self, message=None):
        if message is None:
            return False
        for utterance in message.data.get("utterances") or []:
            command = self._command(utterance)
            if command and self._do(command):
                return True
        return False

    def _do(self, command):
        with self._lock:
            if self._break:
                if command in ("resume", "done"):
                    self._end_break(early=True)
                    return True
                return False
            run = self._run
            if not run or run["i"] >= len(run["plan"]["steps"]):
                return False
            if command == "done" and run["paused"] is not None:
                command = "resume"                     # "ready" after a pause goes on
            if command == "done":
                self._go(run["i"] + 1, "next_step")
            elif command == "skip":
                self._go(run["i"] + 1, "skipped")
            elif command == "back":
                if run["i"] == 0:
                    self._say_step("again")
                else:
                    self._go(run["i"] - 1, "back")
            elif command == "again":
                self._say_step("again")
            elif command == "pause":
                if run["paused"] is None:
                    run["paused"] = self._clock()
                self._say("paused")
                self._draw()
            elif command == "resume":
                if run["paused"] is not None:
                    run["step_at"] += self._clock() - run["paused"]
                    run["paused"] = None
                self._say_step("resumed")
                self._draw()
                self._tick_soon()
            elif command == "left":
                left = len(run["plan"]["steps"]) - run["i"]
                seconds, _ = self._step_left()
                self._say("steps_left" if left > 1 else "one_left", count=left)
                if seconds is not None and seconds > 0:
                    self._say("time_left", time=clock(seconds))
            self._keep_active()
            return True

    def _keep_active(self):
        """What is said goes to the plan first while it runs."""
        if self._run:
            self._run["active_at"] = self._clock()
        activate = getattr(self, "activate", None)
        if activate:
            try:
                activate()
            except Exception:
                pass

    # -- the clock: countdowns, words on time, the screen ---------------------

    def _later(self, seconds, fn, *args):
        timer = threading.Timer(seconds, fn, args)
        timer.daemon = True
        timer.start()

    def _tick_soon(self):
        if not self._ticking:
            self._ticking = True
            self._tick_id += 1
            self._later(TICK_SECONDS, self._tick, self._tick_id)

    def _tick(self, tick_id):
        with self._lock:
            if tick_id != self._tick_id:
                return
            self._ticking = False
            now = self._clock()
            if self._break and now >= self._break["until"]:
                self._end_break()
            warning = self._warning
            if warning:
                left = warning["until"] - now
                if left <= 0:
                    self._warning = None
                    what = warning["what"]
                    self._say("warn_now" if what else "warn_now_plain", what=what)
                    self.bus.emit(Message(BUS + "warning", {"what": what, "state": "now"}))
                elif (left <= 60 and not warning["said_minute"] and warning["total"] >= MINUTE_NOTE_FROM
                      and self._flag("warn_minute")):
                    warning["said_minute"] = True
                    what = warning["what"]
                    self._say("warn_minute" if what else "warn_minute_plain", what=what)
            run = self._run
            if run and run["i"] < len(run["plan"]["steps"]) and not self._break and not run.get("helper"):
                left, total = self._step_left()
                if left is not None and run["paused"] is None:
                    if left <= 0 and not run["said_up"]:
                        run["said_up"] = True
                        self._say("time_up", step=self._step()["text"])
                    elif (0 < left <= 60 and not run["said_minute"] and total >= MINUTE_NOTE_FROM
                          and self._flag("warn_minute")):
                        run["said_minute"] = True
                        self._say("minute_left")
                if now - run["active_at"] >= KEEP_ACTIVE_SECONDS:
                    self._keep_active()
            self._draw()
            if self._warning or self._break or (run and run["i"] < len(run["plan"]["steps"])):
                self._tick_soon()

    # -- the screen -------------------------------------------------------------

    def _draw(self, names=None):
        """What the screen shows now: a break, the feelings, the plan (with a
        warning at its foot), a warning alone - or nothing."""
        svg = None
        if self._flag("show_pictures"):
            svg = self._picture(names)
        if svg is None:
            if self._gui_shown:
                self._gui_shown = False
                self._last_svg = None
                self.gui.release()
            return
        if svg == self._last_svg:
            return
        self._last_svg = svg
        self.gui["image"] = "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
        self.gui["title"] = ""
        self.gui["caption"] = ""
        self.gui["fill"] = "PreserveAspectFit"
        self.gui["background_color"] = drawing.BG
        if not self._gui_shown:
            self.gui.show_page("SYSTEM_ImageFrame", override_idle=True)
            self._gui_shown = True

    def _picture(self, names=None):
        texts = self._texts()
        screen = texts["screen"]
        now = self._clock()
        if self._break:
            if self._hygge:
                return None
            left = self._break["until"] - now
            return drawing.break_screen(screen["left"].format(time=clock(left)), left,
                                        self._break["total"], screen["break"])
        if self._feelings:
            feelings = texts["feelings"]
            return drawing.feelings_screen(screen["feelings"],
                                           names or {k: feelings[k]["name"] for k, _ in drawing.FEELINGS})
        strip = None
        if self._warning:
            w = self._warning
            left = w["until"] - now
            label = screen["warning_strip" if w["what"] else "warning_strip_plain"].format(
                time=clock(left), what=w["what"])
            strip = (label, left / w["total"])
        if self._run and self._run.get("helper"):
            return None                  # the helper shows its own screen
        if self._run:
            run = self._run
            plan = run["plan"]
            steps = [{"text": s["text"], "picture": picture_for(s["text"], texts["pictures"])}
                     for s in plan["steps"]]
            if run["i"] >= len(steps):
                return drawing.plan_screen(self._title(plan), steps, len(steps),
                                           label=screen["all_done"], strip=strip)
            left, total = self._step_left()
            label = ""
            if left is not None:
                label = screen["left"].format(time=clock(left)) if left > 0 else screen["time_up"]
            return drawing.plan_screen(self._title(plan), steps, run["i"],
                                       left=max(0, left) if left is not None else None, total=total,
                                       label=label, strip=strip,
                                       paused_label=screen["paused"] if run["paused"] is not None else "")
        if self._warning:
            w = self._warning
            left = w["until"] - now
            return drawing.countdown_screen(w["what"], left, w["total"],
                                            screen["left"].format(time=clock(left)),
                                            picture_for(w["what"], texts["pictures"]))
        return None

    # -- plans with a time --------------------------------------------------------

    def _schedule_plans(self):
        for name in self._timed:
            self.cancel_scheduled_event(name)
        self._timed = set()
        now = self._now()
        for plan in self.plans.items:
            when = next_time(plan, now)
            if when:
                name = f"plan-{plan['id']}"
                self.schedule_event(self.handle_timed, when, data={"id": plan["id"]}, name=name)
                self._timed.add(name)

    def handle_timed(self, message):
        plan = self.plans.get((message.data or {}).get("id"))
        try:
            if plan and not self._run and not self._break:
                self._start(plan, why="time")
        finally:
            self._schedule_plans()

    # -- the control panel ------------------------------------------------------

    def handle_panel_plans(self, message):
        items = [{"id": p["id"], "name": self._title(p), "steps": "\n".join(step_line(s) for s in p["steps"]),
                  "when": self._when(p)} for p in sorted(self.plans.items, key=lambda p: (fold(p["person"]), fold(p["name"])))]
        self.bus.emit(message.response({"items": items, "running": self._run["plan"]["id"] if self._run else ""}))

    def handle_panel_start(self, message):
        plan = self.plans.get((message.data or {}).get("id"))
        if not plan:
            self.bus.emit(message.response({"error": "dayplan.err.gone"}))
            return
        if self._run:
            self.bus.emit(message.response({"error": "dayplan.err.busy"}))
            return
        self._start(plan)
        self.bus.emit(message.response({"started": plan["id"]}))

    def handle_panel_delete(self, message):
        plan_id = (message.data or {}).get("id")
        if self._run and self._run["plan"]["id"] == plan_id:
            self.stop()
        deleted = self.plans.delete(plan_id)
        self._schedule_plans()
        self.bus.emit(message.response({"deleted": deleted} if deleted else {"error": "dayplan.err.gone"}))

    def handle_panel_save(self, message):
        data = message.data or {}
        steps = data.get("steps") or []
        if isinstance(steps, str):
            steps = steps.splitlines()
        plan = make_plan(data.get("name", ""), data.get("person", ""), steps,
                         data.get("at", ""), data.get("days", "all"))
        if not plan["name"] or not plan["steps"]:
            self.bus.emit(message.response({"error": "dayplan.err.empty"}))
            return
        if data.get("at") and not plan["at"]:
            self.bus.emit(message.response({"error": "dayplan.err.time"}))
            return
        self.plans.put(plan)
        self._schedule_plans()
        self._redraw_if_running(plan)
        self.bus.emit(message.response({"saved": plan["id"]}))

    def handle_panel_status(self, message):
        now = self._clock()
        status = {"plan": "", "step": "", "warning": "", "break": ""}
        with self._lock:
            if self._run and self._step():
                status["plan"] = self._title(self._run["plan"])
                status["step"] = self._step()["text"]
            if self._warning:
                w = self._warning
                status["warning"] = f'{clock(w["until"] - now)} {w["what"]}'.strip()
            if self._break:
                status["break"] = clock(self._break["until"] - now)
        self.bus.emit(message.response(status))

    def handle_panel_stop(self, message):
        self.bus.emit(message.response({"stopped": self.stop()}))

    # -- stop ----------------------------------------------------------------------

    def can_stop(self, message=None):
        return bool(self._run or self._warning or self._break)

    def stop(self):
        with self._lock:
            if self._break:
                self._end_break(early=True)
                return True
            if self._run:
                self._helper_stop()
                run, self._run = self._run, None
                if run["i"] < len(run["plan"]["steps"]):
                    self.bus.emit(Message(BUS + "ended", {"plan": run["plan"]["id"], "completed": False}))
                    self._say("stopped")
                self._draw()
                return True
            if self._warning:
                self._warning = None
                self.bus.emit(Message(BUS + "warning", {"state": "stopped"}))
                self._say("warn_stopped")
                self._draw()
                return True
        return False

    def shutdown(self):
        self._tick_id += 1
        if self._gui_shown:
            self.gui.release()
