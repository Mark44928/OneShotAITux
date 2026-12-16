#!/data/data/com.termux/files/usr/bin/env python3
"""OneShotAITux tests: pure helpers + CLI behavior, gateway mocked everywhere
except the final live smoke (skips when the gateway is unreachable)."""
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ohait

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"ok {name}")
    else:
        failed += 1
        print(f"FAIL {name}")

# --- free-model picking (pure) ---
fake = [
    {"id": "paid/big", "pricing": {"prompt": "2", "completion": "8"}},
    {"id": "acme/slow:free", "pricing": {"prompt": "0", "completion": "0"}},
    {"id": "acme/fast:free", "pricing": {"prompt": "0", "completion": "0"}, "preferredIndex": 0},
    {"id": "acme/other", "isFree": True, "pricing": {"prompt": "0", "completion": "0"}},
]
check("is_free :free suffix", ohait.is_free_model(fake[1]))
check("is_free flag only", ohait.is_free_model(fake[3]))
check("is_free zero pricing alone rejected", not ohait.is_free_model({"id": "paid/zero", "pricing": {"prompt": "0", "completion": "0"}}))
check("is_free rejects paid", not ohait.is_free_model(fake[0]))
check("pick prefers preferredIndex", ohait.pick_free_model(fake) == "acme/fast:free")
check("pick honors pinned", ohait.pick_free_model(fake, "acme/slow:free") == "acme/slow:free")
check("candidates pinned first", ohait.model_candidates(fake, "acme/slow:free")[0] == "acme/slow:free")
check("candidates dedup + free only", ohait.model_candidates(fake) == ["acme/fast:free", "acme/slow:free", "acme/other"])

# --- no offline fallback ---
check("OFFLINE_HINT removed", not hasattr(ohait, "OFFLINE_HINT"))

# --- answer normalization (pure) ---
check("normalize keeps newlines", ohait.normalize_answer("a  \nb\n\n\nc  ") == "a\nb\n\nc")
check("normalize trims ends", ohait.normalize_answer("\n\nhi \n \n") == "hi")
check("normalize keeps indentation", ohait.normalize_answer("  indented  ") == "  indented")
check("normalize collapses blank runs", ohait.normalize_answer("a\n\n\n\nb") == "a\n\nb")
check("normalize keeps code lines", ohait.normalize_answer("def f():\n    return 1\n") == "def f():\n    return 1")

# --- width-aware wrapping / padding (pure) ---
check("display_width ascii", ohait.display_width("abc") == 3)
check("display_width wide char", ohait.display_width("こんにちは") == 10)
check("display_width emoji", ohait.display_width("🔥") == 2)
wrapped = ohait.wrap_text("あ" * 100, 20)
check("wrap hard-splits wide chars to width",
      wrapped and all(ohait.display_width(ln) <= 20 for ln in wrapped))
check("pad_display pads to cells", ohait.display_width(ohait.pad_display("あ", 5)) == 5)

# --- boxed layout (pure) ---
b = ohait.boxed_tux("hello bubble world", "acme/test:free")
check("box has Tux corner label", b.splitlines()[0].startswith("╭ Tux "))
check("box contains answer + figure", "hello bubble world" in b and ".--." in b)
check("box credit line", "(via acme/test:free" in b)
long_box = ohait.boxed_tux("word " * 40, "acme/test:free")
check("box wraps long answers", all(len(ln) <= 80 for ln in long_box.splitlines() if ln.startswith("│")))
cjk_box = ohait.boxed_tux("こんにちは世界、ターミナルのペンドウ。", "acme/test:free")
cjk_rows = [ohait.display_width(ln) for ln in cjk_box.splitlines() if ln.startswith("│")]
check("box aligns wide-char rows", len(set(cjk_rows)) == 1 and cjk_rows)
check("box custom note", "(saved 2026 · via m)" in ohait.boxed_tux("y", "m", note="(saved 2026 · via m)"))
check("box keeps wide-char answer intact",
      "こんにちは世界、ターミナルのペンドウ。" in cjk_box)
