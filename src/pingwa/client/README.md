# pingwa (client)

[![PyPI](https://img.shields.io/pypi/v/pingwa.svg)](https://pypi.org/project/pingwa/)
[![Python](https://img.shields.io/pypi/pyversions/pingwa.svg)](https://pypi.org/project/pingwa/)
[![License: MIT](https://img.shields.io/pypi/l/pingwa.svg)](https://github.com/grzgrzgrz3/pingwa-client/blob/main/LICENSE)

**WhatsApp alerts and questions from any tool or agent, to you and your team.** Built on the official Meta Cloud API, no QR code, your WhatsApp is never linked.

Zero setup: no Meta account, no templates, no dashboard. Text "join", get an API key,
`curl → WhatsApp in 60s`. Two-way: your script or agent asks, you tap a button to
answer. From your terminal, a hook URL or an MCP client.

<!-- mcp-name: io.github.grzgrzgrz3/pingwa -->

This is the **open-source (MIT) pingwa client**: a CLI, a tiny HTTP client, and an
MCP server. It talks to a pingwa backend (the hosted service at
https://pingwa.dev, or your own). The backend is separate and private;
this client is not.

## Install & use

No install needed with [uv](https://docs.astral.sh/uv/):

```bash
export PINGWA_KEY=pw_your_key          # get one: send "join pypi" on WhatsApp to the service number
uvx pingwa send "build finished ✅"     # notify your own phone
echo "deploy done" | uvx pingwa send -  # from stdin
uvx pingwa ask "Deploy to prod?" --button yes --button no   # wait for a reply from your phone
uvx pingwa replies                      # pull messages your phone sent back (out-of-band steering)
uvx pingwa send "deploy done" --to team # you + every team member (--ack: an "On it" button)
uvx pingwa ask "Who takes it?" --to team  # first answer wins; --mode all collects everyone's
uvx pingwa send "web down" --action ack --action snooze --topic web  # Ack + Snooze 1h buttons
uvx pingwa me                           # plan / quota / reply-window
uvx pingwa keys                         # list active API keys (up to 10 named keys per number)
uvx pingwa keys revoke ci               # revoke one by name (or reply 'revoke ci' on WhatsApp)
uvx pingwa upgrade                      # get a Stripe link to go Pro (no password needed)
uvx pingwa send "x" --json              # raw JSON response
```

**AI agents:** don't ask your human to copy-paste a key — drive the registration
yourself (`POST /v1/registrations`; full recipe in
[llms.txt](https://pingwa.dev/llms.txt)). The human only taps one WhatsApp link;
the key is claimed by you and never travels through the chat. Works for existing
accounts too — it mints an additional named key.

Exit codes: `0` ok · `2` missing key · `3` quota exceeded · `1` other.
Override the backend with `PINGWA_BASE_URL` or `--base-url`.

## Compared with other ways to send WhatsApp notifications

pingwa.dev is not PingWA (pingwa.in) or PingWapi (pingwapi.com): no QR code, no linked device, official Meta Cloud API, pingwa's own number.

| Option | Cost | Works headless (server/cron/CI) | ToS-compliant | Ban risk to your number | Can message others | Setup time | Two-way buttons |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CallMeBot | Free, for personal use only | Yes: one HTTPS GET | Not stated: CallMeBot does not say how it connects to WhatsApp | Your account is not linked: you message a bot and get a key | No: only yourself | Minutes, when the bot takes new users (it was full on 2026-12-07) | No: text out only, no replies |
| pywhatkit | Free (MIT licence) | No: it opens WhatsApp Web in a desktop browser and clicks with pyautogui | No: WhatsApp's terms bar auto-messaging from a personal account | Yes: your own account sends, and WhatsApp can ban it | Yes: any contact or group, from your own account | pip install, then stay logged in to WhatsApp Web on a desktop | No |
| WAHA / Evolution API | Free and open source; you pay for the server you run it on | Yes: a Docker container; your phone stays linked to it | No: unofficial clients of WhatsApp Web (Evolution API can also use the official Cloud API) | Yes: the number you link can be banned | Yes: any contact or group | A Docker container and a QR code scan | WAHA: buttons deprecated ("Buttons do not work at the moment"), list messages marked fragile. Evolution API: has a send-buttons endpoint |
| Green API (hosted QR) | Free Developer plan (3 chats); Business $12 a month per instance | Yes: a hosted REST API; your phone stays linked to it | No: a linked-device gateway (Green API also sells the official API as a separate product) | Yes: higher than on the official API, in Green API's own words | Yes: any contact or group (3 chats on the free plan) | Minutes: create an instance, scan a QR code | Yes, in beta |
| Twilio | $0.005 a message plus Meta's fee; the trial has 100 WhatsApp messages | Yes: REST API | Yes: the official WhatsApp Business Platform | None to a personal number: you register a business sender | Yes: any number; templates outside the 24-hour window | Sandbox: minutes; the session expires 3 days after you join. Production: Meta business verification and a number that is not on WhatsApp | Yes: WhatsApp reply buttons |
| Meta Cloud API direct | Meta's per-message fees; 1,000 service messages a month free per number | Yes: REST API | Yes: it is the official API | None to a personal number: it needs a number that is not on WhatsApp | Yes: at first 250 people per 24 hours for messages you start, more after verification | A Meta developer app, a business portfolio, a spare phone number and approved templates | Yes: up to 3 reply buttons |
| Telegram bot | Free | Yes: HTTPS Bot API | Yes: Telegram's official Bot API (not WhatsApp) | None: a bot needs no phone number | Yes, after each person messages the bot first | Minutes: /newbot with BotFather | Yes: inline keyboards |
| ntfy / Pushover | ntfy: free up to 250 messages a day, or self-host. Pushover: $4.99 once per platform | Yes: one HTTP POST | Yes: their own apps (not WhatsApp) | None: no WhatsApp account is involved | Yes, if they install the app | Minutes: install the app, pick a topic or a key | ntfy: up to 3 action buttons. Pushover: acknowledge only |
| Gotify | Free and open source (MIT); you run the server yourself | Yes: one HTTP POST to your own server | Yes: its own app (not WhatsApp) | None: no WhatsApp account is involved | Yes, if each person gets an account on your server and the Android app or web UI | A Docker container on a server you run, then the Android app | Web UI only: buttons that send an HTTP request. The Android app has none |
| pingwa | Free: 30 messages a month, and every send counts. Paid plans for more | Yes: one HTTPS POST | Yes: the official Meta Cloud API | None: you never link your number; pingwa's own number sends | No: your own phone; on the Team plan also teammates who opt in | About 60 seconds: one WhatsApp message to pingwa gets you an API key | Yes: up to 3 reply buttons inside the 24-hour reply window (numbered options outside it); the answer comes back to your code |

Checked on 2026-12-07. Sources for every cell about another product, and when to
pick each one instead of pingwa:

- [Every option compared](https://pingwa.dev/compare)
- [Send a WhatsApp notification from Python](https://pingwa.dev/python)
- [pingwa vs CallMeBot](https://pingwa.dev/vs/callmebot)
- [pingwa vs pywhatkit](https://pingwa.dev/vs/pywhatkit)
- [pingwa vs Twilio](https://pingwa.dev/vs/twilio)
- [pingwa vs WAHA and Evolution API](https://pingwa.dev/vs/waha-evolution)
- [pingwa vs a Telegram bot](https://pingwa.dev/vs/telegram)
- [pingwa vs Baileys](https://pingwa.dev/vs/baileys)

## Webhooks

Prefer PUSH over polling `replies`? Register HTTPS endpoints and pingwa POSTs
every inbound WhatsApp message to them:

```bash
uvx pingwa webhooks                                   # list your webhooks
uvx pingwa webhooks add https://your-host/pingwa-hook # returns a signing SECRET, shown ONCE
uvx pingwa webhooks rm https://your-host/pingwa-hook  # by id, or by exact url
```

`add` prints a `whsec_...` secret **once** — store it now; it never appears
again. Each delivery carries an `X-Pingwa-Signature: sha256=<hex>` header (an
HMAC-SHA256 of the raw body under that secret) — verify it and reject anything
that fails. Full verification recipe and payload shape:
[llms.txt](https://pingwa.dev/llms.txt). Up to 5 active webhooks per account; to
rotate a secret, `rm` then `add` again.

## Scheduled messages

pingwa's server can send the message later, so nothing of yours has to keep running:

```bash
uvx pingwa schedule add "Take the pills" --cron "0 9 * * *" --name pills  # daily 09:00
uvx pingwa schedule add "Stand up" --every 3600                         # every hour
uvx pingwa schedule add "Call mum" --at 2026-12-24T18:00 --tz Europe/Warsaw
uvx pingwa schedule                    # list (pause, resume, rm <name> too)
```

The timezone defaults to your phone country's. A scheduled message usually arrives
outside WhatsApp's 24 hour window, so it is sent as a template and counts toward your
monthly quota. From WhatsApp: `schedules` lists them, `cancel <name>` removes one.

## Actions without a public address

An action created without a `target_url` (POST /v1/actions, see
[llms.txt](https://pingwa.dev/llms.txt)) is delivered by pull: `pingwa listen` waits for
taps and runs a local command for each one, so a Home Assistant box or a home server behind
a router needs no port forwarding.

```toml
# listen.toml
[listen]
timeout = 10   # seconds a command may run (below the server's 15)

[actions]
# action id or label = command (split like a shell would, never run through one)
"Open garage" = "curl -fsS -X POST http://homeassistant.local:8123/api/webhook/open-garage"
```

```bash
PINGWA_KEY=pw_... uvx pingwa listen --config listen.toml
```

The key only needs the `actions:listen` scope. The command's exit status is the result
(0 = done); its first output line goes back to WhatsApp. An action missing from the config
runs nothing and the person is told it could not run. A tap nobody takes within 60 seconds
never runs later. It runs at most 4 commands at once and asks only for as many taps as it
can start now; a tap that could no longer finish within the server's 15 seconds is skipped
(nothing runs; the person is told there was no answer). Commands never see PINGWA_KEY. It
reconnects on its own; run it as a service (systemd, Docker).

## MCP server

Same tools on stdio and remote: `notify(text, image_url?, to?, ack?, actions?, topic?, ref?)`,
`ask(text, buttons?, timeout?, to?, mode?)`,
`check_replies(since?, wait?)`, `check_status()`, `upgrade()`,
`schedule(text, at? | every_s? | cron?, timezone?, name?)`, `list_schedules()`,
`cancel_schedule(name)`.

Local (stdio) — for Claude Desktop / Claude Code:

```json
{
  "mcpServers": {
    "pingwa": {
      "command": "uvx",
      "args": ["pingwa", "mcp"],
      "env": { "PINGWA_KEY": "pw_your_key" }
    }
  }
}
```

Remote (Streamable HTTP, no install):

```json
{
  "mcpServers": {
    "pingwa": {
      "url": "https://pingwa.dev/mcp",
      "headers": { "Authorization": "Bearer pw_your_key" }
    }
  }
}
```

`to` ("team", or member names) sends to your team instead of only your phone: members
join from their own WhatsApp with an invite link, so nobody is messaged who did not opt in.
`ack` adds an "On it" button; the first tap wins and the others are told who took it.

Every error carries an `action` hint, so an agent knows what to do next.

## Tools that can only call a URL

Shopify, Stripe, forms and uptime monitors can't send an `Authorization` header. Create a
hook URL (`POST /v1/hooks` with a `preset`, or `{"name": "..."}`) and paste
`https://pingwa.dev/h/hk_...` into the tool: every request becomes a WhatsApp message.
Recipes: https://pingwa.dev/use-cases · features and prices at a glance: [llms.txt](https://pingwa.dev/llms.txt) · full reference: [llms-full.txt](https://pingwa.dev/llms-full.txt).

## What it sends

Only your message text and your key, to the pingwa backend you point it at — over
HTTPS. Nothing else. Messages go to your own phone, or to team members who joined from
their own phone with `to`; never to a number that did not opt in. See the service's
[/privacy](https://pingwa.dev/privacy).

## License

MIT — see `LICENSE` in the repository root. It covers this client package only
(`src/pingwa/client/`); the pingwa server is separate, private, and not
published. See `NOTICE` for the exact boundary.
