#!/data/data/com.termux/files/usr/bin/env python3
"""OneShotAITux — one-shot Kilo gateway chat, keyless. Tux answers, nothing else.

    ohait "Hi!"
    echo "explain this code" | ohait "what does this do?"
    ohait --code "fizzbuzz in python"
    ohait --offline            # no network: Tux says so in a panel

 One prompt in, one answer out. Free models only (anonymous Kilo
 gateway, 200 req/h/IP), auto-picked from the live catalog. Stdlib
 only, no pip installs. The answer prints once in a boxed Tux panel;
 on a tty a `thinking…` line animates in place and clears before
 printing. Transient gateway hiccups (timeouts, 429s, 5xx) are
 retried once per model before falling through to the next free model.

Usage:
    ohait "prompt"          one-shot chat (streaming on a tty)
    ohait --code "prompt"   code-only answer
    ohait --model ID        pin a model id (default: auto-pick free)
    ohait --list-models     list free models the gateway offers
    ohait --offline         skip the gateway entirely (no network call)
    ohait --save            also append the answer to local history
    ohait --last            reprint the last saved answer (no gateway)
    ohait --history-clear   delete the local history file
    ohait --no-color        plain output (also honors NO_COLOR)
    ohait --no-stream       wait for the full answer, then print it
    ohait --version         print the version and exit

Env:
    ONESHOT_MODEL / SKILO_MODEL   pin a model id
    KILO_API_KEY                  optional; anonymous free access works without
    NO_COLOR                      disables color when set
    ONESHOT_HISTORY=1             opt-in: auto-save every answer locally
    OHAIT_HISTORY_FILE            relocate the history file (tests/advanced)

Privacy: prompts are never logged or stored. Opt-in history stores
answers only (never prompts), under $HOME, trimmed to the last
MAX_HISTORY_ENTRIES entries.
"""

import argparse
import json
import os
import shutil
import socket
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request

VERSION = "0.3.0"
GATEWAY = "https://ai-gateway.kilo.ai/api/v1"
ANSWER_TIMEOUT = 30
MODELS_TIMEOUT = 15
MAX_INPUT_CHARS = 8000
MAX_TOKENS = 2000
MAX_MODEL_FAILURES = 2  # stop after 2 stalled models and report the failure
ATTEMPT_BUDGET_SEC = 20  # whole gateway attempt (catalog + models); then report failure
MODEL_ATTEMPTS = 2  # tries per model for transient errors (timeout/429/5xx)
RETRY_BACKOFF_SEC = 1.0  # pause before retrying a transiently-failed model
TRANSIENT_ERROR_KINDS = frozenset({"timeout", "rate-limit", "server"})

# Opt-in local history (answers only, never prompts).
HISTORY_FILE_ENV = "OHAIT_HISTORY_FILE"
AUTO_SAVE_ENV = "ONESHOT_HISTORY"
MAX_HISTORY_ENTRIES = 20
MAX_HISTORY_ANSWER_CHARS = 4000

TUX = r"""
      .--.
     |o_o |
     |:_/ |
    //   \ \
   (|     | )
  /'\_   _/`\
  \___)=(___/
"""



CHAT_SYSTEM = "You are Tux, the friendly Linux penguin assistant. Answer helpfully and concisely."
CODE_SYSTEM = "You are Tux, a coding assistant. Output ONLY valid code, no markdown fences, no explanation."


def is_free_model(m):
    # Keyless anonymous access only works for models the gateway marks
    # free: `:free` suffix OR isFree flag. Zero-pricing alone is NOT
    # enough (some paid ids list 0 prompt price but still 401 keyless).
    mid = str(m.get("id", ""))
    return mid.endswith(":free") or m.get("isFree") is True


def pick_free_model(models, pinned=None):
    """Auto-pick the best free model: pinned > preferredIndex > first."""
    free = [m for m in models if is_free_model(m)]
    if not free:
        return None
    if pinned:
        for m in free:
            if m.get("id") == pinned:
                return m["id"]
        return pinned  # trust the user even if not listed
    def rank(m):
        idx = m.get("preferredIndex")
        return (0, idx) if isinstance(idx, (int, float)) else (1, 0)
    free.sort(key=rank)
    return free[0]["id"]