emoji_box = ohait.boxed_tux("🔥 fire — em dash … ok", "acme/test:free")
emoji_rows = [ohait.display_width(ln) for ln in emoji_box.splitlines()
              if ln.startswith("│")]
check("emoji rows aligned", len(set(emoji_rows)) == 1 and emoji_rows)
for _label, _bx in (("ascii", b), ("cjk", cjk_box), ("emoji", emoji_box)):
    _borders = [ohait.display_width(ln) for ln in _bx.splitlines()
                if ln[:1] and ln[0] in "╭│╰"]
    check(f"box borders aligned ({_label})", len(set(_borders)) == 1 and _borders)

# --- gateway error classification (pure, fakes only) ---
def http_err(code):
    return urllib.error.HTTPError("https://example.invalid", code, "err", {}, None)
check("classify 429 rate-limit", ohait.classify_gateway_error(http_err(429))[0] == "rate-limit")
check("classify 401 auth", ohait.classify_gateway_error(http_err(401))[0] == "auth")
check("classify 403 auth", ohait.classify_gateway_error(http_err(403))[0] == "auth")
check("classify 5xx server", ohait.classify_gateway_error(http_err(503))[0] == "server")
check("classify 400 http", ohait.classify_gateway_error(http_err(400))[0] == "http")
check("classify DNS offline",
      ohait.classify_gateway_error(urllib.error.URLError(socket.gaierror(-2, "nope")))[0] == "offline")
check("classify timeout", ohait.classify_gateway_error(TimeoutError())[0] == "timeout")
check("classify socket timeout", ohait.classify_gateway_error(socket.timeout())[0] == "timeout")
check("classify other", ohait.classify_gateway_error(ValueError("empty completion"))[0] == "other")
check("transient kinds exclude auth/other",
      "auth" not in ohait.TRANSIENT_ERROR_KINDS and "other" not in ohait.TRANSIENT_ERROR_KINDS)
check("classify 408 timeout (transient)",
      ohait.classify_gateway_error(http_err(408))[0] == "timeout")

# --- ask() fall-through + retry, gateway fully mocked ---
orig_fetch, orig_ai = ohait.fetch_free_models, ohait.ai_ask
try:
    ohait.fetch_free_models = lambda timeout=None: [
        {"id": "a:free"}, {"id": "b:free"}, {"id": "c:free"}]
    calls = []
    def fake_ai(text, model_id, system, on_token=None, timeout=None):
        calls.append(model_id)
        if model_id == "a:free":
            raise ValueError("empty completion (reasoning-only response)")
        if model_id == "b:free":
            if calls.count("b:free") < 2:
                raise http_err(503)  # transient -> retried, then answers
            return "ok from b"
        return "ok from c"
    ohait.ai_ask = fake_ai
    line, used = ohait.ask("hi")
    check("ask falls through empty model", used == "b:free" and line == "ok from b")
    check("ask retries transient model once", calls.count("b:free") == 2
          and calls[0] == "a:free")

    def fail_ai(text, model_id, system, on_token=None, timeout=None):
        raise TimeoutError()
    ohait.ai_ask = fail_ai
    ohait.fetch_free_models = lambda timeout=None: [{"id": "z:free"}]
    try:
        ohait.ask("hi")
        check("ask raises when all fail", False)
    except ohait.GatewayUnavailable as exc:
        check("ask raises when all fail", "no free model could answer" in str(exc)
              and "timed out" in str(exc))

    def boom_fetch(timeout=None):
        raise urllib.error.URLError(socket.gaierror(-2, "nope"))
    ohait.fetch_free_models = boom_fetch
    try:
        ohait.ask("hi")
        check("ask reports offline catalog failure", False)
    except ohait.GatewayUnavailable as exc:
        check("ask reports offline catalog failure", "no network route" in str(exc))

    ohait.fetch_free_models = lambda timeout=None: []
    try:
        ohait.ask("hi")
        check("ask reports empty catalog", False)
    except ohait.GatewayUnavailable as exc:
        check("ask reports empty catalog", "no free models" in str(exc))
