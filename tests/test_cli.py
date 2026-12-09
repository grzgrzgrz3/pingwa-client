import io
import json

import respx

from pingwa.client.cli import (
    EXIT_ERR,
    EXIT_MISSING_KEY,
    EXIT_QUOTA,
    EXIT_OK,
    main,
)

BASE = "http://api.test"


def _env(monkeypatch, key="pw_k"):
    monkeypatch.setenv("PINGWA_KEY", key)
    monkeypatch.setenv("PINGWA_BASE_URL", BASE)


@respx.mock
def test_send_success_prints_confirmation(monkeypatch, capsys):
    _env(monkeypatch)
    respx.post(f"{BASE}/v1/notify").respond(
        202, json={"id": "m1", "billing_class": "template", "status": "queued"})
    rc = main(["send", "hello world"])
    assert rc == EXIT_OK
    assert "Sent" in capsys.readouterr().out


@respx.mock
def test_send_json_flag_prints_raw(monkeypatch, capsys):
    _env(monkeypatch)
    respx.post(f"{BASE}/v1/notify").respond(202, json={"id": "m2", "status": "queued"})
    rc = main(["send", "--json", "hi"])
    assert rc == EXIT_OK
    assert json.loads(capsys.readouterr().out)["id"] == "m2"


@respx.mock
def test_send_reads_stdin_when_dash(monkeypatch, capsys):
    _env(monkeypatch)
    monkeypatch.setattr("sys.stdin", io.StringIO("from stdin"))
    route = respx.post(f"{BASE}/v1/notify").respond(202, json={"id": "m3", "status": "queued"})
    assert main(["send", "-"]) == EXIT_OK
    assert json.loads(route.calls.last.request.content)["text"] == "from stdin"


@respx.mock
def test_me_success(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/me").respond(200, json={
        "plan": "free", "active": True, "window_open": True,
        "usage": {"paid_used": 0, "paid_quota": 5}})
    assert main(["me"]) == EXIT_OK
    assert "plan=free" in capsys.readouterr().out


def test_missing_key_exit_2(monkeypatch, capsys):
    monkeypatch.delenv("PINGWA_KEY", raising=False)
    rc = main(["send", "x"])
    assert rc == EXIT_MISSING_KEY
    assert "PINGWA_KEY" in capsys.readouterr().err


@respx.mock
def test_quota_exceeded_exit_3(monkeypatch, capsys):
    _env(monkeypatch)
    respx.post(f"{BASE}/v1/notify").respond(402, json={"detail": {
        "error": "quota_exceeded", "message": "used up",
        "action": "Upgrade: POST /v1/billing/checkout"}})
    rc = main(["send", "x"])
    assert rc == EXIT_QUOTA
    assert "checkout" in capsys.readouterr().err


@respx.mock
def test_other_error_exit_1(monkeypatch, capsys):
    _env(monkeypatch)
    respx.post(f"{BASE}/v1/notify").respond(403, json={"detail": {
        "error": "notifications_stopped", "message": "stopped", "action": "send join"}})
    assert main(["send", "x"]) == EXIT_ERR


@respx.mock
def test_upgrade_prints_link(monkeypatch, capsys):
    _env(monkeypatch)
    respx.post(f"{BASE}/v1/billing/checkout").respond(
        200, json={"url": "https://checkout.stripe.com/c/1"})
    assert main(["upgrade"]) == EXIT_OK
    assert "checkout.stripe.com" in capsys.readouterr().out


@respx.mock
def test_ask_success_prints_reply(monkeypatch, capsys):
    _env(monkeypatch)
    respx.post(f"{BASE}/v1/ask").respond(200, json={
        "message_id": "q1", "answered": True,
        "reply": {"answer_id": "i1", "text": "ship it", "button_id": None}})
    assert main(["ask", "ready?"]) == EXIT_OK
    assert "ship it" in capsys.readouterr().out


