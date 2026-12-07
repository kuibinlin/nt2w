---
paths:
  - "**/*.py"
  - "**/*.ts"
  - "**/*.tsx"
---

# Code style: readability first

The test for every file: **someone new to the project reads it once, top to bottom, and understands it.** When "clean" and "readable" pull apart, choose readable. These are judgments with reasons, not laws; where a rule makes a piece of code harder to read, the code wins and a one-line comment says why.

Formatting, import order, quote style and unused code are the formatter's and linter's business. Do not spend attention on them, and do not restate their rules in comments or reviews.

## Functions

- A function does one thing that can be said in one sentence, and reads top to bottom. That is the measure, not its length. A 40-line function that tells one story is better than eight 5-line functions the reader must chase.
- Extract a helper when its name is clearer than its body, when it hides real complexity behind a simple interface, or when the same logic appears a third time. Not before. Keep a helper next to its only caller.
- Prefer early returns and named intermediate values (`is_expired = …`) to nested conditions and long boolean expressions.
- Lint complexity limits are tripwires that say "look again", never a design target. Do not split a function to satisfy a number.

## Abstractions

- Introduce an interface, base class, layer or generic helper only for two real implementations or a real test seam. Duplication is cheaper than the wrong abstraction; if a helper starts growing flags, inline it and extract again later.
- No options, parameters or configuration that nothing uses yet. No "manager", "handler" or "util" that exists to hold code that had nowhere to go.
- The patterns that earn their place here: an **adapter** around each external service, returning our own types; a **strategy** (a protocol, or just a function) where a second backend really exists; a **lazily loaded, cached** heavy model; the **transactional outbox**. Reach for anything else only when the code is asking for it.
- SOLID and similar principles are useful questions to ask of a design, not rules to apply mechanically.

## Modular, extensible, configurable

These come from simple code with clear edges, not from extra machinery.

- **Modular.** A feature shows a small surface (its service functions and types) and keeps the rest to itself. Other code calls that surface; it does not reach into the feature's tables, queries or components. Dependencies point one way and never in a circle. If one change means editing three features, an edge is in the wrong place: say so.
- **Extensible where the product will grow.** The specification names what varies: the speech backend, the summary model provider, the notification platforms, the pipeline stages. Each has one seam, so that adding a variant is one new file and one line where variants are registered, and no caller changes. Everywhere else the code stays easy to change by being small and direct. Do not build an extension point for a future nobody has asked for.
- **Configurable where an operator will tune.** Model names, timeouts, retry counts, concurrency, size and rate limits, and the switches the specification names are typed settings with defaults, read in one place and checked at start-up. Code is given its settings; it does not read the environment. A value that never changes is a named constant beside its use: not a setting, and not a bare number. What a user chooses (timezone, lead-in, schedules) is data in the database, not configuration.

## Names

- Use the words of the domain as the specification uses them: subscription, channel, video, segment, summary, delivery, sync run. One idea, one name, everywhere.
- A name says what the thing is or does. No abbreviations a newcomer would have to look up, no type in the name, no `data`, `info`, `tmp`, `helper`.
- Units in the name when they matter: `start_ms`, `timeout_seconds`.

## Comments and docstrings

- A comment explains what the code cannot: why, a constraint, an invariant, a unit, a trap. Never what the next line does. Never the history of a change; that belongs in the commit.
- A docstring is required where a reader needs it: public functions and classes whose behaviour is not obvious from name and signature, anything with a non-obvious contract, and one or two lines at the top of a module saying what it is for. Omit it when the name and types already say everything.
- One summary line in the imperative that does not restate the signature. Add `Args`, `Returns`, `Raises` (Google style) only when they say something the type hints do not.
- Delete commented-out code. Leave no `TODO` without an owner or a work item.

## Errors

- Validate at the boundaries (HTTP input, external services, files); trust your own code inside. No defensive checks for situations that cannot happen.
- Catch an exception only where something useful is done with it. Never catch and ignore, and never turn a failure into a default value silently.
- Raise errors that name what went wrong in the domain's terms.

## Files and structure

- Organise by feature, not by file type: what changes together lives together. A file holds one concept; when it has grown a second, split it.
- No barrel files that only re-export. Import from where the thing is defined.
- Before writing a helper, search for one that already exists.

## When the linter complains

Fix the code. A suppression (`# noqa`, `# type: ignore`, `eslint-disable`) names the rule and gives the reason on the same line.