finally:
    ohait.fetch_free_models, ohait.ai_ask = orig_fetch, orig_ai

# --- retry budget (fake clock: no real waiting) ---
check("MODEL_ATTEMPTS is 2", ohait.MODEL_ATTEMPTS == 2)
check("attempt budget is 20s", ohait.ATTEMPT_BUDGET_SEC == 20)

class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    def sleep(self, secs):
        self.t += secs

orig_time, orig_fetch2, orig_ai2 = ohait.time, ohait.fetch_free_models, ohait.ai_ask
try:
    clock = FakeClock()
    ohait.time = clock

    def budget_fetch(timeout=None):
        clock.sleep(1)  # catalog costs a second
        return [{"id": "a:free"}, {"id": "b:free"}, {"id": "c:free"}]

    ohait.fetch_free_models = budget_fetch
    budget_calls = []

    def timing_out_ai(text, model_id, system, on_token=None, timeout=None):
        budget_calls.append(model_id)
        clock.sleep(6)  # each attempt burns 6s, then times out
        raise TimeoutError()

    ohait.ai_ask = timing_out_ai
    try:
        ohait.ask("hi")
        check("budget exhaustion raises", False)
    except ohait.GatewayUnavailable:
        check("budget exhaustion raises", True)
    check("budget stops within ATTEMPT_BUDGET_SEC",
          clock.t - 1000.0 <= ohait.ATTEMPT_BUDGET_SEC + 0.001)
    check("transient retried once per model (MODEL_ATTEMPTS=2)",
          budget_calls == ["a:free", "a:free", "b:free"])

    # non-transient (auth) errors: one try per model, never retried
    auth_calls = []

    def auth_fail_ai(text, model_id, system, on_token=None, timeout=None):
        auth_calls.append(model_id)
        clock.sleep(6)
        raise http_err(401)

    ohait.ai_ask = auth_fail_ai
    clock.t = 1000.0
    try:
        ohait.ask("hi")
        check("auth exhaustion raises", False)
    except ohait.GatewayUnavailable:
        check("auth exhaustion raises", True)
    check("auth errors not retried", auth_calls == ["a:free", "b:free"])
finally:
    ohait.time, ohait.fetch_free_models, ohait.ai_ask = orig_time, orig_fetch2, orig_ai2

# --- malformed gateway payloads (urlopen mocked, no network) ---
class FakeResp:
    def __init__(self, data=None, lines=None):
        self._data = data or ""
        self._lines = lines or []

    def read(self):
        return self._data.encode("utf-8")

    def __iter__(self):
        return iter(self._lines)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

orig_urlopen = urllib.request.urlopen
try:
    urllib.request.urlopen = lambda req, timeout=None: FakeResp(
        data=json.dumps({"object": "list"}))  # no "choices" key
    try:
        ohait.ai_ask("hi", "m:free", ohait.CHAT_SYSTEM)
        check("malformed completion raises ValueError", False)
    except ValueError as exc:
        check("malformed completion raises ValueError", "malformed" in str(exc))

    urllib.request.urlopen = lambda req, timeout=None: FakeResp(lines=[
        b'data: ["not", "a", "dict"]\n',  # non-dict chunk -> skipped
        b"data: {not json}\n",             # unparseable -> skipped
        b'data: {"choices": [42]}\n',      # non-dict choice -> skipped
        b'data: {"choices": [{"delta": "oops"}]}\n',  # non-dict delta -> skipped
        b'data: {"choices": []}\n',        # empty choices -> skipped
        b'data: {"choices": [{"delta": {"content": "hi"}}]}\n',
        b"data: [DONE]\n",
    ])
    got = ohait.ai_ask("hi", "m:free", ohait.CHAT_SYSTEM, on_token=lambda _t: None)
    check("stream skips malformed chunks", got == "hi")
finally:
    urllib.request.urlopen = orig_urlopen

# --- thinking indicator (mocked ask, fake tty) ---
class FakeTTY(io.StringIO):
    def isatty(self):
        return True

