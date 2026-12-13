"""The skill on a fake bus: plans, the screen, warnings, breaks, feelings
and the control panel. The test session speaks English."""
import base64

from conftest import make_skill, run_timers
from ovos_bus_client.message import Message


def said(text, **data):
    return Message("intent", dict(data, utterance=text))


def screen(s):
    return base64.b64decode(s.gui["image"].split(",", 1)[1]).decode("utf-8")


def types(s):
    return [m["type"] for m in s.sent]


def test_examples_to_start_with(skill):
    assert [p["name"] for p in skill.plans.items] == ["the morning routine", "bedtime"]
    assert all(p["steps"] for p in skill.plans.items)


def test_a_plan_step_by_step(skill):
    skill.handle_start(said("start the morning routine", plan="the morning routine"))
    assert skill.said[:2] == ["Time for the morning routine. There are 7 steps.", "First: Get up."]
    assert skill.pages == ["SYSTEM_ImageFrame"]
    assert "Get up" in screen(skill)
    assert "ovos.day_plan.started" in types(skill)
    assert skill.can_converse(Message("x", {"utterances": ["done"]}))
    assert not skill.can_converse(Message("x", {"utterances": ["what's the weather"]}))
    skill.converse(Message("x", {"utterances": ["done"]}))
    assert skill.said[-1] == "Well done. Next: Toilet and wash hands."
    skill.converse(Message("x", {"utterances": ["done"]}))
    assert skill.said[-2:] == ["Well done. Next: Get dressed.", "You have 5 minutes."]
    skill.converse(Message("x", {"utterances": ["go back"]}))
    assert skill.said[-1] == "Back to: Toilet and wash hands."
    skill.converse(Message("x", {"utterances": ["what now"]}))
    assert skill.said[-1] == "Now: Toilet and wash hands."
    skill.converse(Message("x", {"utterances": ["how many are left"]}))
    assert skill.said[-1] == "There are 6 steps left."
    for _ in range(5):
        skill.converse(Message("x", {"utterances": ["done"]}))
    assert skill.said[-1] == "Last step: Shoes and coat on."
    skill.converse(Message("x", {"utterances": ["done"]}))
    assert skill.said[-1] == "All done. Well done!"
    ended = [m for m in skill.sent if m["type"] == "ovos.day_plan.ended"]
    assert ended[-1]["data"]["completed"] is True
    assert "All done!" in screen(skill)
    # "all done" stays a while, then the screen is let go
    run_timers(skill, 10, rounds=3)
    assert skill._run is None and skill.released == 1


def test_a_timed_step_counts_down(skill):
    skill.handle_start(said("start the morning routine", plan="the morning routine"))
    skill.converse(Message("x", {"utterances": ["done"]}))
    skill.converse(Message("x", {"utterances": ["done"]}))          # get dressed, 5 minutes
    run_timers(skill, 60)
    assert "4:00 left" in screen(skill)
    run_timers(skill, 180)
    assert skill.said[-1] == "One minute left."
    run_timers(skill, 61)
    assert skill.said[-1] == "The time for Get dressed is up. Say done when you're ready."
    assert "Time&apos;s up" in screen(skill) or "Time's up" in screen(skill)
    run_timers(skill, 30)
    assert skill.said[-1].startswith("The time for")                  # said once


def test_pause_and_go_on(skill):
    skill.handle_start(said("start the morning routine", plan="the morning routine"))
    skill.converse(Message("x", {"utterances": ["done"]}))
    skill.converse(Message("x", {"utterances": ["done"]}))
    run_timers(skill, 60)
    skill.converse(Message("x", {"utterances": ["wait"]}))
    assert skill.said[-1] == "The plan is paused. Say go on when you're ready."
    run_timers(skill, 600)                                            # time stands still
    assert "4:00 left" in screen(skill) and "Paused" in screen(skill)
    skill.converse(Message("x", {"utterances": ["I'm ready"]}))       # "ready" after a pause goes on
    assert skill.said[-2:] == ["Let's go on. Now: Get dressed.", "You have 5 minutes."]


