# How NT2W is built, and why

The working process for one developer and an AI coding agent. The day-to-day rules live where they are used: `CLAUDE.md`, `.claude/rules/` and the skills. This document explains the reasoning behind them and holds what has no better home: the test strategy, the security baseline, the tooling plan and the sources.

## 1. Principles

1. **Readability first.** Code is read far more often than it is written, and here much of it is written by an agent and read by a person. The standard is one question: does a newcomer understand the file in one read?
2. **Tools enforce what tools can.** Formatting, import order, unused code and type errors are decided by a formatter, a linter and a type checker, run automatically. Instructions are kept for judgment. An instruction file does not make a linter's job reliable, and every line in it costs a little attention on every task.
3. **Few rules, each with a reason.** A rule that has exceptions is guidance and says so. A rule with none is enforced by a permission rule, a hook or CI. Rules that stop earning their place are deleted.
4. **The specification is written once; work is planned one slice at a time.** A short work item is written when a slice is about to start. A practitioner comparison of spec-driven toolkits found that generating layers of documents per feature gave a false sense of control: the agent still ignored instructions.
5. **Small batches.** One slice, one branch, one pull request that can be reviewed in one sitting.
6. **Done means proven.** A claim that something works is backed by a command that was run, or a page that was looked at. Agents reporting work as complete when it is not is a documented failure.
7. **Review with fresh eyes, sized to the risk.** One independent reviewer by default; specialists only where a mistake is expensive.
8. **Every iteration leaves the next one better informed.** See section 9.
9. **Decisions are the owner's.** The agent lays out options and evidence; the owner decides.

## 2. Lifecycle of a work item

```
roadmap slice → Draft → Ready → In progress → In review → Done
                  │        │         │             │         │
            blocked by   owner's   small steps,  /done-check  owner
            a decision?  go-ahead  test with     hands over   merges
            decide first           each step
```

How much of this a change needs is the table "How much process" in `CLAUDE.md`: a small fix needs none of it, a bug fix needs a reproducing test and one reviewer, a roadmap slice needs all of it, and risky slices add an approach review and failure tests first.

**Ready** is a short check, not a gate that demands everything be known: requirements and criteria listed, nothing it depends on Open, scope and out of scope written, a planned test per criterion, the owner's go-ahead. A hard readiness gate recreates waterfall; discovery continues during the work.

**Done** is binding and is the checklist at the end of `docs/work-items/TEMPLATE.md`. `/done-check` hands an item over as In review; it becomes Done when merged.

## 3. Branches, commits and pull requests

