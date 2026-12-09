"""`pingwa listen`: run your actions on a machine with no public address.

An action created without a `target_url` is delivered by pull: pingwa keeps each tap's
event for 60 seconds and hands it to ONE listener. This command is that listener. It
long-polls GET /v1/actions/events, runs the command your config maps to the event's action
and reports the result (POST /v1/actions/events/{run_id}/result), which goes back to the
person who tapped. Run it as a service: it reconnects on its own.

Config (TOML):

    [listen]
    timeout = 10          # seconds a command may run (below the server's 15 s)

    [actions]
    # an action id or its label = the command to run
    "Open garage" = "curl -fsS -X POST http://homeassistant.local:8123/api/webhook/garage"

A command is split like a shell would (shlex) but never run through a shell, gets no stdin,
no pingwa credentials in its environment (PINGWA_KEY and the like), and is killed at the
timeout. The listener asks only for as many events as it has free workers (?max=) and polls
again when one is free; an event that could no longer finish before its `take_deadline`
(the server refuses a result after it and tells the person there was no answer) is
skipped: nothing runs, nothing is reported, the skip is logged here. The result: ok = exit status 0; reply = the first line it
printed (at most 200 characters), else "exit <code>" on a failure. An action not in the
config runs nothing and is reported as "not configured".

The key comes from PINGWA_KEY (a key with the `actions:listen` scope is enough) and is
never printed. What is printed: run ids, action ids and result codes, never a command or a
reply text.
"""

import os
import random
import shlex
import subprocess
import sys
import threading
import time
import tomllib
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import quote

import httpx

EVENTS_PATH = "/v1/actions/events"
WAIT_S = 30                    # the server's cap for ?wait=
SERVER_RESULT_TIMEOUT_S = 15   # the server's action_result_timeout_s
DEFAULT_TIMEOUT_S = 10
REPLY_MAX = 200
BACKOFF_BASE_S = 1.0
BACKOFF_MAX_S = 60.0
RESULT_TRIES = 3
RESULT_HTTP_TIMEOUT_S = 4.0
WORKERS = 4                    # commands running at once (and events asked for at most)
_CREDENTIAL_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD")
NOT_CONFIGURED = "not configured"


class ConfigError(Exception):
    """The config file is missing, not TOML, or maps something wrong."""


class ListenAuthError(Exception):
    """pingwa refused the key (401/403): retrying cannot help."""


class _Retry(Exception):
    """A poll that failed in a way worth retrying (5xx, 429, an unexpected status)."""


@dataclass(frozen=True)
class Config:
    actions: dict[str, str]
    timeout: float = DEFAULT_TIMEOUT_S


def load_config(path: str) -> Config:
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except OSError as exc:
        raise ConfigError(f"cannot read config {path}: {exc.strerror or exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"config {path} is not valid TOML: {exc}") from exc
    actions = data.get("actions")
    if not isinstance(actions, dict) or not actions:
        raise ConfigError(f"config {path} needs an [actions] table: action id or label = "
                          '"command"')
    for name, command in actions.items():
        if not isinstance(command, str) or not command.strip():
            raise ConfigError(f"[actions] {name!r} must be a command (a string)")
        try:
            if not shlex.split(command):
                raise ValueError
        except ValueError as exc:  # unbalanced quotes; the command itself is not echoed
            raise ConfigError(f"[actions] {name!r}: the command cannot be split into "
                              "arguments (check its quotes)") from exc
    options = data.get("listen", {})
    timeout = options.get("timeout", DEFAULT_TIMEOUT_S) if isinstance(options, dict) else None
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not 0 < timeout < SERVER_RESULT_TIMEOUT_S):
        raise ConfigError(f"[listen] timeout must be a number of seconds above 0 and below "
                          f"{SERVER_RESULT_TIMEOUT_S} (the server waits that long for the "
                          "result)")
    return Config(dict(actions), float(timeout))


def backoff(failures: int) -> float:
    """Seconds to wait after `failures` failed polls in a row: doubling from
    BACKOFF_BASE_S, capped at BACKOFF_MAX_S, times a random 0.5-1 (so many listeners that
    lost the server at once do not come back at once)."""
    base = min(BACKOFF_MAX_S, BACKOFF_BASE_S * 2 ** min(max(failures, 1) - 1, 16))
    return base * random.uniform(0.5, 1.0)


def _log(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} pingwa listen: {text}", file=sys.stderr,
          flush=True)