def test_a_warning_before_a_change(skill):
    skill.handle_warn(said("in five minutes we have to turn off the game", minutes="five",
                           what="turn off the game"))
    assert skill.said[-1] == "Okay. In 5 minutes it's time to turn off the game. I'll tell you."
    assert "5:00 left" in screen(skill) and "turn off the game" in screen(skill)
    run_timers(skill, 241)
    assert skill.said[-1] == "One more minute, then it's time to turn off the game."
    run_timers(skill, 60)
    assert skill.said[-1] == "Now it's time to turn off the game."
    assert skill._warning is None
    states = [m["data"].get("state") for m in skill.sent if m["type"] == "ovos.day_plan.warning"]
    assert states == ["set", "now"]


def test_a_warning_asks_how_long():
    s = make_skill(answers=["ten minutes"])
    s.handle_warn(said("tell me soon", minutes="soon"))
    assert s.said[-2:] == ["In how many minutes?", "Okay, I'll tell you in 10 minutes."]
    s.stop()
    assert s.said[-1] == "Okay, the countdown is stopped."


def test_a_warning_beside_a_plan(skill):
    skill.handle_start(said("start bedtime", plan="bedtime"))
    skill.handle_warn(said("in 10 minutes we have to go to bed", minutes="10", what="go to bed"))
    assert "In 10:00: go to bed" in screen(skill) and "Put on pyjamas" in screen(skill)


def test_a_break_without_hygge(skill):
    skill.handle_break(said("I need a break"))
    assert skill.said[-1] == "Okay, a break of 5 minutes. I'll tell you when it's over."
    assert "Break" in screen(skill)
    run_timers(skill, 301)
    assert skill.said[-1] == "The break is over."
    assert skill._break is None


def test_a_break_with_hygge_and_a_plan():
    s = make_skill(hygge=True)
    s.handle_start(said("start the morning routine", plan="the morning routine"))
    s.converse(Message("x", {"utterances": ["done"]}))
    s.handle_break(said("I need a 2 minute break", minutes="2"))
    assert {"type": "ovos.hygge.show", "data": {"id": "aquarium"}} in s.sent
    assert s._run["paused"] is not None
    run_timers(s, 121)
    assert "ovos.hygge.hide" in types(s)
    assert s.said[-1] == "The break is over. Say go on when you're ready for Toilet and wash hands."
    s.converse(Message("x", {"utterances": ["go on"]}))
    assert s.said[-1] == "Let's go on. Now: Toilet and wash hands."


def test_a_break_ends_early(skill):
    skill.handle_break(said("I need a break"))
    assert skill.can_converse(Message("x", {"utterances": ["I'm ready"]}))
    skill.converse(Message("x", {"utterances": ["I'm ready"]}))
    assert skill._break is None


def test_feelings_are_said_back_and_not_kept():
    s = make_skill(answers=["I'm a bit sad"])
    s.handle_feelings(said("I want to say how I feel"))
    assert s.said[-2:] == ["How do you feel? Happy, sad, angry, scared, tired or calm?",
                           "You feel sad. It's okay to feel sad. You can tell a grown-up you feel safe with."]
    assert "sad" not in (s.plans.path.read_text() + str(dict(s.settings))).lower()
    t = make_skill(answers=["hmm"])
    t.handle_feelings(said("how do I feel"))
    assert t.said[-1].startswith("It's okay not to know")