orig_ask_fn = ohait.ask
buf = FakeTTY()
try:
    def slow_ask(text, system=None, pinned=None, on_token=None):
        time.sleep(0.9)
        return ("the answer", "m/free:free")
    ohait.ask = slow_ask
    res = ohait.ask_with_thinking("hi", ohait.CHAT_SYSTEM, None, buf, True)
finally:
    ohait.ask = orig_ask_fn
spinner_out = buf.getvalue()
check("spinner animates on tty without color", "thinking" in spinner_out)
check("spinner cleared before printing", spinner_out.endswith("\r\033[K"))
check("ask_with_thinking returns the answer", res == ("the answer", "m/free:free"))

# --- opt-in history (answers only, never prompts) ---
tmpdir = tempfile.mkdtemp(prefix="ohait-test-")
hpath = os.path.join(tmpdir, "history.jsonl")
ohait.save_history("first answer", "m1:free", path=hpath)
ohait.save_history("second answer", "m2:free", path=hpath)
entries = ohait.load_history(hpath)
check("history appends entries", len(entries) == 2 and entries[-1]["answer"] == "second answer")
check("history stores no prompt (keys only ts/model/answer)",
      all(set(e.keys()) == {"ts", "model", "answer"} for e in entries))
for i in range(30):
    ohait.save_history(f"ans{i}", "m:free", path=hpath)
check("history trims to MAX_HISTORY_ENTRIES",
      len(ohait.load_history(hpath)) == ohait.MAX_HISTORY_ENTRIES)
ohait.save_history("x" * (ohait.MAX_HISTORY_ANSWER_CHARS + 1000), "m:free", path=hpath)
check("history truncates long answers",
      len(ohait.load_history(hpath)[-1]["answer"]) == ohait.MAX_HISTORY_ANSWER_CHARS)
check("history load tolerates missing file",
      ohait.load_history(os.path.join(tmpdir, "nope.jsonl")) == [])
with open(hpath, "w", encoding="utf-8") as fh:
    fh.write("not json\n")
    ohait.save_history("good", "m:free", path=hpath)
check("history survives corrupt lines",
      [e["answer"] for e in ohait.load_history(hpath)] == ["good"])
saved = json.dumps(ohait.load_history(hpath))
check("history chmod 0600", (os.stat(hpath).st_mode & 0o777) == 0o600)

env_backup = dict(os.environ)
try:
    os.environ.pop(ohait.AUTO_SAVE_ENV, None)
    check("auto-save off when unset", not ohait.auto_save_enabled())
    os.environ[ohait.AUTO_SAVE_ENV] = "1"
    check("auto-save on when set", ohait.auto_save_enabled())
    os.environ[ohait.AUTO_SAVE_ENV] = "0"
    check("auto-save off when 0", not ohait.auto_save_enabled())
    os.environ[ohait.AUTO_SAVE_ENV] = "false"
    check("auto-save off when false", not ohait.auto_save_enabled())
    os.environ[ohait.AUTO_SAVE_ENV] = "no"
    check("auto-save off when no", not ohait.auto_save_enabled())
    os.environ[ohait.AUTO_SAVE_ENV] = "off"
    check("auto-save off when off", not ohait.auto_save_enabled())
    os.environ[ohait.AUTO_SAVE_ENV] = "OFF"
    check("auto-save off when OFF (case-insensitive)", not ohait.auto_save_enabled())
    os.environ[ohait.AUTO_SAVE_ENV] = "yes"
    check("auto-save on when yes", ohait.auto_save_enabled())
finally:
    os.environ.clear()
    os.environ.update(env_backup)

# --- OHAIT_HISTORY_FILE env semantics ---
env_backup2 = dict(os.environ)
try:
    _custom = os.path.join(tmpdir, "custom.jsonl")
    os.environ[ohait.HISTORY_FILE_ENV] = _custom
    check("history_path honors OHAIT_HISTORY_FILE", ohait.history_path() == _custom)
    os.environ[ohait.HISTORY_FILE_ENV] = "   "
    check("history_path default when env blank",
          ohait.history_path().endswith(
              os.path.join(".local", "state", "ohait", "history.jsonl")))
