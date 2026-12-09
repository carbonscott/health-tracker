# The plan the app follows

The app helps one person follow a 90-day plan to bring triglycerides down with diet and
regular exercise, and then take a fasting retest. This page holds the plan's rules. They are
data for the app: the weekly targets, the reminders and what Claude is told all come from here.

Everything the app says about health is general information, not medical advice. Chest pain,
unusual breathlessness or dizziness during exercise means stop and call the doctor.

## Length of the plan

- The plan runs 90 days from the **start date**. The start date is day 1.
- Plan week = (days since the start date) // 7 + 1. Days 1 to 7 are week 1.
- The retest is about three months after the start: retest date = start date + 90 days. The
  page names it loosely: "early" for day 1 to 10 of the month, "mid" for 11 to 20, "late"
  after that. A start on Dec 7 gives "Fasting retest in early March".
- The week grid on Today shows the calendar week, Monday to Sunday, that holds today.

## Diet priorities, in order of expected effect

1. Cut sugary drinks and added sugar. The liver turns fructose straight into triglycerides.
2. Halve portions of refined carbs (white rice, noodles, bread, pastries). Replace them with
   vegetables, protein and whole grains.
3. Limit alcohol. Stopping for the three months is the cleanest test of its effect.
4. Fatty fish twice a week, about 100 g (3 to 4 oz) a serving, roughly 6 to 8 slices of sashimi.
5. Replace fried food, fatty meat and butter with nuts, olive oil and avocado.
6. Avoid large or carb-heavy late-night meals.

## Which fish count

- Count toward the fatty fish goal: salmon, mackerel (saba), sardines, herring, yellowtail,
  fatty tuna.
- Do not count: lean tuna, shrimp, squid, octopus, scallop, white fish.
- Sashimi is preferred over sushi, because sushi rice is sweetened white rice.
- Sushi rolls, tempura rolls, spicy mayo and sweet sauces add refined carbs, fried batter and
  sugar. They are not a fish source for the plan.
- High-mercury fish (bluefin and bigeye tuna, swordfish, king mackerel) should not be the
  twice-weekly staple.

## Exercise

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

## Weight

Weight is the only body measure the app keeps: pounds, between 80 and 500. No lab results,
blood pressure, waist or step counts.