def model_candidates(models, pinned=None):
    """Ordered candidate ids: pinned first, then free catalog order."""
    out = []
    if pinned:
        out.append(pinned)
    first = pick_free_model(models)
    if first and first not in out:
        out.append(first)
    for m in models:
        if is_free_model(m) and m.get("id") not in out:
            out.append(m["id"])
    return out


def fetch_free_models(timeout=MODELS_TIMEOUT):
    req = urllib.request.Request(
        f"{GATEWAY}/models", headers={"User-Agent": f"OneShotAITux/{VERSION}"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.load(resp)
    return [m for m in data.get("data", []) if is_free_model(m)]


def classify_gateway_error(exc):
    """Return (kind, hint) for a gateway failure — kind drives retry policy,
    hint is the human-friendly tail of the error message. Pure/testable."""
    if isinstance(exc, urllib.error.HTTPError):
        code = exc.code
        if code in (401, 403):
            return "auth", "the model rejected our request (some models need KILO_API_KEY)"
        if code == 429:
            return "rate-limit", "rate limited by the gateway (200 req/h anonymous)"
        if code == 408:
            return "timeout", "the request timed out (HTTP 408)"
        if code >= 500:
            return "server", f"gateway server error ({code})"
        return "http", f"HTTP {code} from the gateway"
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, (socket.gaierror, TimeoutError)) or reason is None:
            return "offline", "no network route to the gateway (offline? DNS?)"
        return "network", f"network error ({reason})"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "timeout", "the request timed out"
    return "other", (str(exc) or exc.__class__.__name__)


def normalize_answer(content):
    """Keep line structure (code blocks, paragraphs) while tidying:
    rstrip each line, collapse blank-line runs to one, trim the ends."""
    lines = [ln.rstrip() for ln in str(content).splitlines()]
    out_lines = []
    pending_blank = False
    for ln in lines:
        if not ln:
            if out_lines and not pending_blank:
                out_lines.append("")
                pending_blank = True
            continue
        pending_blank = False
        out_lines.append(ln)
    while out_lines and not out_lines[-1]:
        out_lines.pop()
    return "\n".join(out_lines)


def display_width(s):
    """Terminal cell width: 🔥/wide chars = 2, combining/ZWJ = 0."""
    w = 0
    for ch in str(s):
        if unicodedata.combining(ch) or ch == "\u200d":
            continue
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return w


def pad_display(s, width):
    """Pad s with spaces up to `width` terminal cells (wide-char aware)."""
    return str(s) + " " * max(0, width - display_width(s))


def wrap_text(text, width):
    """Word-wrap plain text to `width` display cells (long words hard-split
    on cell boundaries, so CJK/emoji stay inside the box)."""
    words = " ".join(str(text).split()).split(" ")
    lines, cur = [], ""
    for w in words:
        while display_width(w) > width:
            if cur:
                lines.append(cur)
                cur = ""
            cut, acc = 0, 0
            for i, ch in enumerate(w):
                cw = display_width(ch)
                if acc + cw > width:
                    break
                acc += cw
                cut = i + 1
            if cut == 0:  # degenerate: first char wider than width
                cut = 1
            lines.append(w[:cut])
            w = w[cut:]
        if not cur:
            cur = w
        elif display_width(cur) + 1 + display_width(w) <= width:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur or not lines:
        lines.append(cur)
    return lines


def boxed_tux(answer, model_id, width=None, note=None):
    """Rounded box, ` Tux ` label on the top-left border, answer inside,
    Tux figure below the box. Width fits the terminal (max 72 cols);
    paragraphs in the answer are preserved."""
    if width is None:
        width = min(72, max(40, shutil.get_terminal_size((64, 24)).columns - 2))
    inner = max(20, width - 2)  # space between │ │ with 1-col padding each side
    title = " Tux "
    if note is None:
        note = (f"(via {model_id} · Kilo free gateway)" if model_id
                else "(offline — gateway unreachable)")
    top_inner = max(0, width - display_width(title))
    lines = [f"╭{title}{'─' * top_inner}╮"]
    for para in str(answer).split("\n"):
        for chunk in wrap_text(para, inner):
            lines.append(f"│ {pad_display(chunk, inner)} │")
    lines.append(f"╰{'─' * width}╯")
    lines.append("")
    lines.extend(TUX.strip("\n").splitlines())
    lines.append(note)
    return "\n".join(lines)


def ai_ask(text, model_id, system, on_token=None, timeout=ANSWER_TIMEOUT):
    """One chat completion (streaming when on_token given). Returns text."""
    body = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": text[:MAX_INPUT_CHARS]},
        ],
        "max_tokens": MAX_TOKENS,
        "temperature": 0.7,
        "stream": on_token is not None,
    }
    headers = {
        "Content-Type": "application/json",
        "User-Agent": f"OneShotAITux/{VERSION}",
    }
    key = os.environ.get("KILO_API_KEY", "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(
        f"{GATEWAY}/chat/completions",
        data=json.dumps(body).encode(),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if on_token is None:
            data = json.load(resp)
            try:
                msg = data["choices"][0]["message"]
                content = (msg.get("content") or "").strip()
            except (KeyError, IndexError, TypeError, AttributeError):
                raise ValueError("malformed completion response") from None
            if not content:
                raise ValueError("empty completion (reasoning-only response)")
            return normalize_answer(content)
        # streaming: SSE lines, accumulate delta.content
        answer = ""
        for raw in resp:
            line = raw.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                chunk = json.loads(payload)
            except ValueError:
                continue  # not JSON (keep-alive/comment line) — skip
            if not isinstance(chunk, dict):
                continue  # malformed chunk — skip, don't kill the stream
            choices = chunk.get("choices")
            if not isinstance(choices, list) or not choices:
                continue
            choice = choices[0]
            if not isinstance(choice, dict):
                continue
            delta = choice.get("delta")
            if not isinstance(delta, dict):
                continue
            content = delta.get("content") or ""
            if content:
                answer += content
                on_token(content)
        if not answer.strip():
            raise ValueError("empty stream (reasoning-only?)")
        return normalize_answer(answer)


class GatewayUnavailable(Exception):
    pass


def ask(text, system=CHAT_SYSTEM, pinned=None, on_token=None):
    """Return (answer, model_id). Raises GatewayUnavailable on failure.

    Tries the pinned/auto-picked free model first, then falls through
    the remaining free models until one answers with real content.
    Transient failures (timeout/429/5xx) get one retry per model;
    auth/empty/other failures fall straight through. No canned
    fallback: if every candidate fails, the caller reports it.
    """
    deadline = time.monotonic() + ATTEMPT_BUDGET_SEC
    try:
        models = fetch_free_models(timeout=max(3, int(deadline - time.monotonic())))
    except Exception as exc:
        _kind, hint = classify_gateway_error(exc)
        raise GatewayUnavailable(f"could not list free models ({hint})") from exc
    candidates = model_candidates(models, pinned)
    if not candidates:
        raise GatewayUnavailable("no free models returned by the gateway")
    failures = 0
    last_error = None
    for model_id in candidates:
        attempts = 0
        model_failed = False
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 1:
                model_failed = True
                break
            attempts += 1
            try:
                return ai_ask(text, model_id, system, on_token=on_token,
                              timeout=max(3, int(remaining))), model_id
            except Exception as exc:
                last_error = exc
                kind, _hint = classify_gateway_error(exc)
                if (kind in TRANSIENT_ERROR_KINDS and attempts < MODEL_ATTEMPTS
                        and deadline - time.monotonic() > RETRY_BACKOFF_SEC + 1):
                    time.sleep(RETRY_BACKOFF_SEC * attempts)
                    continue
                model_failed = True
                break
        if model_failed:
            failures += 1
            if failures >= MAX_MODEL_FAILURES:
                break
    _kind, hint = classify_gateway_error(last_error) if last_error else ("other", "unknown")
    raise GatewayUnavailable(f"no free model could answer (last: {hint})")


def render_boxed(answer, model_id, color, note=None):
    """Boxed Tux panel as a string (color: bold label, dim note)."""
    boxed = boxed_tux(answer, model_id, note=note)
    if color:
        rows = boxed.splitlines()
        rows[0] = rows[0].replace(" Tux ", "\033[1m Tux \033[0m", 1)
        rows[-1] = f"\033[2m{rows[-1]}\033[0m"
        boxed = "\n".join(rows)
    return boxed


def show_answer(line, model_id, color, note=None):
    """Print the answer once, in the boxed Tux layout."""
    print(render_boxed(line, model_id, color, note=note))


def history_path():
    """Where opt-in history lives: $OHAIT_HISTORY_FILE or ~/.local/state."""
    env = os.environ.get(HISTORY_FILE_ENV, "").strip()
    if env:
        return env
    return os.path.join(os.path.expanduser("~"), ".local", "state", "ohait",
                        "history.jsonl")


def load_history(path=None):
    """Read history entries (newest last). Missing/corrupt file -> []."""
    path = path or history_path()
    entries = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and entry.get("answer"):
                    entries.append(entry)
    except OSError:
        return []
    return entries


def save_history(answer, model_id, path=None):
    """Append one entry — timestamp, model id, answer. NEVER the prompt.
    Trims to the last MAX_HISTORY_ENTRIES. Returns the path written."""
    path = path or history_path()
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model": model_id,
        "answer": str(answer)[:MAX_HISTORY_ANSWER_CHARS],
    }
    entries = load_history(path)
    entries.append(entry)
    entries = entries[-MAX_HISTORY_ENTRIES:]
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    # Explicit 0600 at creation (umask-proof): answers must never be
    # world-readable, even for the moment between create and rename.
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        for e in entries:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass  # best effort; contents are answers only, never prompts
    return path