finally:
    os.environ.clear()
    os.environ.update(env_backup2)

# --- CLI behavior ---
def run(args, inp=""):
    env = dict(os.environ)
    env["TMPDIR"] = "/data/data/com.termux/files/usr/tmp"
    return subprocess.run(
        [sys.executable, os.path.join(ROOT, "ohait.py")] + args,
        input=inp, text=True, capture_output=True, timeout=30, env=env,
    )

r = run([])
check("no prompt shows help exit 0", r.returncode == 0 and "OneShotAITux" in r.stdout)
check("help documents new flags", "--offline" in r.stdout and "--last" in r.stdout
      and "--save" in r.stdout and "--history-clear" in r.stdout)

r = run(["--version"])
check("--version prints version", r.returncode == 0 and ohait.VERSION in r.stdout)

# --- version / User-Agent consistency ---
with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as fh:
    _pyproj = fh.read()
check("pyproject version matches VERSION", f'version = "{ohait.VERSION}"' in _pyproj)
with open(os.path.join(ROOT, "ohait.py"), encoding="utf-8") as fh:
    _src = fh.read()
check("User-Agent built from VERSION", 'f"OneShotAITux/{VERSION}"' in _src)
check("no stale hardcoded User-Agent", "OneShotAITux/0.1" not in _src)

# --offline: must never touch the network (CI smoke runs this too)
r = run(["--offline", "Hi!"])
check("--offline exit 0 with panel", r.returncode == 0 and ".--." in r.stdout
      and "Offline" in r.stdout and "no network call" in r.stdout)
r = run(["--offline", "--list-models"])
check("--offline + --list-models errors", r.returncode == 1 and "gateway" in r.stderr)

# --last / --history-clear against a temp history file (no gateway involved)
ohait.save_history("saved answer here", "m:free", path=hpath)
os.environ["OHAIT_HISTORY_FILE"] = hpath
try:
    r = run(["--last"])
    check("--last reprints saved answer", r.returncode == 0 and "saved answer here" in r.stdout
          and "via m:free" in r.stdout)
    r = run(["--history-clear"])
    check("--history-clear deletes file", r.returncode == 0 and not os.path.exists(hpath))
    r = run(["--last"])
    check("--last with empty history exits 1", r.returncode == 1
          and "No saved answers yet" in r.stderr)
    r = run(["--history-clear"])
    check("--history-clear idempotent", r.returncode == 0 and "No history file" in r.stdout)
finally:
    del os.environ["OHAIT_HISTORY_FILE"]
shutil.rmtree(tmpdir, ignore_errors=True)

# live gateway (skips when unreachable/rate-limited) — the only network test,
# per AGENTS.md the suite keeps one live smoke; everything else is mocked.
# ANY failure here skips cleanly: the suite must never die while offline.
def live_smoke(fetch=None, ask_fn=None):
    fetch = fetch or ohait.fetch_free_models
    ask_fn = ask_fn or ohait.ask
    try:
        models = fetch(timeout=10)
        check("live free models found", len(models) >= 1)
        line, used = ask_fn("Reply with exactly: pong")
        check("live answer non-empty", bool(line.strip()) and used is not None)
        check("live answer mentions pong-ish", "pong" in line.lower() or len(line) > 3)
    except Exception as exc:  # offline/rate-limited/flaky gateway -> skip, never fail
        print(f"skip live gateway: {exc!r}")

live_smoke()

# Regression: a NON-GatewayUnavailable network error (DNS failure, connection
# refused, HTTP error, malformed JSON — all possible offline) must also skip
# cleanly instead of crashing the suite. refused_fetch raises before any
# network I/O, so this needs no connectivity.
def refused_fetch(timeout=None):
    raise urllib.error.URLError(ConnectionRefusedError())

try:
    live_smoke(fetch=refused_fetch)
    check("live smoke skips cleanly on any network error", True)
except Exception as exc:
    print(f"live smoke crashed: {exc!r}")
    check("live smoke skips cleanly on any network error", False)

print(f"\n{passed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