- **Trunk-based.** `main` is always releasable. One short-lived branch per work item or fix, deleted after merge.
- **`main` is protected**, even with one developer: GitHub's ruleset `protect-main` lets a change in only by pull request, and only once the CI job `check` has passed.
- **Conventional Commits, one line**, naming the work item and criteria. No body, no trailers, no co-author or AI attribution; the author is a GitHub noreply address. `.githooks/commit-msg` rejects anything else.
- **Separate structural from behavioural commits.** Tidying that changes no behaviour is its own commit, so each can be read and reverted alone. A specification change is its own commit too, in the same pull request as the code it goes with.
- **Size:** reviewable in one sitting. Generated files, lockfiles and scaffolding do not count. There is no evidence for a particular line limit; reviewability is the test.
- **A pull request is its title**: one plain sentence that says what changed and names the work item or ADR. The description stays empty (owner's decision, 2026-12-12). The merge squashes the branch into one commit whose message is that title, so the title is what the history of `main` shows. The evidence, before-and-after screenshots for visible changes, and anything not verified go in the work item and the hand-over report.

## 4. Review

**Agent reviewers** are read-only and start in a fresh context, so they judge the change and not the author's reasoning. `/done-check` chooses them:

| Reviewer | When | Looks for |
|---|---|---|
| `change-reviewer` | Every work item and fix | Does it do what was asked; would the tests notice a break; can a newcomer read it |
| `security-reviewer` | Accounts, sessions, access rule, user data, webhooks, subprocesses, prompts, secrets | Access control, SSRF, injection, leaks |
| `reliability-reviewer` | Jobs, queue, workers, scheduler, pipeline stages | Lost or repeated work, races, unsafe retries |
| `ux-reviewer` | A visible change to a page | How the task feels, from screenshots |

A reviewer asked to find problems will always find some. Each finding is checked against the code before it is acted on, and nobody adds abstraction or tests for impossible cases because a reviewer mentioned them.

**The owner's review.** Things worth a human eye in agent-written code: a layer or option nobody needed; exceptions swallowed or turned into defaults; an access check missing on one path; logic duplicated where a helper existed; a data shape that differs between layers; comments that claim more than the code does.

## 5. Tools that carry the style

Confirmed by the owner on 2026-12-07 (OD-32); set up in the walking skeleton. Once in place, style is something the tools do, not something anyone argues about.

| Concern | Tool and setting | Note |
|---|---|---|
| Python format and lint | Ruff. Rule families `E, F, I, UP, B, SIM, C4`; ignore `E501` and the rules that conflict with the formatter | Do not select every rule; Ruff's own documentation warns against it. Complexity limits, if enabled, are generous tripwires |
| Python types | mypy in strict mode with the Pydantic plugin | SQLAlchemy 2 typing needs no plugin. One type checker gates; do not run two that disagree |
| Docstrings | No "missing docstring" lint | It forces noise. The policy is in `.claude/rules/code-style.md` |
| TypeScript lint | ESLint flat config: typescript-eslint `recommended-type-checked` and `stylistic-type-checked`, `eslint-plugin-react-hooks`, `jsx-a11y` | The `strict` preset is not stable across versions |
| TypeScript format | Prettier with the Tailwind class-sorting plugin, listed last | Formatting never goes through ESLint |
| Import boundaries | Two or three contracts: import-linter (Python), a restricted-paths rule (TypeScript) | Cheap, and the agent does not remember architecture between sessions |
| Format on edit | A `PostToolUse` hook on Edit and Write that formats the changed file | Installed: `.claude/hooks/format-on-edit.sh`. It uses the formatter installed in the edited file's project and does nothing until one is. It formats only; lint fixes on every edit would delete an import the next edit needs |
| The check | One command that runs format, lint, types and tests | Listed in `CLAUDE.md`; optionally run by a `Stop` hook for type checking |
| Accessibility | `jsx-a11y` lint, `@axe-core/playwright` on key pages with the target-size rule enabled | Automation finds a minority of problems; see section 7 |
| Secrets | A secret scan before commit and in CI | |

## 6. Test strategy

The stack is mostly input and output: HTTP, PostgreSQL, Redis, subprocesses, model calls. That shapes where tests are most valuable.

| Layer | What goes here | Runs against |
|---|---|---|
| Static | Formatting, lint, strict types for Python and TypeScript | every change |
| Unit | Pure logic: audio chunking, text and token alignment, segment building, date windows and timezones, playback URLs, search escaping and normalisation, message formatting, validators | nothing external; fast |
| Integration (the broad layer) | Everything whose behaviour is the database or the queue: constraints, access filters, `ILIKE` and trigram search, cross-segment matching, job claiming, leases, outbox, streams, migrations, the HTTP API | real PostgreSQL and Redis in containers, cleaned per test |
| Component | What a component shows in each state, tested through roles and visible text | Vitest and Testing Library |
| End to end | A handful of journeys, which are the key tasks of the design brief, at phone and desktop widths | browser, with the API real and the outside world faked |
| Smoke (opt-in, never in CI) | One real video through download, ASR and summary; one real message per platform | the real services, by hand on the target hardware |

- Each acceptance criterion is named in the test that proves it. Once the skeleton exists, CI lists criteria that have no test.
- A bug fix starts with a test that reproduces the bug.
- YouTube, yt-dlp, the speech models, the LLM and chat platforms sit behind adapters and are faked in tests, including their errors.
- Every resource has a cross-user test.
- Queue and worker tests include duplicate delivery, a worker killed before and after commit, a job that outlives its lease, SIGTERM during work, broker loss and replay.
- A test is never weakened, skipped or deleted to get a green run without a stated reason.

## 7. The interface

What "better" means is fixed in one page, `docs/ux/design-brief.md`: who uses the product, eight principles, and eight key tasks with targets. The floor every view must meet is `.claude/rules/ui-ux.md`: design tokens, every state designed, feedback sized to the wait, WCAG 2.2 AA, correct handling of English and Chinese text.

The agent must **look at what it builds**: screenshots at phone and desktop widths before a visible change is handed over. Automated accessibility checks find a minority of problems (published figures range from about a fifth to a half), so keyboard order, focus visibility and reflow are checked by hand on the key tasks, and a fuller pass is done once per milestone.

Deliberately not used: a component workshop with hosted visual diffing, snapshots of every component, a Lighthouse server, quantitative usability metrics, a full audit every iteration.

## 8. Security baseline

Security work happens inside each work item. The reference checklist is OWASP ASVS 5.0; the chapters that matter most here are authentication, session management, authorisation, encoding and sanitisation, validation, API, configuration and logging.

| Topic | Rule |
|---|---|
| Access control | Enforced in the data-access layer for every operation; a cross-user test for every resource. This is the most common serious web defect |
| Passwords | Argon2id at or above current OWASP minimums (at the time of writing: 19 MiB memory, 2 iterations, 1 degree of parallelism); parameters configurable |
| Sessions | Opaque tokens, hashes stored, HttpOnly + SameSite + Secure cookies, rotation and revocation, CSRF protection |
| Requests the server makes | Notification URLs: HTTPS, approved hosts only, resolved addresses checked against loopback, private, link-local and metadata ranges, connection pinned to the checked address, no redirects |
| Subprocesses | Library APIs where they exist; otherwise argument lists, no shell, validated IDs only, `--` before positional arguments |
| Untrusted text and the LLM | Transcripts and titles are separated from instructions in prompts, the model has no tools, output length and format are enforced in code. A summary travels on to chat platforms, so nothing derived from a transcript may trigger an action |
| Secrets | Not in source, images, Compose files or logs; destination credentials encrypted with a key kept outside the database |
| Supply chain | Lockfiles, exact pins, no prereleases, dependency and image scanning in CI, an SBOM at release (spec section 18.5) |

## 9. How each iteration knows what to improve

An agent starts every session with no memory. Whatever one session learns must be written where the next will read it. There are four such places, and each has one owner.

| What was learned | Where it goes | Who reads it next |
|---|---|---|
| A correction made twice; a rule that got in the way; a manual check that could be automated | The lessons step of `/done-check`: at most three proposed changes to `CLAUDE.md`, `.claude/rules/`, a skill, a test or a hook. Removing a line counts | Every later session, automatically |
| Something about the interface that confuses, slows or looks wrong | `docs/ux/findings.md`, with a severity, through `/ux-review` or by hand, in the owner's own words | The next work item touching that page |
| Where a piece of work stopped | The Progress note in the work item | The next session on that item |
| Work noticed and not done | Follow-ups in the work item, then the roadmap | Whoever picks the next slice |
| A question the specification does not answer | `docs/open-decisions.md`, then an ADR | Every slice it blocks |

The first row is the important one. It turns a mistake into a rule, a test or a hook once, in place of correcting it by hand every session, and it is also how rules get removed when the code has outgrown them.

## 10. Keeping documents true

| When this happens | Update, in the same pull request |
|---|---|
| A decision is made | `docs/open-decisions.md`; an ADR if there were real alternatives; the specification if it said otherwise |
| Behaviour differs from the specification | Stop. Either the code changes or the specification does, by the owner's choice |
| A numbered criterion is proven | `docs/traceability.md` |
| A work item changes state | The work item; `docs/roadmap.md` |
| A dependency changes | `docs/dependency-baseline.md` |
| A command or convention changes | `CLAUDE.md` or the rule in `.claude/rules/` |

## 11. What is enforced, and where

| Rule | Backed by |
|---|---|
| Secrets are not read | Deny rules in `.claude/settings.json` |
| Pushes, hard resets, package managers other than uv and pnpm, and destructive Docker commands need confirmation | Ask rules in `.claude/settings.json` |
| One-line commit message, no co-author line, noreply author address | `.githooks/commit-msg` (each clone runs `git config core.hooksPath .githooks` once); attribution switched off in `.claude/settings.json` |
| Formatting | Format-on-edit hook in `.claude/settings.json` (active once the skeleton installs the formatters) |
| Format, lint, types, tests, migrations from empty, container builds, criteria without a test, secret scan | CI (with the skeleton) |
| Everything else | Guidance, checked by the reviewers and the owner |

Permission rules match command text and can be sidestepped by an unusual spelling of a command. They are a safety net; the rule itself still has to be followed.

## 12. Deliberately left out

- A full spec-driven toolkit with a constitution and per-feature specification, plan, research and task files.
- A hard definition-of-ready gate; mandatory test-first for everything; story points and sprints.
- An ADR for every confirmed default; an index of work items; a line limit on pull requests or functions.
- A repository layer, dependency-injection container or event bus by default.
- A consumer-driven contract testing framework.

## Sources

Read on 2026-12-07.

- **Agent practice and spec-driven work:** Claude Code best practices, memory and hooks documentation (`code.claude.com/docs`); GitHub Spec Kit; Kiro specs documentation; the AGENTS.md convention; Birgitta Böckeler's comparison of spec-driven tools (`martinfowler.com`); Addy Osmani on specifications for agents; Kent Beck on augmented coding; Every's guide to compound engineering; OpenAI's write-up on harness engineering; Thoughtworks Technology Radar entries on the feedback flywheel, risk-tiered oversight, documentation sprawl and instruction bloat; Simon Willison's agentic engineering patterns; HumanLayer on writing an instruction file; arXiv 2602.11988 on whether context files help agents.
- **Readability and structure:** PEP 8 and PEP 257; the Google Python and TypeScript style guides; FastAPI's documentation and its own lint configuration; SQLAlchemy 2 declarative typing; the React documentation ("You Might Not Need an Effect", choosing state structure); the Next.js App Router documentation; Ruff and typescript-eslint documentation; the published Ousterhout–Martin discussion of *Clean Code*; Sandi Metz, "The Wrong Abstraction"; Kent C. Dodds, "AHA Programming"; "Locality of Behaviour"; the cognitive-load essay; Martin Fowler on YAGNI; Dan North's CUPID; fastapi-best-practices; *Cosmic Python* on the repository pattern; Jimmy Bogard on vertical slices; bulletproof-react's project structure; "Please Stop Using Barrel Files"; arXiv 2007.12520 on cognitive complexity.
- **Work sizing, review, decisions, branching:** Google Engineering Practices; the Scrum Guide; Mike Cohn on the definition of ready; MADR 4.0; Michael Nygard on ADRs; AWS guidance on the ADR process; trunkbaseddevelopment.com; Conventional Commits 1.0.0.
- **Testing:** Martin Fowler, "The Practical Test Pyramid"; Kent C. Dodds, "The Testing Trophy"; Playwright best practices, accessibility testing and screenshot documentation; Celery documentation on idempotent tasks; Testcontainers for Python.
- **Interface:** Nielsen Norman Group on the ten heuristics, severity ratings, empty states, error messages, confirmation dialogs, progress indicators, response times, skeleton screens, heuristic evaluation and testing with five users; WCAG 2.2 and its Understanding documents; WebAIM Million; Deque's automated-coverage report; the UK government's 2017 audit of testing tools; W3C internationalisation guidance on language declarations, language tags, styling by language, line breaking and string search; web.dev on Core Web Vitals and `content-visibility`; shadcn/ui theming; Anthropic's frontend-design skill.
- **Security:** OWASP ASVS 5.0.0; OWASP Top 10 2025; OWASP cheat sheets for SSRF prevention, OS command injection, password storage and secrets management; OWASP Top 10 for LLM applications; Simon Willison, "The lethal trifecta".

Limits of that research, stated so that nobody relies on more than was checked:

- No study was found that measures whether written style rules improve the readability of agent-written code. The one study of instruction files measured task success and found little benefit from long files, which is the reason these are short.
- No numeric limit on function length, file length, complexity or pull-request size is supported by evidence; published advice varies by an order of magnitude. None is set here.
- The test pyramid and the testing trophy disagree; the shape above is a judgment for this I/O-heavy stack.
- A single reviewer's severity ratings are unreliable by Nielsen Norman Group's own account; the owner's rating is final.
- Figures on automated accessibility coverage disagree (a vendor reports 57% of issues by volume; an independent test found 17 to 41%).
- NIST SSDF could not be opened and is not cited in detail; OWASP ASVS level definitions were not read.
- Some design advice for agents (bold fonts, motion, atmospheric backgrounds) conflicts with a reading-first product and a Chinese-capable system font stack; it is not followed here.
- The lists of typical agent failure modes are practitioner reports, not controlled studies.
