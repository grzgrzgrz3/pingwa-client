"""pingwa MCP server over stdio — for Claude Desktop / Claude Code and any
stdio MCP client. Run via `pingwa mcp`. Authenticates with PINGWA_KEY from the
environment.

Tool contract (frozen — tools are added, never renamed/changed):
notify, check_status, upgrade, ask, check_replies; added in sched-01: schedule,
list_schedules, cancel_schedule.
"""
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from pingwa.client import tools
from pingwa.client.http import PingwaClient

INSTRUCTIONS = (
    tools.ONE_LINER + " "
    "Use `notify` to tell the human something happened (build done, task finished); add "
    "`ack` for an \"On it\" button on a team alert. "
    "Use `ask` to ask a question and BLOCK until the human answers on WhatsApp — they can "
    "reply with free text (steer you: 'use the other API', 'ship it') or tap one of up to "
    "3 buttons; the reply comes back to you. By default messages go to the key owner's own "
    "phone; `to` (\"team\" or a list of team member names) reaches the team, where the first "
    "answer wins (`ask` with `mode` \"all\" collects everyone's). Use `check_replies` to pull "
    "any inbound WhatsApp messages the human sent (poll for out-of-band instructions). Use "
    "`check_status` to see plan and remaining quota, and `upgrade` when quota runs out to "
    "get a Stripe link for the human to open (no password needed). "
    "You cannot send anything later yourself (your session ends): to remind the human at a "
    "time, or every day, use `schedule` and tell them the registered local time it returns; "
    "`list_schedules` and `cancel_schedule` manage them. "
    "Set PINGWA_KEY (a pw_... key) in the environment; without it, tools return an "
    "actionable error explaining how to get one."
)


