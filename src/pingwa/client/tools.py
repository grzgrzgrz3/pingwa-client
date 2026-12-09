"""Tool logic shared by the CLI and both MCP transports (stdio + remote).

Each function returns an agent/human-readable string; errors propagate as
PingwaError (message + actionable hint). Sync and async variants share the same
validation and formatting, so behaviour is identical across surfaces.
"""
from pingwa.client.http import PingwaError

# The one-line description of pingwa (position-02). Every agent-facing place uses it: the
# MCP server card, the A2A agent card, the CLI help and the MCP instructions; llms.txt, the
# READMEs, the plugin manifest and the package description carry the same literal, and
# tests/test_position_copy.py pins them all to this constant.
ONE_LINER = "WhatsApp alerts and questions from any tool or agent, to you and your team."


def _validate_text(text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise PingwaError(
            "Notification text is empty.",
            code="empty_text",
            action="Pass a non-empty message, e.g. notify(text='build finished').",
        )
    return text


def _is_me(to) -> bool:
    return to is None or to == "me"


def _who(entry: dict) -> str:
    return entry.get("name") or entry.get("member_id") or "?"


def _fmt_skipped(res: dict) -> str:
    skipped = res.get("skipped") or []
    if not skipped:
        return ""
    return " Skipped: " + ", ".join(f"{_who(s)} ({s.get('reason')})" for s in skipped) + "."


def _fmt_notify(res: dict) -> str:
    if res.get("status") == "held":  # quiet-01: the number's quiet hours run now
        return (f"Held — quiet hours; it goes at {res.get('held_until')} (with anything "
                f"else held, as one message) (id={res.get('id')}). Nothing was counted yet. "
                'Send with priority="urgent" for what must come at once.')
    if res.get("suppressed"):  # control-08: the topic is snoozed
        return (f"Suppressed — topic '{res.get('topic')}' is snoozed until "
                f"{res.get('until')}; nothing was sent or counted.")
    if "group_id" in res:  # a send to the team / several members
        names = ", ".join(_who(r) for r in res.get("recipients") or [])
        return (f"Sent ✓ — WhatsApp notification queued for {len(res.get('recipients') or [])} "
                f"recipient(s): {names} (group={res.get('group_id')})." + _fmt_skipped(res))
    return (f"Sent ✓ — WhatsApp notification queued "
            f"(id={res.get('id')}, billing={res.get('billing_class')}, "
            f"status={res.get('status')}).")


def _fmt_status(me: dict) -> str:
    usage = me.get("usage") or {}
    return (f"plan={me.get('plan')} active={me.get('active')} "
            f"window_open={me.get('window_open')} "
            f"quota_used={usage.get('paid_used')}/{usage.get('paid_quota')}"
            + (f" (plan has {usage.get('plan_quota')}; WhatsApp charges more per message in "
               f"{usage.get('quota_market')}, so the monthly budget covers {usage.get('paid_quota')})"
               if usage.get("quota_reason") == "country_rate" else ""))


def _fmt_upgrade(res: dict) -> str:
    url = res.get("url")
    if res.get("kind") == "portal":
        return f"Already on Pro. Manage or cancel your subscription here: {url}"
    return ("Upgrade to Pro — open this link to pay "
            f"(card handled by Stripe, never by pingwa): {url}")


def _fmt_all(res: dict) -> str:
    """A group ask in mode "all": one line per answer, then who is still pending."""
    lines = []
    for a in res.get("answers") or []:
        line = f"- {_who(a)}: {(a.get('reply') or '').strip() or '(empty)'}"
        if a.get("button_id"):
            line += f"  [chosen option: {a['button_id']}]"
        lines.append(line)
    head = ("Everyone replied:" if res.get("answered")
            else f"{len(lines)} replied so far:")
    pending = res.get("pending") or []
    tail = ("\nStill waiting for: " + ", ".join(_who(p) for p in pending)) if pending else ""
    return head + "\n" + "\n".join(lines) + tail


def _fmt_ack(res: dict) -> str:
    """A notify with ack: which copies carry the "On it" button."""
    entries = res.get("recipients") if "group_id" in res else [res]
    if not any("ack" in e for e in entries or []):
        return ""
    off = [_who(e) if "group_id" in res else "you" for e in entries if e.get("ack") is False]
    if not off:
        return " \"On it\" button attached; read the tap with check_replies."
    return (" \"On it\" button attached except for: " + ", ".join(off)
            + " (their 24 h window is closed, so the message went as a template).")


def _fmt_reply(res: dict) -> str:
    if "answers" in res:
        return _fmt_all(res)
    reply = res.get("reply") or {}
    text = (reply.get("text") or "").strip()
    button = reply.get("button_id")
    who = f" ({reply.get('name') or reply.get('member_id') or '?'})" \
        if "member_id" in reply else ""
    line = f"Human replied{who}: {text or '(empty)'}"
    if button:
        line += f"  [chosen option: {button}]"
    return line


def _fmt_timeout(err: PingwaError) -> str:
    """A 408 from /v1/ask is normal flow, not a failure: the question was delivered,
    the human just hasn't answered yet. Return the actionable note instead of raising
    so an agent tool call resolves cleanly."""
    return f"No reply yet — {err.message} {err.action or ''}".strip()


def _fmt_replies(res: dict) -> str:
    msgs = res.get("messages") or []
    cursor = res.get("cursor")
    if not msgs:
        return f"No new replies. (cursor={cursor})"
    lines = [f"- {m.get('body', '').strip()}"
             + (f"  [option: {m['button_id']}]" if m.get("button_id") else "")
             for m in msgs]
    return f"{len(msgs)} reply(ies):\n" + "\n".join(lines) + f"\n(cursor={cursor})"


def _fmt_keys(res: dict) -> str:
    keys = res.get("keys") or []
    if not keys:
        return "No active API keys. Send 'join' on WhatsApp to mint one."
    lines = [f"- {k.get('name')}  (created {(k.get('created_at') or '')[:10]}, "
             + (f"last used {(k['last_used_at'] or '')[:10]}" if k.get("last_used_at") else "never used")
             + ")"
             for k in keys]
    return f"{len(keys)} active key(s):\n" + "\n".join(lines)


def _key_id_by_name(res: dict, name: str) -> str:
    for k in res.get("keys") or []:
        if (k.get("name") or "").lower() == name.lower():
            return k["id"]
    names = ", ".join(k.get("name", "?") for k in res.get("keys") or []) or "(none)"
    raise PingwaError(
        f"No active key named '{name}'.",
        code="key_not_found",
        action=f"Active keys: {names}. Run 'pingwa keys' to list them.",
    )


def _fmt_webhooks(res: dict) -> str:
    hooks = res.get("webhooks") or []
    if not hooks:
        return "No webhooks. Add one: pingwa webhooks add https://your-host/hook"
    lines = []
    for w in hooks:
        state = "active" if w.get("active") else "inactive"
        fails = w.get("failure_count") or 0
        last = (w.get("last_delivery_at") or "")[:10] or "never"
        lines.append(
            f"- {w.get('id')}  {w.get('url')}  ({state}, last delivery {last}"
            + (f", {fails} failure(s)" if fails else "")
            + ")"
        )
    return f"{len(hooks)} webhook(s):\n" + "\n".join(lines)


def _fmt_webhook_created(res: dict) -> str:
    return (f"Webhook created ✓ (id={res.get('id')}, url={res.get('url')}).\n"
            f"Signing secret (shown ONCE — store it now, it signs every delivery):\n"
            f"  {res.get('secret')}\n"
            "Verify the X-Pingwa-Signature header with it — recipe: "
            "https://pingwa.dev/llms.txt")


def _webhook_id_by_arg(res: dict, arg: str) -> str:
    """Resolve a `pingwa webhooks rm` argument to a webhook id. An exact id match
    wins; otherwise try to match a listed webhook's exact url. Two subscriptions
    sharing one url is ambiguous → error listing the candidate ids."""
    hooks = res.get("webhooks") or []
    for w in hooks:
        if w.get("id") == arg:
            return arg
    by_url = [w for w in hooks if w.get("url") == arg]
    if len(by_url) == 1:
        return by_url[0]["id"]
    if len(by_url) > 1:
        ids = ", ".join(w.get("id", "?") for w in by_url)
        raise PingwaError(
            f"Multiple webhooks share the url '{arg}'.",
            code="ambiguous_webhook",
            action=f"Delete by id instead — candidates: {ids} (run 'pingwa webhooks').",
        )
    ids = ", ".join(w.get("id", "?") for w in hooks) or "(none)"
    raise PingwaError(
        f"No webhook with id or url '{arg}'.",
        code="webhook_not_found",
        action=f"Known ids: {ids}. Run 'pingwa webhooks' to list them.",
    )


def _fmt_scheduled(res: dict) -> str:
    return (f"Scheduled ✓ '{res.get('name')}' (id={res.get('id')}). "
            f"{res.get('registered') or ''} {res.get('note') or ''}").strip()


def _fmt_when(s: dict) -> str:
    if s.get("kind") == "at":
        return f"once at {s.get('at')}"
    if s.get("kind") == "every":
        return f"every {s.get('every_s')} s"
    return f"cron '{s.get('cron')}' ({s.get('timezone')})"


def _fmt_schedules(res: dict) -> str:
    rows = res.get("schedules") or []
    if not rows:
        return "No schedules. Register one with the `schedule` tool (pingwa schedule add)."
    lines = []
    for s in rows:
        state = s.get("status")
        if state == "active":
            state = f"next {s.get('next_run_local')}"
        elif state == "paused":
            state = f"paused ({s.get('paused_reason')})"
        err = f", last refused: {s['last_error']}" if s.get("last_error") else ""
        lines.append(f"- {s.get('name')} (id={s.get('id')}): {_fmt_when(s)}, {state}{err}"
                     f" — {s.get('text')!r}")
    return (f"{len(rows)} schedule(s) (limit {res.get('limit')}):\n" + "\n".join(lines))


def _schedule_id_by_arg(res: dict, arg: str) -> str:
    """A schedule id from an id or a name (any case)."""
    rows = res.get("schedules") or []
    for s in rows:
        if s.get("id") == arg or (s.get("name") or "").lower() == arg.lower():
            return s["id"]
    names = ", ".join(s.get("name", "?") for s in rows) or "(none)"
    raise PingwaError(
        f"No schedule with id or name '{arg}'.",
        code="schedule_not_found",
        action=f"Schedules: {names}. Run 'pingwa schedule list' (or `list_schedules`).",
    )


def schedule_tool(client, text: str, *, at: str | None = None, every_s: int | None = None,
                  cron: str | None = None, timezone: str | None = None,
                  name: str | None = None, buttons: list[str] | None = None) -> str:
    return _fmt_scheduled(client.create_schedule(
        _validate_text(text), at=at, every_s=every_s, cron=cron, timezone=timezone,
        name=name, buttons=buttons))


def list_schedules_tool(client) -> str:
    return _fmt_schedules(client.list_schedules())


def cancel_schedule_tool(client, name_or_id: str) -> str:
    schedule_id = _schedule_id_by_arg(client.list_schedules(), name_or_id)
    client.delete_schedule(schedule_id)
    return f"Schedule '{name_or_id}' deleted (id={schedule_id})."


def pause_schedule_tool(client, name_or_id: str, paused: bool) -> str:
    schedule_id = _schedule_id_by_arg(client.list_schedules(), name_or_id)
    res = client.set_schedule_paused(schedule_id, paused)
    if paused:
        return f"Schedule '{res.get('name')}' paused."
    return f"Schedule '{res.get('name')}' resumed: next run {res.get('next_run_local')}."


def _extra(ack: bool = False, mode: str | None = None, actions: list | None = None,
           topic: str | None = None, ref: str | None = None,
           priority: str | None = None) -> dict:
    """teams-03's (and control-08's) optional args, passed only when set (a default call is
    unchanged)."""
    return {**({"ack": True} if ack else {}), **({"mode": mode} if mode else {}),
            **({"actions": actions} if actions else {}),
            **({"topic": topic} if topic is not None else {}),
            **({"ref": ref} if ref is not None else {}),
            **({"priority": priority} if priority is not None else {})}


def notify_tool(client, text: str, image_url: str | None = None,
                to: str | list[str] | None = "me", ack: bool = False,
                actions: list | None = None, topic: str | None = None,
                ref: str | None = None, priority: str | None = None,
                image_path: str | None = None) -> str:
    extra = _extra(ack, actions=actions, topic=topic, ref=ref, priority=priority)
    if image_path:  # img-01: a local file (CLI --image); only when given
        extra["image_path"] = image_path
    if _is_me(to):
        res = client.notify(_validate_text(text), image_url, **extra)
    else:
        res = client.notify(_validate_text(text), image_url, to, **extra)
    return _fmt_notify(res) + _fmt_ack(res)


def keys_tool(client) -> str:
    return _fmt_keys(client.list_keys())


def revoke_key_tool(client, name: str) -> str:
    key_id = _key_id_by_name(client.list_keys(), name)
    res = client.revoke_key(key_id)
    return f"Key '{res.get('revoked', name)}' revoked."


def webhooks_tool(client) -> str:
    return _fmt_webhooks(client.list_webhooks())


def add_webhook_tool(client, url: str) -> str:
    return _fmt_webhook_created(client.create_webhook(url))


def rm_webhook_tool(client, arg: str) -> str:
    webhook_id = _webhook_id_by_arg(client.list_webhooks(), arg)
    client.delete_webhook(webhook_id)
    return f"Webhook {webhook_id} deleted."


def status_tool(client) -> str:
    return _fmt_status(client.me())


def upgrade_tool(client) -> str:
    return _fmt_upgrade(client.upgrade())


def ask_tool(client, text: str, buttons: list[str] | None = None, timeout: int = 60,
             to: str | list[str] | None = "me", mode: str | None = None) -> str:
    try:
        if _is_me(to):
            return _fmt_reply(client.ask(_validate_text(text), buttons, timeout))
        return _fmt_reply(client.ask(_validate_text(text), buttons, timeout, to,
                                     **_extra(mode=mode)))
    except PingwaError as exc:
        if exc.status == 408:
            return _fmt_timeout(exc)
        raise


def check_replies_tool(client, since: str | None = None, wait: int = 0) -> str:
    return _fmt_replies(client.check_replies(since, wait))


async def notify_tool_async(client, text: str, image_url: str | None = None,
                            to: str | list[str] | None = "me", ack: bool = False,
                            actions: list | None = None, topic: str | None = None,
                            ref: str | None = None, priority: str | None = None) -> str:
    extra = _extra(ack, actions=actions, topic=topic, ref=ref, priority=priority)
    if _is_me(to):
        res = await client.notify(_validate_text(text), image_url, **extra)
    else:
        res = await client.notify(_validate_text(text), image_url, to, **extra)
    return _fmt_notify(res) + _fmt_ack(res)


async def status_tool_async(client) -> str:
    return _fmt_status(await client.me())


async def upgrade_tool_async(client) -> str:
    return _fmt_upgrade(await client.upgrade())


async def ask_tool_async(client, text: str, buttons: list[str] | None = None, timeout: int = 60,
                         to: str | list[str] | None = "me", mode: str | None = None) -> str:
    try:
        if _is_me(to):
            return _fmt_reply(await client.ask(_validate_text(text), buttons, timeout))
        return _fmt_reply(await client.ask(_validate_text(text), buttons, timeout, to,
                                           **_extra(mode=mode)))
    except PingwaError as exc:
        if exc.status == 408:
            return _fmt_timeout(exc)
        raise


async def check_replies_tool_async(client, since: str | None = None, wait: int = 0) -> str:
    return _fmt_replies(await client.check_replies(since, wait))


async def schedule_tool_async(client, text: str, *, at: str | None = None,
                              every_s: int | None = None, cron: str | None = None,
                              timezone: str | None = None, name: str | None = None,
                              buttons: list[str] | None = None) -> str:
    return _fmt_scheduled(await client.create_schedule(
        _validate_text(text), at=at, every_s=every_s, cron=cron, timezone=timezone,
        name=name, buttons=buttons))


async def list_schedules_tool_async(client) -> str:
    return _fmt_schedules(await client.list_schedules())


async def cancel_schedule_tool_async(client, name_or_id: str) -> str:
    schedule_id = _schedule_id_by_arg(await client.list_schedules(), name_or_id)
    await client.delete_schedule(schedule_id)
    return f"Schedule '{name_or_id}' deleted (id={schedule_id})."
