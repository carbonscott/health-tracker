# Goals, and what the app does with them

v3 follows no plan of its own. The user keeps goals, and the rows of the week, the links on
an entry, the reminder ideas and what Claude is told all come from those goals. This page
holds the rules. A new data folder has no goal, no target, no reminder and no plan text; the
app's only defaults are suggestions, each added by the user, one at a time.

v2 followed a built-in 90-day plan, and this page held its rules. They are still here, under
"What v2 built in", each with a line on what became of it. None of them is in the app.

Everything the app says about health is general information, not medical advice. Chest pain,
unusual breathlessness or dizziness during exercise means stop and call the doctor.

## Goals

A goal has a name, a kind, a unit, a weekly target (not for a number), and the user's own
words for what counts. `api.md`, "Goals", has the fields. The three kinds, and the one line
(`rule`) the server writes for each, as the Goals board does:

| Kind | The form says | `rule` |
|---|---|---|
| `more` | Do more | `At least <target> <unit> a week` |
| `less`, target 0 | Do less | `None: 0 <unit> a week` |
| `less`, target above 0 | Do less | `At most <target> <unit> a week` |
| `number`, direction `down` | Log a number | `A number you log, in <unit>. Lower is better.` |
| `number`, direction `up` | Log a number | `A number you log, in <unit>. Higher is better.` |
| `number`, direction `either` | Log a number | `A number you log, in <unit>.` |

The user sets the order of the goals, and everything that lists goals follows it. Claude is
given the goals as the user wrote them, the words for what counts included, and matches what
is logged against those words and nothing else.

## Common goals

Six suggestions the app carries. None is a goal until the user taps Add on it, and each can
be edited afterwards. In this order:

| Key | Name | Kind | Target | Unit | Direction | What counts |
|---|---|---|---|---|---|---|
| `brisk` | Brisk walking | `more` | 150 | min | | Brisk walks, cycling, swimming. Not easy strolls. |
| `strength` | Strength | `more` | 2 | sessions | | Weights, bands or a body-weight circuit. |
| `dinnerwalk` | Dinner walk | `more` | 7 | days | | A walk of 10 minutes or more after dinner. |
| `fish` | Fish | `more` | 2 | servings | | Salmon, sardines, mackerel or trout. |
| `drinks` | Sugary drinks | `less` | 0 | drinks | | Soda, juice, milk tea, sweetened coffee. |
| `weight` | Weight | `number` | | lb | `down` | (empty) |

Goals that Claude suggests from the user's notes are suggestions of the same sort: each comes
with the phrase of the notes it was made from, and none is added until the user ticks it.

## How an entry counts

A meal, a drink or an exercise counts toward a goal through a link: the goal, and an amount
in the goal's unit (`api.md`, "Entries"). 22 brisk minutes are a link of 22 to a goal counted
in minutes; a serving, a session, a day or a drink is a link of 1; a walk that is still being
timed is a link of 0 until it has its minutes. An entry may count toward
several goals, or toward none. Claude proposes the links from the user's goals and their
words for what counts, the user can change them on the review screen, and an entry made by
hand carries the links it was given. There is no tag set, and no calorie or macro counting
anywhere in the app. An entry that no goal covers is logged and counted nowhere.

Besides its links, an entry has one line of feedback in plain words, tied to the user's goals
("Your first sugary drink this week. Your goal for these is none."). While there are no goals
Claude writes no line at all: it describes what was logged and judges nothing.

An exercise entry has minutes, or is still running (a timer), or has no duration, as in v2.

## The rows of the week

One row for each goal, in the user's order. "Week" is the Monday-to-Sunday week that holds
today. A number is written whole when it is whole (`40`), otherwise with one decimal (`1.5`);
a weight always has one decimal (`188.0`).

| Kind | `count` | `target` | `total` |
|---|---|---|---|
| `more` | the sum of the amounts of the week's links to the goal | the goal's | `40 of 150 min`: `<count> of <target> <unit>` |
| `less` | the same sum | the goal's | `1, limit 0`: `<count>, limit <target>` |
| `number` | the latest weight on or before today, in pounds; null while there is none | null | `187.4 lb`: `<count> <unit>`, or `Nothing logged` |

Each row has one state for each of the seven days, Monday first:

| State | Mockup legend | Cell |
|---|---|---|
| `on` | On track | filled teal |
| `off` | Over a limit | amber |
| `due` | Due today | dark outline |
| `missed` | (no legend entry) | pale outline |
| `plan` | Reminder set | dashed outline |
| `none` | | empty |

