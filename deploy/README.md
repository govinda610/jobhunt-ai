# Running Kabootar on a server

One small server for a few invited people. Each person has their own Unix account, bot, files and browser; the app and the
approval service run under a third account that no bot can write to.

```
phone / laptop ──https──> nginx ──> kabootar (account: kabootar)      the app, sign-in, approvals, Telegram
                                      │  ▲
              desk.sock (one each)    ▼  │  gate.sock: propose, check, start, done
                         kabootar-desk@ACCOUNT ── bot (Pots)                         (account: one per person)
                                                    │  safe.sock: four questions
                         kabootar-safe@ACCOUNT ◀───┘                                 (account: ACCOUNT-safe)
                           Google login, their browser and its port, sending
```

- **The gate** (`/run/kabootar/gate.sock`). A bot asks for a yes here. The kernel says which account is calling, so there is no
  secret to leak, and there is no operation that says yes. Yes and no come only from the app, or from a tap in Telegram on the
  message the service itself sent.
- **The desk** (`/run/kabootar-desk/ACCOUNT/desk.sock`) reads and writes one person's files as that person, and answers only the app.
- **The safe** (`/run/kabootar-safe/ACCOUNT/safe.sock`, `kabootar/safe.py`) holds what a bot must not have: the person's Google login
  (`/var/lib/kabootar-safe/ACCOUNT`), their own key to web-search-mcp and the port of their browser (`/etc/kabootar/safes/ACCOUNT.env`, root only). The app asks it
  for the live browser and to send what was approved. The bot's account gets four answers: `gws` for reading (codes and sign-in links are hidden; `deploy/gws` is the
  client), a sign-in code for a job site (`jh code`), a printed page, and its backup put into Drive. The bot itself works in the browser with an agent token
  (`setup_cli.py agent-token NAME`), which can't act as the person. `BROWSER_DOOR=owner,NAME` in the browser server's `.env` holds what its tabs want to send until the service says yes
  (`kabootar/door.py`); the models it asks use the key in `/etc/kabootar/models/auth.json`, handed to the service by systemd. `chrome-ports.sh` keeps every other account off the browsers' ports and the screen.
- **Telegram.** One bot for everyone. The service holds its token; each Pots connects to `127.0.0.1:8791` with a made-up one and sees
  only its own person's messages (`telegram-here.mjs`).

## First time

1. Point a hostname at the server.
2. Put the programs everyone shares in `/opt/career-tools`, owned by root: `node/` (Node 24), `lib/node_modules/` with
   `pi-durable-bot` and `@googleworkspace/cli`, and `bin/` with `pots`, `pi`, `gws`, `ws`, `jh`, `tectonic`, `rendercv`.
3. Put the model logins everyone shares in `/etc/kabootar/models/` (`auth.json`, `models.json` from `~/.pi/agent`), mode 600.
4. `sudo deploy/install.sh kabootar.example.com`
5. Add the owner, whose bot exists already, and print a link that lets them in:
   `sudo -u kabootar ... python3 -m kabootar person ID "Name" ACCOUNT --owner --ready`, then `... link ID`.
   Their safe: `printf %s "$THEIR_TOKEN" | sudo deploy/safe.sh ACCOUNT PORT` (the token and Chrome port of their web-search-mcp profile), and in the bot's `career.env` an agent
   token as `MCP_AUTH_TOKEN` and `JH_SAFE=/run/kabootar-safe/ACCOUNT/safe.sock`.
   Everyone else: the owner taps the person icon in the app, then "Invite someone". Their account is made when they use the link.

## Google

One "Web application" OAuth client for the server, in a Google Cloud project with the Gmail, Calendar, Drive and People APIs on.
Redirect address: `https://HOSTNAME/google/callback`. Save its JSON as `/var/lib/kabootar/google.json` (owner `kabootar`, mode 600).
**Publish the app to production** (Google Auth Platform, Audience): in "Testing", every sign-in ends after 7 days. Without Google's
review people see "Google hasn't verified this app" once, and up to 100 people can use it.

## Telegram

`python3 -m kabootar telegram FILE` with `TELEGRAM_BOT_TOKEN=...` from @BotFather, then restart. People connect in the app.

## Later

- Update: `sudo /opt/kabootar/app/deploy/install.sh`. The bots' own copies (`~/jobhuntai`) are updated by their owner's review.
- What the service says: `journalctl -u kabootar`, `journalctl -u kabootar-desk@ACCOUNT`, `journalctl -u kabootar-safe@ACCOUNT`. Making someone's account: `/var/log/kabootar-ID.log`.
- Someone lost their password: "New sign-in link" next to their name in the app, or `python3 -m kabootar link ID`.
- Someone leaves: `sudo deploy/remove-person.sh ID --yes` deletes their account and everything in it.
- Backups: `/var/backups/kabootar`, nightly, 14 days.