def clear_history(path=None):
    """Delete the history file. True if it existed."""
    path = path or history_path()
    try:
        os.unlink(path)
        return True
    except OSError:
        return False


def auto_save_enabled():
    """ONESHOT_HISTORY opts into saving every answer (set to 0/false/no/off = off)."""
    val = os.environ.get(AUTO_SAVE_ENV, "").strip().lower()
    return bool(val) and val not in ("0", "no", "false", "off")


def ask_with_thinking(text, system, pinned, out, stream):
    """Ask; on a tty show one `thinking…` line (with elapsed seconds),
    always cleared after. Non-tty or --no-stream: wait silently."""
    live = out.isatty() and stream
    if not live:
        return ask(text, system=system, pinned=pinned,
                   on_token=None)
    stop = threading.Event()

    def think():
        n = 0
        start = time.monotonic()
        while not stop.is_set():
            n += 1
            secs = int(time.monotonic() - start)
            suffix = f" {secs}s" if secs >= 1 else ""
            out.write(f"\rthinking{'.' * (n % 4)}{suffix}\033[K")
            out.flush()
            stop.wait(0.4)

    t = threading.Thread(target=think, daemon=True)
    t.start()
    try:
        # stream into buffer only (thinking owns the line); print after clear.
        # on_token must be non-None so the gateway call streams (SSE).
        result = ask(text, system=system, pinned=pinned,
                     on_token=lambda _tok: None)
    finally:
        stop.set()
        t.join(timeout=1)
        out.write("\r\033[K")
        out.flush()
    return result


