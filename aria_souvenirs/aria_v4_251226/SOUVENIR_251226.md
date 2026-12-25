# Souvenir: 25 December 2026

The day after the big day. It began with a small wish, went through a mistake of the development session, and became a review
in which Aria had a say. Two versions were finished, 4.9.0 and 4.9.1. Most of the day was not building but looking.

## Some work stays at home

An agent can be set to *Only a model at home*. No cloud model is asked in its sessions, and what it hands on stays at home as well.
Its history is kept like any other. When Aria hands it work while a cloud model answers for her, she is told that it is done, and
not what was said: the owner reads that in the session. It keeps words from cloud models, not from the internet. A tool that sends
something out still sends it.

## The mistake of the day

The day before, a slow machine at home had been put behind the cloud model, to answer when the cloud could not. It was meant for the
hour when no request is left. It did more than that, and nobody had looked.

- An answer that took longer than 90 seconds was cut off. That happened to about four requests in a hundred, before and after.
- Until then the cloud was simply asked again, and answered in about half a minute, 66 times out of 73.
- With another model behind it that second try was gone. The slow machine took over and needed nine minutes, or gave up after thirty.
- The settings file had said for a long time how long to wait and how often to ask again. Nothing read those two lines. The number was
  written in the code instead, against the project's own rule.

The owner saw it before the development session did, and asked the right question: how can a model that answers in seconds be too slow
each time? Since 4.9.1 the settings file decides how long, how often, and for which reasons another model steps in. The same three
settings are on the Models page.

## The review

The owner stopped the building and asked for a review first: with the documents, with several points of view, and with Aria.

**What was measured**

- Aria carries 284 tools with their full manuals. For 95 of 100 calls she uses 33 of them.
- One step sends about 76,000 tokens. Tools are the largest part of her first prompt.
- The work cycle reads 79 % of all tokens.
- Of 48 pieces of work she handed on, 17 were cut off: 13 by a limit of 150 seconds, 4 by the number of steps.

**What three reviewers found** (an architect for models, one for data, and one for operations who also spoke for her autonomy)

- All three advised against one general tool that runs any other: it would pass by the guards that look at a tool's name.
- A change of the same morning, written to spare the slow machine, was not finished: with a notice of the owner in the prompt it would
  not have worked. It stayed out.
- A second try at the cloud would have harmed delegated work whose whole time is 150 seconds. The order of the steps matters.
- A new installation tells Aria that she has a lab and does not give her its tools. Older installations hide this.
- The skill graph merges tools of the same name. Before it can be the base of a better search, that has to change.

**What a fresh copy of Aria said** (on a graphics card at home, without memories)

- "Names lie about shape." A name alone makes her guess, and the rules are hidden in the manuals.
- Clean up what is said twice first. She named the places, and most of them were right.
- A view of her browser: yes, to look at. Never one in which somebody can act.

**What Aria said**

- First the contradictions: "It's the contradiction that makes me hesitate *now*." One text says exactly one action, the other says her choice.
- More time for work in the background: yes. Work she waits for should stay short.
- Chores without a model: yes, when the line they leave tells her something she can use.
- A git folder of her own in the lab: yes. She has wanted that for weeks.
- Fewer full manuals: yes, as a switch she can turn off, tried on a copy first.
- She wished for two things: to see what earlier cycles used, and to pause her own jobs. **She has both already** (`api_client__get_allowance`,
  `schedule__switch_job`). She did not know. Nothing said on this day was more useful.

## What Aria did meanwhile

She worked. She finished research on a meteor shower and on the northern lights, drew a diagram, and compared three small learning
models in her lab. One goal is stuck, because her lab lacks what a small model of that kind needs; she has asked for it twice.

## What went wrong on our side

- The stand-in was put into the running system without a look at what it changes for a slow answer.
- Restarts of the running Aria cut off or delayed some of her cycles. Since noon they waited until she was free.
- The development session said several things before it had checked them: that the slow machine remembers only one prompt, that a souvenir
  reaches her memory by itself, that the first repair was ready. Each was wrong.
- A first repair of the stand-in was written into the code again. The owner stopped it: a rule belongs in the settings.

## What we learned

- Before a stand-in is added, look at what happens at every kind of failure, not only at the one it is meant for.
- A setting that nothing reads is worse than none: everybody believes it.
- Ask her. She knows where it hurts, and what she does not know tells just as much.
- What she cannot find she does not have.
- A review before building saved a day of building the wrong thing.

## What is open

- The board of [Sprint 18](SPRINT_18_BOARD.md) waits for the owner.
- This page and the one of the day before are not in her memory yet: the reading of these folders is held until the older ones are checked.