#!/data/data/com.termux/files/usr/bin/env python3
"""OneShotAITux — one-shot Kilo gateway chat, keyless. Tux answers, nothing else.

    ohait "Hi!"
    echo "explain this code" | ohait "what does this do?"
    ohait --code "fizzbuzz in python"

 One prompt in, one answer out. Free models only (anonymous Kilo
 gateway, 200 req/h/IP), auto-picked from the live catalog. Stdlib
 only, no pip installs. Answers stream to stdout; spinner to stderr.

 Usage:
    ohait "prompt"          one-shot chat (streaming on a tty)
    ohait --code "prompt"   code-only answer
    ohait --model ID        pin a model id (default: auto-pick free)
    ohait --list-models     list free models the gateway offers
    ohait --no-color        plain output (also honors NO_COLOR)
    ohait --no-stream       wait for the full answer, then print it

 Env:
    ONESHOT_MODEL / SKILO_MODEL   pin a model id
    KILO_API_KEY                  optional; anonymous free access works without
    NO_COLOR                      disables color when set
"""

import argparse
import json
import os
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request

GATEWAY = "https://ai-gateway.kilo.ai/api/v1"
ROAST_TIMEOUT = 30
MODELS_TIMEOUT = 15
MAX_INPUT_CHARS = 8000
MAX_TOKENS = 2000
MAX_MODEL_FAILURES = 2  # stop after 2 stalled models and report the failure
ATTEMPT_BUDGET_SEC = 20  # whole gateway attempt (catalog + models); then report failure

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
    first = pick_free_model(models) if models else None
    if first and first not in out:
        out.append(first)
    for m in models:
        if is_free_model(m) and m.get("id") not in out:
            out.append(m["id"])
    return out