A day **counts** for a `more` or `less` goal when it has at least one entry linked to the
goal, and for a `number` goal when it has a weight entry. A goal has a **reminder on a day**
when a reminder made for it (`goal_id`) is switched on and scheduled on that weekday; a
reminder holds for the whole week shown, also for the days before it was added. Rules,
applied to each day of the week, the first that fits:

- A day before the goal's `since` that does not count is `none`.
- `more` and `number`: a day that counts is `on`. Otherwise, with a reminder on that day:
  `missed` if the day is before today, `due` if it is today, `plan` if it is after today; and
  `missed` instead of `due` when that reminder was skipped for today. With no reminder on
  that day: `none`.
- `less`: a day after today is `none`. A day up to today is `off` when it counts and the
  week's count up to the end of that day is above the target; otherwise it is `on`.

The mockup's board 3 shows these rules on a Wednesday. The page draws a `number` goal as the
weight card, not as a line of the grid: board 3 has seven lines and the card.

## Reminders

There are none until the user adds one: an idea made from a goal, or one written by hand.
Reminders show in the app only; there are no phone notifications.

**Ideas.** One for each `more` and each `number` goal, in the goals' order; none for a `less`
goal. A goal with the name (case ignored) and the kind of a common goal gets that goal's idea:

| Goal | Title | Time | Days | `tap` |
|---|---|---|---|---|
| Brisk walking | Brisk walk | 17:30 | Mon, Wed, Sat, Sun | null |
| Strength | Strength session | 18:00 | Tue, Fri | Strength session |
| Dinner walk | Dinner walk | 19:30 | every day | Walk after dinner |
| Fish | Plan a fish meal | 11:30 | Wed, Sat | null |
| Weight | Weigh in | 07:00 | every day | null |

Any other `more` or `number` goal gets an idea with the goal's name as its title, at 18:00,
every day, with `tap` null.

**Done, with one tap.** `tap` is the title of an entry. On a reminder that has one, Done on
Today logs that entry at once: kind `exercise`, no duration, source `tap`, at `now`, with one
link of 1 to the reminder's goal; Undo deletes it. On a reminder made for a goal that has no
`tap`, Done leads to logging it (the words box for a `more` goal, the weight field for a
`number` goal), and the reminder is done once that entry is saved. On a reminder the user
wrote, or one for a `less` goal, Done puts it away for the day, as Skip does.

A reminder is **due** at a given moment when it is switched on, is scheduled for that day,
its time is not after that moment, and it is neither done nor skipped for that day. When
several are due, Today shows the one with the latest time. What makes a reminder done for a
day:

| Reminder made for | Done when that day has |
|---|---|
| a `more` goal | an entry linked to the goal |
| a `number` goal | a weight entry |
| a `less` goal, or no goal | nothing: it is never done by an entry, and skipping it for the day puts it away |

## Weight

Weight is the only body measure the app keeps: pounds, between 80 and 500, as an entry of
kind `weight`. No lab results, blood pressure, waist or step counts. A `number` goal is how
weight gets onto Today: its number is the weight entries (every one in the log, also those
from before the goal was added), its unit is the label the user gave it, and its direction
says which way is better. Today's weight card belongs to that goal; without one, a weight is
an entry in the log and nothing more.

# What v2 built in

Everything from here on is the plan v2 followed. v3 has none of it built in: no plan length,
no priorities, no fish list, no schedule, no tag set, no six rows and no default reminders.
It is kept as the record of what the common goals and reminder ideas above were drawn from.

## Length of the plan

v3: gone. There is no start date, plan week or retest; a user who has a date in mind adds "a
date to work toward", and Today counts down to it.


- The plan runs 90 days from the **start date**. The start date is day 1.
- Plan week = (days since the start date) // 7 + 1. Days 1 to 7 are week 1.
- The retest is about three months after the start: retest date = start date + 90 days. The
  page names it loosely: "early" for day 1 to 10 of the month, "mid" for 11 to 20, "late"
  after that. A start on Dec 7 gives "Fasting retest in early March".
- The week grid on Today shows the calendar week, Monday to Sunday, that holds today.

## Diet priorities, in order of expected effect

v3: not in the app, and not in what Claude is told. A user who wants one of these writes it
as a goal.

1. Cut sugary drinks and added sugar. The liver turns fructose straight into triglycerides.
2. Halve portions of refined carbs (white rice, noodles, bread, pastries). Replace them with
   vegetables, protein and whole grains.