class Listener:
    def __init__(self, config: Config, key: str, base_url: str, *,
                 sleep: Callable[[float], None] = time.sleep):
        self.config = config
        self.sleep = sleep
        self.http = httpx.Client(base_url=base_url.rstrip("/"), follow_redirects=False,
                                 headers={"Authorization": f"Bearer {key}"})
        self.pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="pingwa-run")
        self._free = WORKERS  # workers not busy: the most events one poll asks for
        self._slots = threading.Condition()

    # --- polling ---------------------------------------------------------------------------

    def poll_once(self) -> list[Future]:
        """One long-poll, once a worker is free, for as many events as there are free
        workers (?max=); each event it got is handled on the pool (its futures)."""
        with self._slots:
            while self._free <= 0:
                self._slots.wait()
            free = self._free
        r = self.http.get(EVENTS_PATH, params={"wait": WAIT_S, "max": free},
                          timeout=httpx.Timeout(10.0, read=WAIT_S + 15.0))
        received = time.monotonic()
        if r.status_code in (401, 403):
            raise ListenAuthError(
                f"pingwa refused the API key (HTTP {r.status_code}). Set PINGWA_KEY to a key "
                "with the 'actions:listen' scope (or a full-access key).")
        if not r.is_success:
            raise _Retry(f"HTTP {r.status_code}")
        try:
            events = r.json().get("events") or []
        except (ValueError, AttributeError) as exc:
            raise _Retry("an answer that is not JSON") from exc
        return [self._start(event, received) for event in events if isinstance(event, dict)]

    def _start(self, event: dict, received: float) -> Future:
        with self._slots:
            self._free -= 1
        future = self.pool.submit(self.handle, event, _local_deadline(event, received))
        future.add_done_callback(self._release)
        return future

    def _release(self, _future: Future) -> None:
        with self._slots:
            self._free += 1
            self._slots.notify()

    def serve(self, max_polls: int | None = None) -> None:
        """Poll for ever (or `max_polls` times): a network error or a 5xx waits
        backoff(n) and tries again; a refused key raises ListenAuthError."""
        _log(f"listening for {len(self.config.actions)} action(s) at {self.http.base_url}")
        failures = polls = 0
        try:
            while max_polls is None or polls < max_polls:
                polls += 1
                try:
                    self.poll_once()
                    failures = 0
                except (httpx.HTTPError, _Retry) as exc:
                    failures += 1
                    delay = backoff(failures)
                    _log(f"cannot reach pingwa ({_why(exc)}); retrying in {delay:.1f}s")
                    self.sleep(delay)
        finally:
            self.pool.shutdown(wait=True)
            self.http.close()

    # --- one event -------------------------------------------------------------------------

    def handle(self, event: dict, deadline: float | None = None) -> None:
        """Run the event's command and report it. `deadline` (time.monotonic()): the
        server's answer deadline; a command that could not finish before it never starts."""
        run_id, action_id = str(event.get("run_id", "")), str(event.get("action_id", ""))
        command = self.config.actions.get(action_id)
        if command is None:
            command = self.config.actions.get(str(event.get("label", "")))
        if command is None:
            _log(f"run {run_id}: action {action_id} is {NOT_CONFIGURED}; nothing ran")
            self.post_result(run_id, {"ok": False, "reply": NOT_CONFIGURED})
            return
        if deadline is not None and time.monotonic() > deadline - self.config.timeout:
            _log(f"run {run_id}: action {action_id} skipped: too late to finish before the "
                 "server's deadline; nothing ran, nothing reported")
            return
        body, code = self.run(command)
        _log(f"run {run_id}: action {action_id}: {code}")
        self.post_result(run_id, body)

    def run(self, command: str) -> tuple[dict, str]:
        """Run `command` (no shell, no stdin, the config's timeout): the result body and
        a code for the log."""
        try:
            done = subprocess.run(shlex.split(command), stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, errors="replace",
                                  timeout=self.config.timeout, env=_command_env())
        except subprocess.TimeoutExpired:
            return {"ok": False, "reply": "timeout"}, "timeout"
        except OSError:  # not found, not executable
            return {"ok": False, "reply": "command not found"}, "command not found"
        ok = done.returncode == 0
        first = next((line.strip() for line in (done.stdout or "").splitlines()
                      if line.strip()), "")[:REPLY_MAX]
        reply = first or (None if ok else f"exit {done.returncode}")
        return ({"ok": ok, "reply": reply} if reply else {"ok": ok}), f"exit {done.returncode}"

    def post_result(self, run_id: str, body: dict) -> None:
        """POST the result, retried on a network error or a 5xx (RESULT_TRIES times, the
        server waits SERVER_RESULT_TIMEOUT_S); 409/410 and other refusals are final."""
        path = f"{EVENTS_PATH}/{quote(run_id, safe='')}/result"
        for attempt in range(1, RESULT_TRIES + 1):
            try:
                r = self.http.post(path, json=body, timeout=RESULT_HTTP_TIMEOUT_S)
            except httpx.HTTPError as exc:
                why = _why(exc)
            else:
                if r.is_success:
                    return
                if r.status_code < 500:
                    _log(f"run {run_id}: result refused (HTTP {r.status_code} "
                         f"{_error_code(r)})")
                    return
                why = f"HTTP {r.status_code}"
            if attempt < RESULT_TRIES:
                self.sleep(0.5 * attempt)
        _log(f"run {run_id}: result not delivered ({why})")


def _local_deadline(event: dict, received: float) -> float:
    """The event's answer deadline on time.monotonic(), from its `take_deadline` (the
    server's clock), never later than SERVER_RESULT_TIMEOUT_S after the answer arrived (the
    take came before it), so a clock behind the server's cannot start a command late."""
    latest = received + SERVER_RESULT_TIMEOUT_S
    try:
        at = datetime.fromisoformat(str(event["take_deadline"])).timestamp()
    except (KeyError, ValueError, TypeError, OverflowError):
        return latest
    return min(latest, received + (at - time.time()))


def _command_env() -> dict[str, str]:
    """This process' environment without pingwa credentials (PINGWA_KEY, any PINGWA_*
    key, token, secret or password): a command never gets the listener's key."""
    return {k: v for k, v in os.environ.items()
            if not (k.upper().startswith("PINGWA_")
                    and any(w in k.upper() for w in _CREDENTIAL_WORDS))}


def _why(exc: Exception) -> str:
    return str(exc) if isinstance(exc, _Retry) else type(exc).__name__


def _error_code(r: httpx.Response) -> str:
    try:
        detail = r.json().get("detail")
        return str(detail.get("error")) if isinstance(detail, dict) else ""
    except (ValueError, AttributeError):
        return ""


def main(config_path: str, key: str, base_url: str) -> int:
    """`pingwa listen --config <file>`: 0 on Ctrl-C, 1 on a bad config or a refused key."""
    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    listener = Listener(config, key, base_url)
    try:
        listener.serve()
    except ListenAuthError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        _log("stopped")
    return 0
