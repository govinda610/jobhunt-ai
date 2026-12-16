# What the user asked for (2026-12-16), consolidated from his messages

Users: the primary user, then their spouse, then some friends. India-first (Bengaluru), also global/remote.

Shape
- A durable, 24/7 agent built on the Pi coding agent harness + Pi Durable. Don't build a new harness; add only what
  is missing (heartbeats, reminders, schedules). Connectable to Telegram. Deploy later on a VPS for remote access.
- Minimum tools: read, write, edit, bash + CLIs (the web-search MCP's `ws` CLI, Google Workspace CLI `gws`, others).
  Custom tools only when truly needed. Simple, readable, easy to maintain, extend and update. Robust, not brittle.
- Use the web-search MCP as a CLI (saves context tokens). Add things to the web-search MCP if it is missing them.
- A UI comes at the very end. The old deer-flow app and UI are removed.

Job search
- Onboarding like his Eklavya AI tutor: asks what the user wants, where they want to be, ambitions, goals; prepares
  them accordingly. High-grade onboarding.
- Collect all of the user's resumes; compile a detailed master CV. Starter resume templates; the user can bring or
  customise their own; tailored resume per job from the template the user likes; cover letters.
- Find jobs the user wants; fresh postings; verify postings; keep a running, updated job database; any and all
  portals, India-specific ones included; jobs that are relevant, recent, open, fit the criteria.
- Keep: Ghost score (GLS), FitRanker, user profile + preferences, CTC/LPA framework.
- Apply on the user's behalf (fill forms, everything required) when the user approves; a YOLO mode too.
- Track all applications and where each stands; remind the user; interview tracking.
- Track pay scales. Company reviews are important: culture, what they ask in interviews for different roles.
  (A question bank is NOT needed.)
- Use best practices that actually get calls. Go through the user's network / LinkedIn to find people who can
  refer them for specific postings; ask for referrals; build the network; follow people likely to recruit them
  (recruiters, senior managers, directors, people in hiring positions).
- Reply on the user's behalf on email.
- Writing must not sound AI-generated; match the user's own style.
- Use browser tools (logged-in browser, CDP) to use the user's own logged-in sites.

Freelancing
- Find freelance jobs, apply to them, manage the whole freelancing side (clients, replies, etc.).

Quality bar
- Complete: not missing anything that makes job search easiest and maximises getting a better job, better pay,
  jobs most likely to respond. Borrow from popular open-source projects (as of Dec 2026) and go beyond them.
- No unnecessary complexity or scope creep that doesn't add value.