3. Limit alcohol. Stopping for the three months is the cleanest test of its effect.
4. Fatty fish twice a week, about 100 g (3 to 4 oz) a serving, roughly 6 to 8 slices of sashimi.
5. Replace fried food, fatty meat and butter with nuts, olive oil and avocado.
6. Avoid large or carb-heavy late-night meals.

## Which fish count

v3: not in the app. What counts toward a goal is what the user wrote on that goal.

- Count toward the fatty fish goal: salmon, mackerel (saba), sardines, herring, yellowtail,
  fatty tuna.
- Do not count: lean tuna, shrimp, squid, octopus, scallop, white fish.
- Sashimi is preferred over sushi, because sushi rice is sweetened white rice.
- Sushi rolls, tempura rolls, spicy mayo and sweet sauces add refined carbs, fried batter and
  sugar. They are not a fish source for the plan.
- High-mercury fish (bluefin and bigeye tuna, swordfish, king mackerel) should not be the
  twice-weekly staple.

## Exercise

v3: not in the app. There is no schedule; a day is expected only where the user set a
reminder for a goal.

Why: aerobic exercise lowers triglycerides, and the effect of one session fades within about
two days, so how often matters more than how hard.

- Weekly schedule: Monday, Wednesday and Sunday a brisk walk or cycling; Tuesday and Friday
  strength; Saturday a longer aerobic session; Thursday rest or an easy walk.
- Every day: a 10 to 15 minute easy walk after dinner. It blunts the rise in triglycerides and
  glucose after a meal.
- Intensity: brisk means you can talk in full sentences but not sing. Brisk walking is about
  3 to 4 mph, or 100 or more steps a minute. Only brisk minutes count toward the aerobic goal;
  easy walks help after meals but add nothing to it.
- Strength is done at home without equipment. A circuit of 10 to 15 reps each: chair squats,
  counter or knee push-ups, backpack rows, lunges or step-ups, glute bridges, a plank of 20 to
  40 seconds. Progress with harder variations or a heavier backpack.

### Progression by plan week

| Plan weeks | Aerobic session (Mon, Wed, Sun) | Longer session (Sat) | Strength (Tue, Fri) | Aerobic target for the week |
|---|---|---|---|---|
| 1 to 2 | 20 min | 45 min | one round | 100 min |
| 3 to 4 | 30 min | 45 to 60 min | 2 to 3 rounds | 150 min |
| 5 to 8 | 30 min, two of the sessions with intervals (1 min fast, 2 min easy, 5 or 6 times) | 45 to 60 min | 2 to 3 rounds | 150 min |
| 9 and later | building up | 45 to 60 min | 2 to 3 rounds | 200 min |

Week 3 is the "full schedule". The targets that do not change with the week: 2 strength
sessions, a dinner walk on 7 days, 2 servings of fatty fish, no sugary drinks, no alcohol.

## The tag set

v3: gone. Entries carry links to the user's goals instead ("How an entry counts"). The tags
of entries logged with v2 stay in the database and the exports, unread.

Meals and drinks carry tags from this closed set, and nothing else. There is no calorie or
macro counting anywhere in the app.

| Tag | Meaning | The page shows |
|---|---|---|
| `added_sugar:none` | no added sugar | No added sugar |
| `added_sugar:some` | some added sugar | Added sugar: some |
| `added_sugar:high` | a lot of added sugar (a sweet drink, a dessert) | Added sugar: high |
| `refined_carbs:minimal` | almost no refined carbs | Refined carbs: minimal |
| `refined_carbs:small` | a small or halved portion | Refined carbs: small |
| `refined_carbs:large` | a full portion or more | Refined carbs: large |
| `whole_grain` | whole grains in place of refined ones | Whole grain |
| `fatty_fish` | one serving of a fish that counts | Fatty fish |
| `alcohol` | one alcoholic drink | Alcohol |
| `fried_food` | fried food, fatty meat or butter | Fried food |
| `late_meal` | a large or carb-heavy late-night meal | Late meal |

`added_sugar:none`, `refined_carbs:minimal` and `whole_grain` and `fatty_fish` are on plan
(teal chips in the mockup). `added_sugar:some`, `added_sugar:high`, `refined_carbs:small`,
`refined_carbs:large`, `alcohol`, `fried_food` and `late_meal` are things to watch (amber
chips). An entry carries at most one `added_sugar` tag and at most one `refined_carbs` tag.

Besides the tags, an entry has one line of feedback in plain words, tied to the plan
("First sweet drink this week. Sugary drinks are the first cut on your plan.").

## How an exercise entry counts

