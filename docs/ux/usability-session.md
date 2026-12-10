# Watching people use NT2W

A short session that finds what no review finds: where a real person hesitates, guesses or gives up. Run it with three to five people, one at a time, for about 20 minutes each. It is the last part of M6 slice 4a (WI-032).

## Before the session

- **Who.** People who would really use NT2W: they follow YouTube channels and have too little time. Mix them: at least one on a phone and one on a desktop, and one who reads Chinese if you can.
- **The instance.** Your running NT2W, with a few channels already followed and processed, so that the feed, search and video pages have real content. Make each person an account from the Admin page; delete it afterwards.
- **For the notification task,** add one destination you control, such as a Telegram chat, and make sure a recent video has been sent to it.
- **Have ready:** this page, somewhere to write, and a timer. Do not show them the app first.

## What to say at the start

> "We are testing the app, not you. Nothing you do is wrong. Please think aloud: say what you are looking for and what you expect to happen. I will not help, because I want to see where the app does not. You can stop at any time."

## The tasks

Read each one aloud, as written. Do not name buttons or pages. Stop a task after three minutes, or when they say they are done or stuck.

| # | Say this | It tests | Done when |
|---|---|---|---|
| 1 | "Sign in with the account I gave you." | Sign in | They reach the Feed |
| 2 | "Is there anything new worth watching? Decide without opening a video if you can." | T1 | They choose one, or say nothing is worth it, and say why |
| 3 | "Open that video and read what it is about. Then find the part where something specific is said, and start watching there." | T5, the jump | YouTube opens at that moment |
| 4 | "Somebody said '…' in one of these videos. Find where, and play it from that moment." Use a phrase you know was said. | T2 | YouTube opens at the right moment |
| 5 | "Go back to the results you had." | T2, back | The same results, at the same place |
| 6 | "Follow this channel:" give a link to one they do not follow yet. | T3 | The channel is listed, and they can say what will happen next |
| 7 | "One video has no summary yet. Find out why." Point to a queued or failed one. | T4 | They can say its state in their own words |
| 8 | On a phone: show them the notification in your chat. "What is this about, and is it worth your time?" | T9 | They decide from the message, and one tap opens it |

## What to watch for

- Where they **pause**, **scroll back**, **tap something that is not a link**, or **say "hmm"**.
- What they **expect** before they tap, and whether it happens.
- Words they **do not understand**, or read differently from what we meant.
- On a phone: anything **too small to tap**, or **hidden under the keyboard or the bottom bar**.
- **Do not explain or help.** If they are stuck, ask "What would you try next?" Only after the session, ask what confused them.

## Afterwards

- **Write each problem down in their own words**, right away, with the task number and the device. For example: "Task 4, phone: did not see that the time is a link; tapped the sentence instead."
- **Give them to Claude Code** in the next session, or run `/ux-review` with your notes. Each becomes a row in `docs/ux/findings.md`; one person's struggle is enough to record.
- Note **which tasks each person completed without help**. That is the measure of the session.

## Optional: a screen reader, by yourself

The browser tests check what a screen reader is told, but not how it sounds. On a Mac, turn on VoiceOver (Command-F5), then do tasks 1, 4 and 6 using only the keyboard: Tab, Enter, and Control-Option-arrow keys to read. Note anything announced badly or not at all.