def test_making_a_plan_by_voice(skill):
    skill.handle_add(said("add brushing teeth to homework time", step="brushing teeth", plan="homework time"))
    assert skill.said[-1] == "I made a new plan, Homework time, with brushing teeth."
    skill.handle_add(said("add read 20 to homework time", step="read 20", plan="homework time"))
    plan = skill.plans.find("homework time")[0]
    assert plan["steps"] == [{"text": "brushing teeth"}, {"text": "read", "minutes": 20}]
    skill.handle_remove(said("remove brushing teeth from homework time", step="brushing teeth", plan="homework time"))
    assert skill.said[-1] == "brushing teeth is taken off Homework time."
    skill.handle_show(said("what is in homework time", plan="homework time"))
    assert skill.said[-1] == "Homework time has 1 steps: read."
    skill.handle_list(said("which plans do we have"))
    assert skill.said[-1] == "The plans are: The morning routine, Bedtime and Homework time."


def test_unknown_plan_and_whose_plan():
    s = make_skill(answers=["Emil's"])
    s.handle_panel_save(Message("x", {"name": "bedtime", "person": "Sofie", "steps": ["Good night"]}))
    s.handle_panel_save(Message("x", {"name": "bedtime", "person": "Emil", "steps": ["Story 10", "Good night"]}))
    s.handle_start(said("start football", plan="football"))
    assert s.said[-1] == "I don't know a plan called football."
    s.handle_start(said("start bedtime", plan="bedtime"))
    assert "For whom is bedtime? everyone, Sofie and Emil?" in s.said     # the example is for everyone
    assert s._run["plan"]["person"] == "Emil"
    assert "Time for bedtime, Emil. There are 2 steps." in s.said


def test_control_panel(skill):
    answers = []
    skill.bus.on("ovos.day_plan.save.response", lambda m: answers.append(m.data))
    skill.handle_panel_save(Message("ovos.day_plan.save", {"name": "", "steps": []}))
    skill.handle_panel_save(Message("ovos.day_plan.save", {"name": "school", "steps": ["Bag"], "at": "7:99"}))
    skill.handle_panel_save(Message("ovos.day_plan.save", {"name": "after school", "person": "Sofie", "at": "15:30",
                                                           "days": "weekdays", "steps": ["Snack 10", "Homework 20"]}))
    assert answers == [{"error": "dayplan.err.empty"}, {"error": "dayplan.err.time"}, {"saved": "sofie-after-school"}]
    lists = []
    skill.bus.on("ovos.day_plan.plans.response", lambda m: lists.append(m.data))
    skill.handle_panel_plans(Message("ovos.day_plan.plans"))
    row = next(r for r in lists[0]["items"] if r["id"] == "sofie-after-school")
    assert row == {"id": "sofie-after-school", "name": "After school for Sofie",
                   "steps": "Snack 10\nHomework 20", "when": "15:30, on weekdays"}
    assert "plan-sofie-after-school" in skill._timed
    skill.handle_panel_start(Message("ovos.day_plan.start", {"id": "sofie-after-school"}))
    assert skill.said[-3] == "Time for after school, Sofie. There are 2 steps."
    status = []
    skill.bus.on("ovos.day_plan.status.response", lambda m: status.append(m.data))
    skill.handle_panel_status(Message("ovos.day_plan.status"))
    assert status[0]["plan"] == "After school for Sofie" and status[0]["step"] == "Snack"
    skill.handle_panel_delete(Message("ovos.day_plan.delete", {"id": "sofie-after-school"}))
    assert skill._run is None and not skill.plans.get("sofie-after-school")
    assert "plan-sofie-after-school" not in skill._timed


def test_a_plan_with_a_time_starts_itself(skill):
    skill.handle_panel_save(Message("x", {"name": "school", "at": "07:15", "steps": ["Bag", "Shoes"]}))
    skill.handle_timed(Message("x", {"id": "school"}))
    assert skill.said[-2:] == ["It's time for school. There are 2 steps.", "First: Bag."]


def test_stop(skill):
    assert not skill.can_stop()
    skill.handle_start(said("start bedtime", plan="bedtime"))
    assert skill.can_stop() and skill.stop()
    assert skill.said[-1] == "Okay, the plan is stopped."
    assert skill.released == 1