v3: gone, like the tags. `counts_as` is kept for v2's entries and read by nothing.

Each exercise entry says what it counts as, one of:

| `counts_as` | What it is | Counts toward |
|---|---|---|
| `aerobic` | a brisk walk, cycling or other aerobic work at brisk intensity | aerobic minutes |
| `strength` | a strength session | strength sessions |
| `dinner_walk` | the easy walk after dinner | the dinner walk of that day |
| `none` | anything else, such as an easy walk at another time | nothing; it is only shown |

An exercise entry has minutes, or is still running (a timer), or has no duration. Only an
entry with minutes adds to the aerobic total.

## The six rows of the week

v3: replaced by "The rows of the week" above: one row for each goal the user has.

In this order. "Week" is the Monday-to-Sunday week that holds today.

| Row key | Name | Count | Target | The text under the name |
|---|---|---|---|---|
| `aerobic` | Aerobic | sum of the minutes of `aerobic` entries | the aerobic target of the plan week | `40 of 100 min` |
| `strength` | Strength | number of `strength` entries | 2 | `1 of 2 sessions` |
| `dinner_walk` | Dinner walk | number of days with a `dinner_walk` entry | 7 | `1 of 7 days` |
| `fatty_fish` | Fatty fish | number of meals tagged `fatty_fish` | 2 | `1 of 2 servings` |
| `sugary_drinks` | Sugary drinks | number of drinks tagged `added_sugar:some` or `added_sugar:high` | 0 | `1 this week` |
| `alcohol` | Alcohol | number of meals or drinks tagged `alcohol` | 0 | `0 drinks`, `1 drink`, `2 drinks` |

Each row has one state for each of the seven days, Monday first:

| State | Mockup legend | Cell |
|---|---|---|
| `on` | On plan | filled teal |
| `off` | Off plan | amber |
| `due` | Due today | dark outline |
| `missed` | (no legend entry) | pale outline |
| `plan` | Planned | dashed outline |
| `none` | | empty |

Rules, applied to each day of the week:

- A day before the plan's start date is `none` in every row.
- `aerobic` is scheduled on Monday, Wednesday, Saturday and Sunday; `strength` on Tuesday and
  Friday; `dinner_walk` every day. For these three rows: a day with at least one entry that
  counts for the row is `on` (an entry without minutes still marks the day). Otherwise, on a
  scheduled day: `missed` if the day is before today, `due` if it is today, `plan` if it is
  after today. On a day that is not scheduled: `none`. A dinner walk that was skipped today
  (see reminders) is `missed`.
- `fatty_fish`: `on` on a day with a meal tagged `fatty_fish`, else `none`.
- `sugary_drinks` and `alcohol`: `off` on a day with at least one entry that counts for the
  row. Otherwise `on` if the day is before today, `due` if it is today, `none` if it is after
  today.

The mockup's Today board shows these rules on a Wednesday of week 1.

## The reminders that come from the plan

v3: gone. A v2 database loses these six rows when it is upgraded (`api.md`, "A database from
v2"); the reminders the user made are kept.

Six defaults. Each can be switched off; none can be deleted. Reminders show in the app only:
there are no phone notifications.

| Key | Title in weeks 1 and 2 | Title from week 3 | Days | Time |
|---|---|---|---|---|
| `walk` | After-dinner walk, 10 to 15 min | the same | every day | 19:30 |
| `aerobic` | Brisk walk or cycling, 20 min | Brisk walk or cycling, 30 min | Mon, Wed, Sun | 17:30 |
| `strength` | Strength circuit, one round | Strength circuit, 2 to 3 rounds | Tue, Fri | 18:00 |
| `long` | Longer aerobic session, 45 min | Longer aerobic session, 45 to 60 min | Sat | 09:00 |
| `fish` | Fatty fish, 2 servings a week | the same | Wed, Sat | 11:30 |
| `weigh` | Weigh in | the same | every day | 07:00 |

A reminder is **due** at a given moment when it is switched on, is scheduled for that day,
its time is not after that moment, and it is neither done nor skipped for that day. When
several are due, Today shows the one with the latest time. What makes a plan reminder done
for a day:

| Key | Done when that day has |
|---|---|
| `walk` | a `dinner_walk` entry |
| `aerobic`, `long` | an `aerobic` entry |
| `strength` | a `strength` entry |
| `fish` | a meal tagged `fatty_fish` |
| `weigh` | a weight entry |

A reminder the user made is never done by an entry; skipping it for the day puts it away.

## Weight (v2)

v3: unchanged as an entry; see "Weight" above for how it shows.