def register_tools(mcp: FastMCP, get_client) -> FastMCP:
    """Attach the frozen pingwa tool set to `mcp`. `get_client()` is called per
    invocation to obtain a PingwaClient — from the env (stdio) or the request's
    Authorization header (remote). Shared by both transports so the tool contract
    is defined exactly once."""

    @mcp.tool()
    def notify(
        text: Annotated[
            str,
            Field(description="The message to send (1-1024 characters). Goes to the "
                  "key owner's own phone unless `to` names the team or members."),
        ],
        image_url: Annotated[
            str | None,
            Field(description="Optional public https image link (screenshot, chart, "
                  "diff). Delivered as an image with `text` as the caption when the "
                  "24h reply window is open; text-only otherwise."),
        ] = None,
        to: Annotated[
            str | list[str],
            Field(description='Who gets it: "me" (default, the key owner\'s own phone), '
                  '"team" (the owner plus every active member of the account\'s team), or '
                  'a list of team member names or ids (and "me"). Each recipient counts '
                  'as one message.'),
        ] = "me",
        ack: Annotated[
            bool,
            Field(description='Add an "On it" button (copies inside the 24h window; a '
                  "closed window gets the plain message). To a team the first tap wins "
                  "and the others are told who took it. Read the tap with "
                  "`check_replies`."),
        ] = False,
        actions: Annotated[
            list[str | dict] | None,
            Field(description='Buttons under the alert, up to 3: an action id (one of '
                  'the number\'s actions), "ack" (the "On it" button), "snooze" (mutes '
                  'this `topic` for 1h) or {"snooze": minutes}. A tap runs the action '
                  "with `ref` as context. Do not combine with `ack`."),
        ] = None,
        topic: Annotated[
            str | None,
            Field(description="What the alert is about (letters, digits, . _ : / -; at "
                  "most 64), e.g. the monitor's name. Needed by a snooze button; while "
                  "snoozed, sends with this topic are suppressed (nothing sent)."),
        ] = None,
        ref: Annotated[
            str | None,
            Field(description="Your own string (at most 256), e.g. an incident id, sent "
                  "back with an action's run as context.ref."),
        ] = None,
        priority: Annotated[
            str | None,
            Field(description='"urgent", "normal" (default) or "low". During the human\'s '
                  "quiet hours a normal or low notification is held and comes when they "
                  "end (several as one message); urgent comes at once. Use urgent only "
                  "for what cannot wait: an outage, a failed payment run."),
        ] = None,
    ) -> str:
        """Send a one-way WhatsApp notification to the account owner's own phone.

        `text` is the message (1-1024 chars). `image_url` (optional) is a public https
        image link — a screenshot, chart or diff — delivered as an image with `text` as
        the caption when the user's 24h window is open (otherwise text only).

        Behavior: queues one WhatsApp message and returns a confirmation with the queued
        message id. Counts against the monthly quota. Does not block or return a reply.
        Raises an actionable error (with a fix hint) on quota exhaustion or bad/missing key.

        When to use: to tell the human something happened when you do NOT need an answer —
        a build finished, a job failed, a long task is done, a deploy shipped. When you
        need the human to answer or decide, use `ask` instead. `to` (optional, default
        "me") sends it to the team or named team members instead: one message each.
        `ack` (optional) adds an "On it" button: "who is on it" for a team alert.
        `actions` / `topic` / `ref` (optional) put Ack, Snooze or one of the number's
        actions under the alert as buttons. `priority` (optional) says whether it may wait
        for the end of the human's quiet hours.
        """
        return tools.notify_tool(get_client(), text, image_url, to, ack, actions, topic, ref,
                                 priority)

    @mcp.tool(name="check_status")
    def check_status() -> str:
        """Show the pingwa account's plan, remaining monthly quota, and whether the
        24h WhatsApp reply window is currently open.

        Behavior: read-only. Sends no WhatsApp message, changes nothing, and uses no
        quota — safe to call at any time. Returns a short human-readable summary: plan
        tier (Free/Pro), messages left this month, when the quota resets, and whether
        the reply window is open.

        When to use: before a batch of `notify`/`ask` calls to confirm quota remains;
        after any tool raises a quota error, to see how much is left and when it resets;
        or to decide whether to call `upgrade`. Takes no parameters. This is the only
        tool that reports account state — it never sends anything.
        """
        return tools.status_tool(get_client())

    @mcp.tool()
    def upgrade() -> str:
        """Get a link to raise the account's monthly quota by upgrading to Pro.

        Behavior: creates no charge itself and sends no WhatsApp message. Returns a
        Stripe Checkout URL for the human to open and pay — no pingwa password needed,
        the card is handled by Stripe. If the account is already Pro, returns a Stripe
        billing-portal URL to manage or cancel the subscription instead.

        When to use: when `notify`/`ask` fail with a quota-exhausted error, or when
        `check_status` shows the monthly quota is low or spent. Hand the returned URL to
        the human to open — you cannot complete the payment yourself. Takes no parameters.
        """
        return tools.upgrade_tool(get_client())

    @mcp.tool()
    def ask(
        text: Annotated[
            str,
            Field(description="The question to ask the human on WhatsApp."),
        ],
        buttons: Annotated[
            list[str] | None,
            Field(description="Optional list of up to 3 tappable reply buttons. Omit "
                  "to invite a free-text answer the human types on their phone (use "
                  "this to let them steer you mid-task)."),
        ] = None,
        timeout: Annotated[
            int,
            Field(description="Seconds to block waiting for the reply (max 90). On "
                  "timeout the question was still delivered; the answer stays "
                  "retrievable via `check_replies`."),
        ] = 60,
        to: Annotated[
            str | list[str],
            Field(description='Who gets it: "me" (default, the key owner\'s own phone), '
                  '"team" (the owner plus every active member of the account\'s team), or '
                  'a list of team member names or ids (and "me"). Each recipient counts '
                  'as one message.'),
        ] = "me",
        mode: Annotated[
            str | None,
            Field(description='To a team: "first" (default, the first answer wins and the '
                  'others are told) or "all" (collect every recipient\'s answer; at the '
                  "timeout, the answers so far and who is still pending)."),
        ] = None,
    ) -> str:
        """Ask the human a question on WhatsApp and BLOCK until they reply (or timeout).

        `text` is the question. `buttons` (optional, up to 3) render as tappable reply
        buttons; omit them to invite a free-text answer the human types on their phone.
        `timeout` is seconds to wait (max 90).

        Behavior: sends one WhatsApp message and waits synchronously for the human's
        answer, up to `timeout` seconds. Counts against the monthly quota. Returns the
        human's reply — free text and/or the chosen button. On timeout, returns a note:
        the question was still delivered and the answer stays retrievable later via
        `check_replies`.

        When to use: whenever you need a human decision before continuing — approval to
        proceed, a choice between options (use `buttons`), or free-text steering mid-task
        ('use the other API', 'ship it'). For a one-way heads-up that needs no answer,
        use `notify` instead; to fetch a late answer after a timeout, use `check_replies`.
        `to` (optional, default "me") asks the team or named members: the first answer
        wins and the reply names who gave it; `mode="all"` collects every answer.
        """
        return tools.ask_tool(get_client(), text, buttons, timeout, to, mode)

    @mcp.tool(name="check_replies")
    def check_replies(
        since: Annotated[
            str | None,
            Field(description="Cursor from a previous call; pass it back to get only "
                  "messages newer than that point. Omit on the first call."),
        ] = None,
        wait: Annotated[
            int,
            Field(description="Seconds to long-poll for a message to arrive before "
                  "returning (0 = return immediately with whatever is buffered)."),
        ] = 0,
    ) -> str:
        """Pull inbound WhatsApp messages the human sent to pingwa — out-of-band
        instructions, or a late answer to an `ask` that timed out.

        `since` is a cursor from a previous call (pass it back to get only newer
        messages). `wait` long-polls up to that many seconds for a message to arrive
        (0 = return immediately with whatever is buffered).

        Behavior: read-only. Sends no WhatsApp message and uses no quota. Returns any
        inbound messages plus a new cursor.

        When to use: to poll for messages the human sent on their own initiative
        (steering you between tasks), or to collect the answer to an earlier `ask` that
        returned on timeout. Store the returned cursor and pass it back as `since` so you
        only see new messages. Unlike `ask`, this never sends a question — it only reads.
        """
        return tools.check_replies_tool(get_client(), since, wait)

    @mcp.tool()
    def schedule(
        text: Annotated[str, Field(description=SCHEDULE_TEXT)],
        at: Annotated[str | None, Field(description=SCHEDULE_AT)] = None,
        every_s: Annotated[int | None, Field(description=SCHEDULE_EVERY)] = None,
        cron: Annotated[str | None, Field(description=SCHEDULE_CRON)] = None,
        timezone: Annotated[str | None, Field(description=SCHEDULE_TZ)] = None,
        name: Annotated[str | None, Field(description=SCHEDULE_NAME)] = None,
        buttons: Annotated[list[str] | None, Field(description=SCHEDULE_BUTTONS)] = None,
    ) -> str:
        """Register a WhatsApp message to the account owner's own phone at a later time:
        once (`at`), every `every_s` seconds, or on a `cron` schedule. Give exactly one.

        Behavior: pingwa's server sends the fixed `text` at each run, through the same
        path as `notify` (quota, daily cap and guards apply). A scheduled message usually
        arrives outside WhatsApp's 24h window, so it is sent as a template and counts
        toward the monthly quota. A run refused by a limit is skipped; 3 in a row pause
        the schedule. Returns the schedule's name, id and first run in local time.

        When to use: whenever the human wants something later or repeatedly ("remind me
        tomorrow at 9", "every weekday at 8:30") — you cannot send it later yourself, your
        session ends. Tell the human the registered local time this returns. The human
        can list and cancel from WhatsApp too: `schedules`, `cancel <name>`.
        """
        return tools.schedule_tool(get_client(), text, at=at, every_s=every_s, cron=cron,
                                   timezone=timezone, name=name, buttons=buttons)

    @mcp.tool(name="list_schedules")
    def list_schedules() -> str:
        """List the account's scheduled messages: name, id, when, next run (local time),
        paused or done, and the last refusal if any.

        Behavior: read-only; sends nothing and uses no quota.

        When to use: before registering a schedule (avoid duplicates), or when the human
        asks what is scheduled.
        """
        return tools.list_schedules_tool(get_client())

    @mcp.tool(name="cancel_schedule")
    def cancel_schedule(
        name: Annotated[str, Field(description="The schedule's name or id, as "
                                   "`list_schedules` shows it.")],
    ) -> str:
        """Delete one scheduled message by name or id. It will not run again.

        When to use: when the human no longer wants a reminder. Irreversible: register a
        new schedule to bring it back.
        """
        return tools.cancel_schedule_tool(get_client(), name)

    return mcp


