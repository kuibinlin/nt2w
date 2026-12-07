# Design brief

**Status:** Direction confirmed by the owner on 2026-12-07 (OD-26, OD-29, OD-30, OD-31, OD-34 in `docs/open-decisions.md`). It changes when a finding shows it is wrong.

This is what "better" means for the N2Watch interface. A change is an improvement when it moves a key task closer to its target, or closes a finding in `findings.md`, without breaking a principle. Without this page, each session would improve the interface in a different direction.

## What the interface is for

*Too much to watch. Too little time.* People come here to spend **less** time, not more. N2Watch is a reading and triage tool: it helps someone decide what deserves their attention, and takes them to the exact moment in a video when they want it. It has done its job when the user leaves sooner, sure that nothing was missed.

Ten to a hundred people share one self-hosted instance. Each follows 20 to 50 YouTube channels in English and Mandarin and comes back several times a day, briefly. Administrators also manage accounts and look at failed jobs.

| Job | The user's question | Where |
|---|---|---|
| Triage | "What is new, and is any of it worth my time?" | Feed; the notification message |
| Recall | "Where did someone say this?" | Search |
| Read | "What exactly was said?" | Video details: summary, full transcript, timestamped transcript |
| Set up | "Am I following the right channels, checked at the right times, told in the right place?" | Channels, Schedule, Notifications, Settings |
| Trust | "Is it working? Why is this video not ready?" | Status shown wherever content appears; Admin |

## The person on the other side

How the user feels decides what is built. Six things are true of them.

1. **They arrive with a backlog and a little guilt.** Give relief, not more to do. The feed is finite and ends by saying so ("You are caught up"). A new item is marked once and the mark clears when it has been seen. Nothing is designed to hold attention: no endless scroll, no growing unread badge, no streaks, no recommendations.
2. **They do not yet trust a machine's summary.** Trust comes from being able to check. The summary sits beside its source: the transcript, and the moment in the video, are one action away, and machine-made text is labelled as such. One wrong summary that cannot be checked costs more trust than ten slow ones.
3. **They scan before they read.** The first words carry the decision: channel, title, age, the first line of the summary. Reading runs top to bottom in one column. Detail is disclosed in order: overview, takeaways, transcript.
4. **They recognise; they do not remember.** A search result shows the phrase inside its sentence, with the video and the time. The query and filters live in the address, so back, refresh and a copied link all return to the same results.
5. **A wait is tolerable when it is explained and can be left.** Processing takes minutes to hours. Show the real stage and what happens next ("Transcribing. You will be notified."). Never show a percentage or a time that was not measured.
6. **They are wary of breaking something, and of being seen.** Set-up has working defaults and few choices. A reversible action offers undo; pausing a channel is offered before removing it. Where it matters, the page says plainly that subscriptions, schedules and destinations are private, and that a notification sends summary text outside this server.

## Where it is used

One responsive web application, designed phone-first, for two situations.

| | On a phone | On a desktop |
|---|---|---|
| Arrives | From a chat notification, or in a spare minute | On purpose |
| Does | Reads one summary, decides, taps to watch; a quick search | Reads at length, searches repeatedly, sets up channels, schedules and destinations; administers |
| So | One column, one thumb. The summary is on the first screen, the main action is within reach, and nothing needs hover | The same column at a comfortable reading width, navigation always visible, everything reachable from the keyboard |

- **Navigation**: three primary destinations, Feed, Search and Channels. Schedule, Notifications, Settings and Admin sit together under one account menu. A bar at the bottom on a phone and at the side on a desktop, with the same items in the same order under the same names.
- **A timestamp opens YouTube at that moment**: in a new tab on a desktop and in the YouTube app on a phone, so the user's place in the transcript is kept.
- **The notification is part of the interface.** On many days the chat message is all a user sees of N2Watch. It is written with the care of a page: what the video is and why it matters, in the first two lines. It also links to the video's page in N2Watch when the instance has an address users can reach (AC-32).

## Principles

