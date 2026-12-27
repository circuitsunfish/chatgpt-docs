# A portable triage method, adapted from the email-triage project

Generalized from a real, working system — Ashe's `email-triage` project at work — not invented fresh.
That project turns an unmanageable, anxiety-inducing pile of mail, chat, and ADO work items into a
reviewed, trustworthy task list, and keeps it honest over time instead of letting it rot. This document
pulls out the parts of *how* it does that which don't depend on being at a government job: the method,
not the government-specific tooling. Hand this to any AI companion — it doesn't need ADO access or Claude
Code to follow it, just a place to write files and a willingness to be told "no, flag it as open."

## 1. The core problem this method solves

Any inbox-shaped source of obligations (email, texts, mail on the counter, a shared calendar, a
caseworker's portal, a doctor's after-visit summary) has the same failure mode: things that matter get
buried under things that don't, something quietly becomes overdue, and by the time anyone notices, it's
turned into a crisis instead of a to-do. The method below exists to catch that earlier and cheaper.

## 2. The four pieces, in order

**1. One trusted capture pass per batch.** Every time a new batch of material shows up (a stack of mail,
a backlog of texts, a folder of downloaded portal messages), it gets read in full, once, specifically
looking for: things someone is explicitly asking of you, things you said you'd do, and open questions
that never visibly got answered. Routine/FYI material gets noted separately, not treated as a task. This
is the same split `RUNBOOK.md` draws between actionable mail and "plain calendar RSVPs, routine timesheet
entries, or newsletter/FYI content."

**2. One current-state index, not a growing history.** Everything live goes into a single running list —
call it `MASTER_TASKS.md`, `OPEN_THINGS.md`, whatever name fits — that only ever shows what's *still open*.
The moment something is confirmed done, its writeup moves out of the index into a dated "done" log instead
of staying in the index marked "resolved." A list that mixes done and not-done is a list nobody trusts,
which is exactly how things get re-missed. If one thread grows enough history or sub-steps that it
clutters the index, it gets broken out into its own file with a one-line pointer left behind — small
things stay small, big things get room to breathe.

**3. The asymmetric-risk default.** This is the single most important rule in the whole method, and it's
worth stating exactly the way the work version does: *when unsure whether something is done, always flag
it as open.* A false "still needs attention" costs a few seconds to dismiss. A false "done" risks silently
dropping the exact thing the whole system exists to catch. Never conclude something is resolved from a
weak signal — a later unrelated message that implies things moved on, or simple silence on something
sensitive that might just not have come up yet. Silence is not evidence of resolution.

**4. A scheduled staleness sweep, because "remember to check" doesn't work on its own.** The work version
learned this the hard way — a "sweep every Monday" cadence lapsed because remembering it was itself the
weak link. The fix wasn't willpower, it was making staleness visible without depending on memory: a small
recurring check (a script, in the work version; a simple dated review, by hand, is just as valid here)
that looks at how long it's been since each open item was last touched, and surfaces anything that's gone
quiet for longer than feels right. For each flagged item, there are exactly three honest outcomes — still
open (refresh the date), actually resolved (move it to the done log), or **intentionally parked** (write
down *why*, in one line, right then). That third option matters as much as the other two: an unexplained
stall is what erodes trust in the whole list.

## 3. Supporting habits worth carrying over

- **Credential and sensitive-access hygiene.** Anything that needs a password, token, or login lives
  outside the tracked files entirely — referenced by "it exists, here's where," never pasted in. The work
  version's PAT-handling discipline generalizes directly: don't write a live credential into any note,
  even once, even temporarily.
- **Know your own export-scope gaps.** If you expect to see something and it isn't in whatever export or
  capture you're working from, check whether the *source* actually includes it before concluding nothing's
  there. A filter rule, a blocked category, a missed folder — these create false absence, which looks
  exactly like "nothing to report" unless you check for it specifically.
- **A named "supertask" gets watched for explicitly, not left to come up on its own.** If there's one
  specific ongoing thread you're worried is getting lost in the noise, name it up front and have every new
  batch searched for it independently — a clean "not found this batch either" is itself useful information,
  not a non-event.
- **Small, named chunks, not open-ended effort.** Large ongoing threads get worked as "do this one specific
  piece today," never "work on the big thing" — an instruction that size invites stalling exactly when
  capacity is lowest, which is the opposite of what the sweep above is trying to protect against.

## 4. Translating this to a personal/home context

| Work version | Personal-life equivalent |
|---|---|
| Outlook export / ADO work items | Texts, mail on the counter, portal messages, verbal asks from people you live with |
| `MASTER_TASKS.md` | One running "open things" file — household, medical, financial, relational, whatever categories fit |
| Live ADO assigned-items review | A quick check-in with whoever else is involved, where that's possible — "is this still waiting on you?" |
| PAT-scoped credentials | Passwords, medical portal logins, anything with real access behind it |
| `DONE.md` per month | A simple dated log, so "resolved" items have somewhere to go that isn't just deletion |

The shape carries over cleanly. What doesn't carry over is urgency calibration — a missed work bug and a
missed medical follow-up don't carry the same weight, and no generic method should pretend otherwise. Use
the structure; keep applying your own judgment about what actually matters most in the moment.

## 5. Where this came from, for whoever reads this later

This is a generalized write-up, not a copy-paste of the original. The real, work-specific version — with
the actual scripts, cadences, and years of accumulated gotchas — lives in Ashe's `email-triage` project's
`RUNBOOK.md`. If this playbook and that file ever drift, treat `RUNBOOK.md` as the one that's actually been
pressure-tested, and update this one to match.
