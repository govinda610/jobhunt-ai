# JobHunt AI

A durable personal career agent: job search, the people who can refer or hire you, applications, interviews,
offers and freelancing, run for you on a schedule, in its own app (**Kabootar**, a pigeon that carries your letters) and in
Telegram. Nothing goes out in your name until you have read it and said yes.

**Try it with made-up people:** `python3 -m kabootar.demo`. The plan is [`PLAN.md`](PLAN.md); running it on a server is
[`deploy/README.md`](deploy/README.md).

## From other agents

In the app: Me, **Your other agents**, make a key. Then Claude Code (`claude mcp add --transport http kabootar https://HOST/mcp --header "Authorization: Bearer KEY"`),
anything else that speaks MCP, or a terminal:

```
uv tool install git+https://github.com/govinda610/jobhunt-ai   # brings `kabootar`
kabootar login https://HOST
kabootar jobs words="data analyst" limit=5
kabootar ask "Which of these should I apply to first?"
```

They can look things up, add a job and ask the bot for work. They can't say yes: whatever goes out still waits for you.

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
kabootar/        the app and the approval service (no bot can write to it)
deploy/          one script for a server, one for a new person
jh/resume_templates/  the resume gallery (HTML, LaTeX, RenderCV) with previews and a fictional sample
skills/          agent playbooks, with their templates (cover letter, invoice, outreach)
bot/             persona, preferences example, per-bot MCP config, routine definitions
private/         personal data, git-ignored
```

The earlier deer-flow based prototype was removed on 2026-12-16.
