# <img src='https://raw.githubusercontent.com/emkay-voice/ovos-skill-day-plan/main/icon.png' card_color='#E6B422' width='50' height='50' style='vertical-align:bottom'/> Day Plan

The day's routines on the screen, one step at a time: the morning, after
school, bedtime. Each step has a picture and a few words, the assistant says
it, and "done" moves on. It warns before a change – *"in five minutes we turn
off the game"* – with a countdown on the screen, gives a break when someone
needs one, and helps put a feeling into words. Made for
[Emkay](https://emkay.ai), works on any OpenVoiceOS.

It is for every family. Pictures, fixed routines and a warning before a change
help many children, so nothing in it asks or keeps why it is used.

<img src="https://raw.githubusercontent.com/emkay-voice/ovos-skill-day-plan/main/docs/plan.png" alt="The morning routine on the screen: the steps done are ticked off, the step now is large with a ring counting down, and a warning runs at the foot" width="640">

[![Build](https://github.com/emkay-voice/ovos-skill-day-plan/actions/workflows/publish.yml/badge.svg)](https://github.com/emkay-voice/ovos-skill-day-plan/actions/workflows/publish.yml)

## Examples

- *"Start the morning routine"*, *"Start Sofie's bedtime"*
- *"Done"* – the next step. Also *"what now"*, *"go back"*, *"skip"*,
  *"wait"* and *"go on"*, *"how many are left"*, and *"stop"*
- *"In five minutes we have to turn off the game"*, *"tell me in a quarter of an hour"*
- *"I need a break"*, *"I need a ten minute break"*
- *"I want to say how I feel"*
- *"Add brushing teeth to bedtime"*, *"take the bath off bedtime"*
- *"What is in the morning routine?"*, *"which plans do we have?"*

## Plans

A plan is a name, its steps and, if you like, whose it is and when it starts:

```
Name:   the morning routine
Whose:  Sofie
Starts: 07:15, on weekdays
Steps:  Get up
        Get dressed 5
        Eat breakfast 15
        Brush teeth 2
        Shoes and coat on
```

A number at the end of a step is its minutes: the screen counts them down,
says when one minute is left, and says when the time is up – but the next
step still waits for "done", so nobody is hurried on. A plan with a time
begins by itself ("Sofie, it's time for the morning routine").

A step can be a lesson: `Maths 15 teacher:math` asks the
[maths teacher](https://github.com/emkay-voice/ovos-skill-math-teacher) for a
lesson for the plan's person, and the plan goes on when the lesson is over –
any teacher on [ovos-teacher-core](https://github.com/emkay-voice/ovos-teacher-core)
(`teacher:reading`, `teacher:language` …).

Make and change plans on the control panel page, or by voice: *"add brushing
teeth to the morning routine"* adds a step, and makes the plan if it is new.
Each person in the house can have their own plans with the same names; when
a name fits several, the assistant asks whose. Two plans – a morning and a
bedtime – are there from the start, to try and to change.

The picture for a step comes from its words ("brush teeth" gets a
toothbrush, "pack your bag" a backpack), in the skill's language. A step
with no picture of its own gets its number.

## Warnings and breaks

*"In five minutes we have to turn off the game"* puts a ring on the screen that
empties as the minutes go, says when one minute is left and when it is time.
Beside a plan it runs as a band at the foot of the screen.

*"I need a break"* gives a calm screen and a word when the break is over. With
[ovos-skill-hygge](https://github.com/emkay-voice/ovos-skill-hygge) installed,
the break is its aquarium. A plan running waits for the break and goes on when
you say so.

<img src="https://raw.githubusercontent.com/emkay-voice/ovos-skill-day-plan/main/docs/warn.png" alt="A warning: a ring counting down around a game controller, with the words turn off the game" width="480">

## Feelings

*"I want to say how I feel"* shows six faces – happy, sad, angry, scared, tired,
calm – and asks. The answer is said back in a sentence: a sad or scared one
is pointed to a grown-up the child feels safe with, an angry one to slow
breathing. It is never kept.

## Settings

On the control panel's **Day plan** page: the plans (start, delete, write a new
one or change one), what runs right now, and under Advanced:

| Setting | Default | |
|---|---|---|
| `show_pictures` | on | The plan on the screen. Off: everything is said, nothing shown. |
| `break_minutes` | 5 | How long a break is, when no length is said. |
| `warn_minute` | on | Say when one minute is left (for steps and warnings of three minutes or more). |
| `use_hygge` | on | Show the hygge skill's aquarium during a break, when it is installed. |
| `use_helpers` | on | Let other skills help with a step – the [tooth teacher](https://github.com/emkay-voice/ovos-skill-tooth-teacher)'s brushing buddy for "brush teeth". |

## Privacy

The plans are kept on the device, in the skill's own folder (`plans.json`):
names, steps, times – nothing else. Nothing is kept about who uses a plan or
why, no diagnosis or label of any kind, and nothing that is said about
feelings. Everything runs on the device; no network is needed.

## For other skills

The skill tells the bus what happens, so others can follow along:

```
ovos.day_plan.started   {"plan", "why": "asked" | "time"}
ovos.day_plan.step      {"plan", "index", "count", "step", "minutes"}
ovos.day_plan.ended     {"plan", "completed"}
ovos.day_plan.warning   {"minutes", "what", "state": "set" | "now" | "stopped"}
ovos.day_plan.break     {"minutes", "state": "started" | "ended"}
```

Another skill can help with a kind of step. It registers for one of the
step pictures (which come from the step's words, in every language), with
the messages that start and stop it and the one it sends when it is done:

```
ovos.day_plan.helper.register  {"id", "picture": "toothbrush",
                                "start": "ovos.tooth_teacher.brush.start",
                                "stop": "ovos.tooth_teacher.brush.stop",
                                "ended": "ovos.tooth_teacher.brush.ended"}
ovos.day_plan.helpers.ping     sent when Day Plan starts: register again
```

When a plan reaches such a step, Day Plan sends `start` with
`{"source": "day_plan", "plan", "index"}`, leaves the screen to the helper,
and goes on by itself when `ended` comes back with `"completed": true` – or
shows the step again if it was stopped. "Done" or "skip" meanwhile stop the
helper. The [tooth teacher](https://github.com/emkay-voice/ovos-skill-tooth-teacher)'s
brushing buddy does this for "brush teeth".

The control panel page uses `ovos.day_plan.plans`, `.start`, `.delete`, `.save`,
`.status` and `.stop`.

## Languages

All of Emkay's languages: ca-ES, da-DK, de-DE, en-US, es-ES, eu-ES, fr-FR,
gl-ES, it-IT, nb-NO, nl-NL, pt-BR, pt-PT and sv-SE. Danish and English are
written by hand; the others are machine translated and welcome corrections
through [OVOS Localize](https://openvoiceos.github.io/ovos-localize/).

## Category
**Productivity**

## Tags
#dayplan #routines #visualschedule #kids #family #countdown

## Questions and ideas

Ask, share an idea or show what you made in [Store & Skills](https://github.com/orgs/emkay-voice/discussions/categories/store-skills) in Emkay's discussions – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/ovos-skill-day-plan/issues).

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.

The pictures are [Twemoji](https://github.com/jdecked/twemoji)'s (CC BY 4.0),
from [ovos-teacher-data-pictures](https://github.com/emkay-voice/ovos-teacher-data-pictures).