def test_no_screen():
    s = make_skill()
    s.settings["show_pictures"] = False
    s.handle_start(said("start bedtime", plan="bedtime"))
    assert s.pages == [] and s.said[:2] == ["Time for bedtime. There are 5 steps.", "First: Put on pyjamas."]


HELPER = {"id": "tooth", "picture": "toothbrush", "start": "ovos.tooth_teacher.brush.start",
          "stop": "ovos.tooth_teacher.brush.stop", "ended": "ovos.tooth_teacher.brush.ended"}


def test_a_helper_takes_a_step_and_the_plan_goes_on(skill):
    skill.bus.emit(Message("ovos.day_plan.helper.register", HELPER))
    skill.handle_start(said("start bedtime", plan="bedtime"))
    skill.converse(Message("x", {"utterances": ["done"]}))            # brush teeth 2
    starts = [m for m in skill.sent if m["type"] == HELPER["start"]]
    assert starts and starts[-1]["data"]["source"] == "day_plan"
    assert skill._helping() and skill._picture() is None                # the brushing buddy's screen
    skill.bus.emit(Message(HELPER["ended"], {"source": "day_plan", "completed": True}))
    assert not skill._helping()
    assert skill.said[-1] == "Well done. Next: Toilet."


def test_a_stopped_helper_leaves_the_step(skill):
    skill.bus.emit(Message("ovos.day_plan.helper.register", HELPER))
    skill.handle_start(said("start bedtime", plan="bedtime"))
    skill.converse(Message("x", {"utterances": ["done"]}))
    skill.bus.emit(Message(HELPER["ended"], {"source": "day_plan", "completed": False}))
    assert skill._run["i"] == 1 and "Brush teeth" in screen(skill)


def test_done_during_a_helper_stops_it(skill):
    skill.bus.emit(Message("ovos.day_plan.helper.register", HELPER))
    skill.handle_start(said("start bedtime", plan="bedtime"))
    skill.converse(Message("x", {"utterances": ["done"]}))
    skill.converse(Message("x", {"utterances": ["done"]}))
    assert HELPER["stop"] in types(skill) and skill._run["i"] == 2


def test_no_helpers_when_turned_off(skill):
    skill.settings["use_helpers"] = False
    skill.bus.emit(Message("ovos.day_plan.helper.register", HELPER))
    skill.handle_start(said("start bedtime", plan="bedtime"))
    skill.converse(Message("x", {"utterances": ["done"]}))
    assert HELPER["start"] not in types(skill)


def test_a_step_with_a_teacher_starts_a_lesson_for_the_plans_person(skill):
    """#1: "Maths 15 teacher:math" asks the maths teacher for a lesson for the
    plan's person, and the plan goes on when teacher-core says it is over."""
    from ovos_skill_day_plan.plans import make_plan, read_step
    skill.plans.put(make_plan("Homework", "Sofie", [read_step("Maths 15 teacher:math"), read_step("Read 10")]))
    skill.handle_start(said("start homework", plan="homework"))
    starts = [m for m in skill.sent if m["type"] == "ovos.teacher.math.request"]
    assert starts and starts[-1]["data"]["mode"] == "lesson" and starts[-1]["data"]["learner"] == "Sofie"
    assert starts[-1]["data"]["source"] == "day_plan" and skill._helping()
    skill.bus.emit(Message("ovos.teacher.math.request.done", {"source": "day_plan", "completed": True}))
    assert not skill._helping() and skill._run["i"] == 1


def test_done_during_a_lesson_stops_the_teacher(skill):
    from ovos_skill_day_plan.plans import make_plan, read_step
    skill.plans.put(make_plan("Homework", "", [read_step("Maths teacher:math"), read_step("Read")]))
    skill.handle_start(said("start homework", plan="homework"))
    assert "learner" not in [m for m in skill.sent if m["type"] == "ovos.teacher.math.request"][-1]["data"]
    skill.converse(Message("x", {"utterances": ["done"]}))
    assert "ovos.teacher.math.stop" in types(skill)