1. **The answer comes first.** A summary and its key takeaways are readable without a click. Controls, metadata and navigation never push the content down.
2. **Every timestamp is a door.** Wherever a time is shown, it is a link that plays the video from that moment (with the lead-in). A time that cannot be followed is a defect.
3. **Text is the product.** Summaries and transcripts are long-form reading in two scripts. Line length, line height, font choice and wrapping are tuned for reading English, Chinese and mixed sentences comfortably.
4. **Honest about the machine.** Processing, failed, truncated, text-only and "machine-generated, may contain errors" are shown plainly where the content is. The interface never implies a transcript or summary is complete or exact when it is not.
5. **Never wait on a job.** Every action returns at once; progress and outcome are visible where the user will look next.
6. **Calm and dense.** Many items, scanned quickly. Hierarchy comes from type and spacing, not from colour, borders, cards within cards or decoration.
7. **Safe by default.** Nothing of another user's is ever visible, including counts. Secrets are write-only after creation. A destructive action says what will be lost and asks once.
8. **One product at every width.** Every key task can be completed on a phone and on a desktop. Nothing is hidden on a small screen; it is reordered.

## Where the effort goes

Polish is spent in this order. A rough edge high in the list matters more than a smooth one low in it.

1. **Video details**: the summary, the transcript and the jump. This is what a notification leads to.
2. **Search results**: the reason to choose this product over a subscription list.
3. **Feed**: the daily triage.
4. **Status and failure messages**, wherever they appear.
5. **First run and following a channel**: the first five minutes.
6. **The notification message.**
7. **Set-up pages**: plain forms with good defaults.
8. **Admin**: stock components, functional, no polish beyond clarity.

Two moments decide how the product is remembered, and they get the most care: landing on the exact sentence in a video after a search (T2), and reaching the end of the feed.

Not spent on: a landing page, illustration, animation beyond a change of state, charts for users, onboarding tours, themes beyond light and dark, or a custom component where shadcn/ui already has one.

## Key tasks and targets

Each iteration is judged against these. A target is a statement that can be checked by using the interface, at both widths; record the result in the work item.

| ID | Task | Target |
|---|---|---|
| T1 | Decide whether the newest video is worth watching | From the feed, without a click: channel, title, age and enough of the summary to decide. On a phone, the first item shows all of that on the first screen |
| T2 | Find where a phrase was said and start watching there | Type the phrase, submit, one action on a result: the video opens at the moment, three seconds early. Going back returns to the same results at the same place |
| T3 | Follow a channel | Paste any form of channel link into one field, one action. The channel appears at once with its initial-sync status and what to expect next |
| T4 | Find out why a video has no summary yet | The state (queued, downloading, transcribing, summarising, failed and why) is visible on the feed item and the video page, without opening an admin view |
| T5 | Read or copy what was said | Switch between summary, full transcript and timestamped transcript without losing place; copy the readable text in one action |
| T6 | Get notified somewhere | Add a destination, press Test, see success or the provider's error in place; the secret is never displayed again |
| T7 | Check a specific day | Ask for a past date or range for one channel or all; see the run's progress and result without waiting on the page |
| T8 | Approve a new account (administrator) | From signing in to approved in at most three actions; pending accounts are impossible to miss |
| T9 | Act on a notification, on a phone | The message alone is enough to decide. One tap starts the video on YouTube. Where the instance has a reachable address, one tap opens the full summary, after sign-in if needed, and lands on that video |

## Every view handles every state

A data view is not finished until each of these has been designed and can be seen: **loading**, **empty** (with what to do next), **partial or still processing**, **error** (what went wrong, in plain words, and what the user can do), and **success**. A list also handles one item, many items and very long text.

## Visual direction

Calm and typographic (OD-30; the owner may revisit it on seeing the first real page): the neutral shadcn/ui theme, light and dark following the system, one restrained accent kept for things that can be pressed and for the search highlight, system fonts with a Chinese-capable fallback, no custom illustration. Reading text is at least 16 px on a phone, in a line of about 65 Latin or 35 Chinese characters, with generous line height (more for Chinese). Motion only explains a change of state, is short, and is switched off for people who ask for reduced motion.

These choices become design tokens in the page shell, so that later pages inherit them and never restate them.

## How the interface improves

1. A page is built to this brief by a work item whose test plan includes the key tasks it touches.
2. Before the item is handed over, the changed pages are looked at: screenshots at phone and desktop widths (dark mode too when colours changed), and the `ux-reviewer` agent reviews them against this brief. States that a screenshot does not cover are covered by component tests.
3. What the review finds is either fixed in the same item or written into `findings.md` with a severity.
4. The owner uses the product, on a phone as well as a desktop. Anything that annoys, confuses or slows goes into `findings.md` in the owner's own words, with `/ux-review` or by hand. Now and then, watching three to five other people try the key tasks finds what no review will.
5. The next UI work item starts by reading the open findings for the pages it touches.

When a finding shows that this brief is wrong or silent, the brief is changed. It stays short enough to read before every piece of interface work.