def fetch_free_models(timeout=MODELS_TIMEOUT):
    req = urllib.request.Request(
        f"{GATEWAY}/models", headers={"User-Agent": "OneShotAITux/0.1"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.load(resp)
    return [m for m in data.get("data", []) if is_free_model(m)]


def wrap_text(text, width):
    """Word-wrap plain text to `width` cols (long words hard-split)."""
    words = " ".join(str(text).split()).split(" ")
    lines, cur = [], ""
    for w in words:
        while len(w) > width:
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(w[:width])
            w = w[width:]
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur or not lines:
        lines.append(cur)
    return lines


def display_width(s):
    """Terminal cell width: 🔥/wide chars = 2, combining/ZWJ = 0."""
    import unicodedata as _ud
    w = 0
    for ch in str(s):
        if _ud.combining(ch) or ch == "\u200d":
            continue
        w += 2 if _ud.east_asian_width(ch) in ("W", "F") else 1
    return w


def boxed_tux(answer, model_id, width=None):
    """Rounded box, ` Tux ` label on the top-left border, answer inside,
    Tux figure below the box. Width fits the terminal (max 72 cols);
    paragraphs in the answer are preserved."""
    if width is None:
        width = min(72, max(40, shutil.get_terminal_size((64, 24)).columns - 2))
    inner = max(20, width - 2)  # space between │ │ with 1-col padding each side
    title = " Tux "
    note = f"(via {model_id} · Kilo free gateway)" if model_id else "(offline — gateway unreachable or --offline)"
    top_inner = max(0, width - display_width(title))
    lines = [f"╭{title}{'─' * top_inner}╮"]
    for para in str(answer).split("\n"):
        for chunk in wrap_text(para, inner):
            lines.append(f"│ {chunk:<{inner}} │")
    lines.append(f"╰{'─' * width}╯")
    lines.append("")
    lines.extend(TUX.strip("\n").splitlines())
    lines.append(note)
    return "\n".join(lines)

def ai_ask(text, model_id, system, on_token=None, timeout=ROAST_TIMEOUT):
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
        "User-Agent": "OneShotAITux/0.1",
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
            msg = data["choices"][0]["message"]
            content = (msg.get("content") or "").strip()
            if not content:
                raise ValueError("empty completion (reasoning-only response)")
            return " ".join(content.split())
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
            except Exception:
                continue
            choices = chunk.get("choices") or []
            if not choices:
                continue
            content = (choices[0].get("delta") or {}).get("content") or ""
            if content:
                answer += content
                on_token(content)
        if not answer.strip():
            raise ValueError("empty stream (reasoning-only?)")
        return answer


class GatewayUnavailable(Exception):
    pass


def ask(text, system=CHAT_SYSTEM, pinned=None, on_token=None):
    """Return (answer, model_id). Raises GatewayUnavailable on failure.

    Tries the pinned/auto-picked free model first, then falls through
    the remaining free models until one answers with real content.
    No canned fallback: if every candidate fails, the caller reports it.
    """
    import time as _time
    deadline = _time.monotonic() + ATTEMPT_BUDGET_SEC
    try:
        models = fetch_free_models(timeout=max(3, int(deadline - _time.monotonic())))
    except Exception as exc:
        raise GatewayUnavailable(f"could not list free models: {exc}") from exc
    failures = 0
    last_error = None
    for model_id in model_candidates(models, pinned):
        remaining = deadline - _time.monotonic()
        if remaining <= 1:
            break
        try:
            return ai_ask(text, model_id, system, on_token=on_token,
                          timeout=max(3, int(remaining))), model_id
        except Exception as exc:
            last_error = exc
            failures += 1
            if failures >= MAX_MODEL_FAILURES:
                break
            continue
    if not model_candidates(models, pinned):
        raise GatewayUnavailable("no free models returned by the gateway")
    raise GatewayUnavailable(f"every free model failed (last: {last_error})")


def show_answer(line, model_id, color):
    """Print the answer once, in the boxed Tux layout (color: bold label)."""
    boxed = boxed_tux(line, model_id)
    if color:
        rows = boxed.splitlines()
        rows[0] = rows[0].replace(" Tux ", "\033[1m Tux \033[0m", 1)
        rows[-1] = f"\033[2m{rows[-1]}\033[0m"
        boxed = "\n".join(rows)
    print(boxed)


def ask_with_thinking(text, system, pinned, color, out, stream):
    """Ask; on a tty show one `thinking…` line, always cleared after."""
    live = color and out.isatty() and stream
    if not live:
        return ask(text, system=system, pinned=pinned,
                   on_token=None)
    stop = threading.Event()
    streamed = []

    def think():
        n = 0
        while not stop.is_set():
            n += 1
            out.write(f"\rthinking{'.' * (n % 4)}\033[K")
            out.flush()
            stop.wait(0.4)

    def emit(tok):
        streamed.append(tok)

    t = threading.Thread(target=think, daemon=True)
    t.start()
    try:
        # stream into buffer only (thinking owns the line); print after clear
        result = ask(text, system=system, pinned=pinned, on_token=emit)
    finally:
        stop.set()
        t.join(timeout=1)
        out.write("\r\033[K")
        out.flush()
    return result


HELP = """OneShotAITux — one-shot Kilo chat. Tux answers, nothing else.

    ohait "Hi!"
    echo "what does this do?" | ohait
    ohait --code "fizzbuzz in python"

Options:
    --code           code-only answer
    --model ID       pin a model id (default: auto-pick free; see --list-models)
    --list-models    list free models from the Kilo gateway
    --no-stream      wait for the full answer, then print it
    --no-color       plain output (also honors NO_COLOR)

Env: ONESHOT_MODEL / SKILO_MODEL, KILO_API_KEY (optional, keyless works)
Gate: https://ai-gateway.kilo.ai/api/v1 (anonymous free models)
"""


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True, description="OneShotAITux one-shot chat.")
    ap.add_argument("prompt", nargs="*", help="one-shot prompt (or pipe via stdin)")
    ap.add_argument("--code", action="store_true", help="code-only answer")
    ap.add_argument("--model", default=None, help="pin a free model id")
    ap.add_argument("--list-models", action="store_true", help="list free gateway models")
    ap.add_argument("--no-stream", action="store_true", help="wait for full answer")
    ap.add_argument("--no-color", action="store_true", help="plain output")
    args = ap.parse_args(argv)

    color = not args.no_color and not os.environ.get("NO_COLOR") and sys.stdout.isatty()

    if args.list_models:
        try:
            models = fetch_free_models()
        except Exception as exc:
            print(f"Could not reach the gateway: {exc}", file=sys.stderr)
            return 1
        for m in models:
            print(m["id"])
        return 0

    prompt = " ".join(args.prompt).strip()
    if not sys.stdin.isatty():
        piped = sys.stdin.read().strip()
        if piped:
            prompt = (piped + "\n\n" + prompt).strip() if prompt else piped
    if not prompt:
        print(HELP)
        return 0

    pinned = (args.model or os.environ.get("ONESHOT_MODEL")
              or os.environ.get("SKILO_MODEL") or None)
    system = CODE_SYSTEM if args.code else CHAT_SYSTEM
    stream = not args.no_stream and sys.stdout.isatty()

    try:
        if stream:
            # TTY: thinking line while streaming into a buffer, then bubble.
            line, model_id = ask_with_thinking(prompt, system, pinned, color, sys.stdout, True)
        elif args.no_stream:
            line, model_id = ask(prompt, system=system, pinned=pinned)
        else:
            # Piped stdout: still stream (first tokens ~1s vs 10-40s waits),
            # buffer silently so the box still prints once, complete.
            line, model_id = ask(prompt, system=system, pinned=pinned,
                                 on_token=lambda _tok: None)
    except GatewayUnavailable as exc:
        print(f"Tux couldn't answer — {exc}. Check your network and try again.", file=sys.stderr)
        return 1
    show_answer(line, model_id, color)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