SCHEDULE_TEXT = "The message to send at each run (1-1024 characters), to the key owner's phone."
SCHEDULE_AT = ("One time: ISO 8601, e.g. 2026-11-14T09:00:00+01:00. Without an offset it "
               "is read in `timezone`. Must be in the future.")
SCHEDULE_EVERY = "Repeat every N seconds (at least 900, i.e. 15 minutes)."
SCHEDULE_CRON = ('Repeat on a 5-field cron expression (minute hour day month weekday), read '
                 'in `timezone`, e.g. "0 9 * * 1-5" = 09:00 on weekdays. Runs at least 15 '
                 'minutes apart.')
SCHEDULE_TZ = ('IANA timezone, e.g. "Europe/Warsaw". Default: the phone country\'s zone '
               "(UTC when the country has several). Pass the human's zone when you know it.")
SCHEDULE_NAME = ("Short name (letters, digits, . _ -; up to 40) the human can cancel it by "
                 "from WhatsApp; default schedule-N.")
SCHEDULE_BUTTONS = ("Optional reply options (up to 3); the answer arrives later via "
                    "`check_replies`. Nobody waits for it.")


def build_server(client_factory=PingwaClient.from_env) -> FastMCP:
    """FastMCP instance with the pingwa tools. `client_factory` is called per tool
    invocation to build the REST client (default: read PINGWA_KEY from the env);
    tests inject a factory returning a mocked client."""
    return register_tools(FastMCP("pingwa", instructions=INSTRUCTIONS), client_factory)


def main() -> None:
    build_server().run()  # stdio transport (default)


if __name__ == "__main__":  # pragma: no cover
    main()
