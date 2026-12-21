# JobHunt AI

A durable personal career agent: job search, the people who can refer or hire you, applications, interviews,
offers and freelancing, run for you over Telegram on a schedule, asking before anything consequential.

**Status:** planning done, build starting. See [`PLAN.md`](PLAN.md).

## How it is built

- **Host:** [Pots](https://github.com/Crokily/pi-durable-bot) on [Pi Durable](https://docs.earendil.com/pi/latest/durable):
  durable runs, Telegram, routines and reminders, memory. No harness code of our own.
- **Capabilities:** command-line tools the agent calls from bash: a self-hosted web-search/jobs/browser server
  (`ws`), the Google Workspace CLI (`gws`), and `pots` itself.
- **Our code:** `jh`, a small deterministic Python CLI over one SQLite file per person (jobs, applications,
  contacts, gigs, events; fit and ghost scores; CTC maths; approvals).
- **Our playbooks:** Agent Skills (`skills/<name>/SKILL.md`) that work in Pots, the pi CLI, Claude Code or Codex.

## Layout

```
PLAN.md          the plan (single source of truth)
AGENTS.md        instructions for coding agents working on this repo
jh/  tests/      the jh CLI
jh/resume_templates/  the resume gallery (HTML, LaTeX, RenderCV) with previews and a fictional sample
skills/          agent playbooks, with their templates (cover letter, invoice, outreach)
bot/             persona, preferences example, per-bot MCP config, routine definitions
private/         personal data, git-ignored
```

The earlier deer-flow based prototype was removed on 2026-12-16.