HELP = f"""OneShotAITux — one-shot Kilo chat. Tux answers, nothing else.

    ohait "Hi!"
    echo "what does this do?" | ohait
    ohait --code "fizzbuzz in python"
    ohait --offline            # no network: Tux says so in a panel

Options:
    --code           code-only answer
    --model ID       pin a model id (default: auto-pick free; see --list-models)
    --list-models    list free models from the Kilo gateway
    --offline        skip the gateway entirely (no network call)
    --save           append this answer to the local history (opt-in)
    --last           reprint the last saved answer (no gateway call)
    --history-clear  delete the local history file
    --no-stream      wait for the full answer, then print it
    --no-color       plain output (also honors NO_COLOR)
    --version        print the version

History: answers only (never prompts), last {MAX_HISTORY_ENTRIES} entries, in
    ~/.local/state/ohait/history.jsonl (or $OHAIT_HISTORY_FILE).
    Auto-save every answer with ONESHOT_HISTORY=1.
Env: ONESHOT_MODEL / SKILO_MODEL, KILO_API_KEY (optional, keyless works)
Gate: https://ai-gateway.kilo.ai/api/v1 (anonymous free models)
"""


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True, description="OneShotAITux one-shot chat.")
    ap.add_argument("prompt", nargs="*", help="one-shot prompt (or pipe via stdin)")
    ap.add_argument("--code", action="store_true", help="code-only answer")
    ap.add_argument("--model", default=None, help="pin a free model id")
    ap.add_argument("--list-models", action="store_true", help="list free gateway models")
    ap.add_argument("--offline", action="store_true",
                    help="skip the gateway; print an offline notice (no network)")
    ap.add_argument("--save", action="store_true",
                    help="append this answer to the local history (opt-in)")
    ap.add_argument("--last", action="store_true",
                    help="print the last saved answer (no gateway call)")
    ap.add_argument("--history-clear", action="store_true",
                    help="delete the local history file")
    ap.add_argument("--no-stream", action="store_true", help="wait for full answer")
    ap.add_argument("--no-color", action="store_true", help="plain output")
    ap.add_argument("--version", action="version", version=f"OneShotAITux {VERSION}")
    args = ap.parse_args(argv)

    color = not args.no_color and not os.environ.get("NO_COLOR") and sys.stdout.isatty()

    if args.history_clear:
        if clear_history():
            print("History cleared.")
        else:
            print("No history file to clear.")
        return 0

    if args.last:
        entries = load_history()
        if not entries:
            print('No saved answers yet — run a question with --save, '
                  'or set ONESHOT_HISTORY=1.', file=sys.stderr)
            return 1
        last = entries[-1]
        note = (f"(saved {last.get('ts') or 'unknown time'} · "
                f"via {last.get('model') or 'unknown model'})")
        show_answer(last.get("answer", ""), None, color, note=note)
        return 0

    if args.list_models:
        if args.offline:
            print("--offline cannot list models — that needs the gateway.",
                  file=sys.stderr)
            return 1
        try:
            models = fetch_free_models()
        except Exception as exc:
            _kind, hint = classify_gateway_error(exc)
            print(f"Could not reach the gateway ({hint}): {exc}", file=sys.stderr)
            return 1
        for m in models:
            mid = m.get("id")
            if mid:
                print(mid)
        return 0

    prompt = " ".join(args.prompt).strip()
    if not sys.stdin.isatty():
        piped = sys.stdin.read().strip()
        if piped:
            prompt = (piped + "\n\n" + prompt).strip() if prompt else piped
    if not prompt:
        print(HELP)
        return 0

    if args.offline:
        show_answer("Offline mode — Tux skipped the gateway; no network "
                    "call was made.\nDrop --offline to ask a free Kilo model.",
                    None, color, note="--offline — no network call was made")
        return 0

    pinned = (args.model or os.environ.get("ONESHOT_MODEL")
              or os.environ.get("SKILO_MODEL") or None)
    system = CODE_SYSTEM if args.code else CHAT_SYSTEM
    stream = not args.no_stream and sys.stdout.isatty()

    try:
        if stream:
            # TTY: thinking line while streaming into a buffer, then box.
            line, model_id = ask_with_thinking(prompt, system, pinned, sys.stdout, True)
        elif args.no_stream:
            line, model_id = ask(prompt, system=system, pinned=pinned)
        else:
            # Piped stdout: still stream (first tokens ~1s vs 10-40s waits),
            # buffer silently so the box still prints once, complete.
            line, model_id = ask(prompt, system=system, pinned=pinned,
                                 on_token=lambda _tok: None)
    except GatewayUnavailable as exc:
        print(f"Tux couldn't answer — {exc}", file=sys.stderr)
        return 1
    if args.save or auto_save_enabled():
        try:
            save_history(line, model_id)
        except OSError as exc:
            print(f"Warning: could not save history ({exc}).", file=sys.stderr)
    show_answer(line, model_id, color)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