@respx.mock
def test_ask_sends_buttons(monkeypatch, capsys):
    _env(monkeypatch)
    route = respx.post(f"{BASE}/v1/ask").respond(200, json={
        "message_id": "q1", "answered": True, "reply": {"text": "Yes", "button_id": "b0"}})
    assert main(["ask", "ship?", "--button", "Yes", "--button", "No", "--timeout", "20"]) == EXIT_OK
    sent = json.loads(route.calls.last.request.content)
    assert sent["buttons"] == ["Yes", "No"] and sent["timeout"] == 20


@respx.mock
def test_ask_timeout_json_exit_ok(monkeypatch, capsys):
    _env(monkeypatch)
    respx.post(f"{BASE}/v1/ask").respond(408, json={"detail": {
        "error": "ask_timeout", "message_id": "q1", "message": "no reply", "action": "poll"}})
    assert main(["ask", "--json", "ready?"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["answered"] is False


@respx.mock
def test_replies_prints_messages(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/inbox").respond(200, json={
        "messages": [{"body": "deploy now", "button_id": None}], "cursor": "c1"})
    assert main(["replies"]) == EXIT_OK
    assert "deploy now" in capsys.readouterr().out


def test_no_command_prints_help_exit_1(capsys):
    assert main([]) == EXIT_ERR
    assert "usage" in capsys.readouterr().err.lower()


_KEYS_JSON = {"keys": [
    {"id": "k1", "name": "laptop", "created_at": "2026-07-14T10:00:00+00:00",
     "last_used_at": "2026-07-14T12:00:00+00:00"},
    {"id": "k2", "name": "ci", "created_at": "2026-07-13T10:00:00+00:00",
     "last_used_at": None},
]}


@respx.mock
def test_keys_lists_names(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/keys").respond(200, json=_KEYS_JSON)
    assert main(["keys"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "laptop" in out and "ci" in out


@respx.mock
def test_keys_revoke_by_name(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/keys").respond(200, json=_KEYS_JSON)
    route = respx.delete(f"{BASE}/v1/keys/k2").respond(200, json={"revoked": "ci"})
    assert main(["keys", "revoke", "ci"]) == EXIT_OK
    assert route.called
    assert "ci" in capsys.readouterr().out


@respx.mock
def test_keys_revoke_unknown_name_exit_1(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/keys").respond(200, json=_KEYS_JSON)
    assert main(["keys", "revoke", "nope"]) == EXIT_ERR
    assert "nope" in capsys.readouterr().err


_WEBHOOKS_JSON = {"webhooks": [
    {"id": "wh1", "url": "https://a.example/hook", "active": True,
     "created_at": "2026-07-15T10:00:00+00:00", "last_delivery_at": None,
     "failure_count": 0},
    {"id": "wh2", "url": "https://b.example/hook", "active": False,
     "created_at": "2026-07-14T10:00:00+00:00",
     "last_delivery_at": "2026-07-14T12:00:00+00:00", "failure_count": 3},
]}


@respx.mock
def test_webhooks_lists(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/webhooks").respond(200, json=_WEBHOOKS_JSON)
    assert main(["webhooks"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "wh1" in out and "a.example" in out and "inactive" in out


@respx.mock
def test_webhooks_json_flag(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/webhooks").respond(200, json=_WEBHOOKS_JSON)
    assert main(["webhooks", "--json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["webhooks"][0]["id"] == "wh1"


@respx.mock
def test_webhooks_add_shows_secret_once(monkeypatch, capsys):
    _env(monkeypatch)
    respx.post(f"{BASE}/v1/webhooks").respond(201, json={
        "id": "wh9", "url": "https://c.example/hook", "secret": "whsec_TOPSECRET",
        "active": True, "created_at": "2026-07-15T00:00:00+00:00"})
    assert main(["webhooks", "add", "https://c.example/hook"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "whsec_TOPSECRET" in out
    assert "once" in out.lower()


@respx.mock
def test_webhooks_add_json_flag(monkeypatch, capsys):
    _env(monkeypatch)
    respx.post(f"{BASE}/v1/webhooks").respond(201, json={
        "id": "wh9", "url": "https://c.example/hook", "secret": "whsec_X",
        "active": True, "created_at": "2026-07-15T00:00:00+00:00"})
    assert main(["webhooks", "add", "--json", "https://c.example/hook"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["secret"] == "whsec_X"


@respx.mock
def test_webhooks_add_409_cap_surfaces_message_and_action(monkeypatch, capsys):
    _env(monkeypatch)
    respx.post(f"{BASE}/v1/webhooks").respond(409, json={"detail": {
        "error": "webhook_limit_reached",
        "message": "This account already has 5 active webhook(s), the per-account maximum.",
        "action": "DELETE /v1/webhooks/{id} to free a slot, then create again."}})
    assert main(["webhooks", "add", "https://c.example/hook"]) == EXIT_ERR
    err = capsys.readouterr().err
    assert "per-account maximum" in err and "free a slot" in err


@respx.mock
def test_webhooks_rm_by_id(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/webhooks").respond(200, json=_WEBHOOKS_JSON)
    route = respx.delete(f"{BASE}/v1/webhooks/wh1").respond(200, json={"deleted": True})
    assert main(["webhooks", "rm", "wh1"]) == EXIT_OK
    assert route.called
    assert "wh1" in capsys.readouterr().out


@respx.mock
def test_webhooks_rm_by_url_resolves_id(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/webhooks").respond(200, json=_WEBHOOKS_JSON)
    route = respx.delete(f"{BASE}/v1/webhooks/wh2").respond(200, json={"deleted": True})
    assert main(["webhooks", "rm", "https://b.example/hook"]) == EXIT_OK
    assert route.called


@respx.mock
def test_webhooks_rm_unknown_exit_1(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/webhooks").respond(200, json=_WEBHOOKS_JSON)
    assert main(["webhooks", "rm", "https://nope.example/x"]) == EXIT_ERR
    assert "nope.example" in capsys.readouterr().err


@respx.mock
def test_webhooks_rm_ambiguous_url_exit_1_lists_candidates(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/webhooks").respond(200, json={"webhooks": [
        {"id": "wh1", "url": "https://dup.example/hook", "active": True,
         "created_at": "2026-07-15T10:00:00+00:00", "last_delivery_at": None,
         "failure_count": 0},
        {"id": "wh2", "url": "https://dup.example/hook", "active": True,
         "created_at": "2026-07-14T10:00:00+00:00", "last_delivery_at": None,
         "failure_count": 0},
    ]})
    assert main(["webhooks", "rm", "https://dup.example/hook"]) == EXIT_ERR
    err = capsys.readouterr().err
    assert "wh1" in err and "wh2" in err
    assert "multiple" in err.lower()


@respx.mock
def test_webhooks_rm_404_from_server_exit_1(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/webhooks").respond(200, json=_WEBHOOKS_JSON)
    respx.delete(f"{BASE}/v1/webhooks/wh1").respond(404, json={"detail": {
        "error": "webhook_not_found", "message": "gone",
        "action": "GET /v1/webhooks to list."}})
    assert main(["webhooks", "rm", "wh1"]) == EXIT_ERR


# --- sched-01: pingwa schedule ---------------------------------------------------------

_SCHED = {"id": "s1", "name": "pills", "kind": "cron", "cron": "0 9 * * *",
          "timezone": "Europe/Warsaw", "status": "active", "text": "take the pills",
          "next_run_local": "2026-11-14T09:00:00+01:00", "paused_reason": None,
          "last_error": None}


@respx.mock
def test_schedule_add_sends_only_the_given_fields(monkeypatch, capsys):
    _env(monkeypatch)
    route = respx.post(f"{BASE}/v1/schedules").respond(201, json={
        **_SCHED, "registered": "Registered: the first run is at 2026-11-14T09:00:00+01:00 "
                                "(Europe/Warsaw). Tell the user this local time.",
        "note": "sent as a template"})
    rc = main(["schedule", "add", "take the pills", "--cron", "0 9 * * *", "--name", "pills",
               "--tz", "Europe/Warsaw"])
    assert rc == EXIT_OK
    assert json.loads(route.calls.last.request.content) == {
        "text": "take the pills", "cron": "0 9 * * *", "timezone": "Europe/Warsaw",
        "name": "pills"}
    out = capsys.readouterr().out
    assert "Scheduled" in out and "2026-11-14T09:00:00+01:00" in out and "template" in out


@respx.mock
def test_schedule_add_every_and_buttons(monkeypatch, capsys):
    _env(monkeypatch)
    route = respx.post(f"{BASE}/v1/schedules").respond(201, json=_SCHED)
    assert main(["schedule", "add", "water?", "--every", "3600", "--button", "Done"]) == EXIT_OK
    assert json.loads(route.calls.last.request.content) == {
        "text": "water?", "every_s": 3600, "buttons": ["Done"]}


@respx.mock
def test_schedule_list_and_rm_by_name(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/schedules").respond(200, json={"schedules": [_SCHED], "limit": 2})
    gone = respx.delete(f"{BASE}/v1/schedules/s1").respond(200, json={"deleted": True})
    assert main(["schedule"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "pills" in out and "next 2026-11-14T09:00:00+01:00" in out
    assert main(["schedule", "rm", "PILLS"]) == EXIT_OK
    assert gone.called


@respx.mock
def test_schedule_pause_and_resume(monkeypatch, capsys):
    _env(monkeypatch)
    respx.get(f"{BASE}/v1/schedules").respond(200, json={"schedules": [_SCHED], "limit": 2})
    patch = respx.patch(f"{BASE}/v1/schedules/s1").respond(200, json=_SCHED)
    assert main(["schedule", "pause", "pills"]) == EXIT_OK
    assert json.loads(patch.calls.last.request.content) == {"paused": True}
    assert main(["schedule", "resume", "s1"]) == EXIT_OK
    assert json.loads(patch.calls.last.request.content) == {"paused": False}


def test_schedule_rm_needs_a_name(monkeypatch, capsys):
    _env(monkeypatch)
    assert main(["schedule", "rm"]) == EXIT_ERR


@respx.mock
def test_schedule_plan_limit_exits_quota(monkeypatch, capsys):
    _env(monkeypatch)
    respx.post(f"{BASE}/v1/schedules").respond(402, json={"detail": {
        "error": "plan_limit", "limit": "schedules", "message": "2 schedules",
        "action": "upgrade"}})
    assert main(["schedule", "add", "x", "--every", "900"]) == EXIT_QUOTA


@respx.mock
def test_send_image_sends_the_file_as_base64(monkeypatch, capsys, tmp_path):
    """img-01: --image PATH uploads the file with the call (image_base64), no URL needed."""
    import base64
    _env(monkeypatch)
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    f = tmp_path / "shot.png"
    f.write_bytes(png)
    route = respx.post(f"{BASE}/v1/notify").respond(
        202, json={"id": "m3", "billing_class": "window_free", "status": "queued"})
    assert main(["send", "--image", str(f), "build failed"]) == EXIT_OK
    sent = json.loads(route.calls.last.request.content)
    assert sent == {"text": "build failed", "image_base64": base64.b64encode(png).decode()}


def test_send_image_missing_file_exit_1(monkeypatch, capsys, tmp_path):
    _env(monkeypatch)
    assert main(["send", "--image", str(tmp_path / "nope.png"), "x"]) == EXIT_ERR
    assert "Cannot read the image" in capsys.readouterr().err
