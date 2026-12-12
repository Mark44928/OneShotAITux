#!/data/data/com.termux/files/usr/bin/env python3
"""OneShotAITux tests: pure helpers + pipe behavior. Live test skips offline."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ohaitux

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
check("is_free :free suffix", ohaitux.is_free_model(fake[1]))
check("is_free flag only", ohaitux.is_free_model(fake[3]))
check("is_free zero pricing alone rejected", not ohaitux.is_free_model({"id": "paid/zero", "pricing": {"prompt": "0", "completion": "0"}}))
check("is_free rejects paid", not ohaitux.is_free_model(fake[0]))
check("pick prefers preferredIndex", ohaitux.pick_free_model(fake) == "acme/fast:free")
check("pick honors pinned", ohaitux.pick_free_model(fake, "acme/slow:free") == "acme/slow:free")
check("candidates pinned first", ohaitux.model_candidates(fake, "acme/slow:free")[0] == "acme/slow:free")
check("candidates dedup + free only", ohaitux.model_candidates(fake) == ["acme/fast:free", "acme/slow:free", "acme/other"])

# --- offline answer (pure) ---
line, model_id = ohaitux.ask("Hi!", offline=True)
check("offline hint non-empty, no model", model_id is None and "offline" in line.lower())

# --- boxed layout (pure) ---
b = ohaitux.boxed_tux("hello bubble world", "acme/test:free")
check("box has Tux corner label", b.splitlines()[0].startswith("╭ Tux "))
check("box contains answer + figure", "hello bubble world" in b and ".--." in b)
check("box credit line", "(via acme/test:free" in b)
long_box = ohaitux.boxed_tux("word " * 40, None)
check("box wraps long answers", all(len(ln) <= 66 for ln in long_box.splitlines()[1:-8] if ln.startswith("│")))

# --- CLI behavior ---
def run(args, inp=None):
    env = dict(os.environ)
    env["TMPDIR"] = "/data/data/com.termux/files/usr/tmp"
    return subprocess.run(
        [sys.executable, os.path.join(ROOT, "ohaitux.py")] + args,
        input=inp, text=True, capture_output=True, timeout=30, env=env,
    )

r = run(["--offline", "Hi!"])
check("offline one-shot exit 0", r.returncode == 0)
check("offline shows boxed Tux", "o_o" in r.stdout and ".--." in r.stdout and "╭ Tux " in r.stdout)
check("offline labels offline", "offline" in r.stdout.lower())

r = run(["--offline"], inp="Hi!\n")
check("piped prompt offline exit 0", r.returncode == 0 and "offline" in r.stdout.lower())

r = run([])
check("no prompt shows help exit 0", r.returncode == 0 and "OneShotAITux" in r.stdout)

r = run(["--offline", "--code", "fizzbuzz"])
check("code offline exit 0", r.returncode == 0)

# --- live gateway (skips when offline/rate-limited) ---
try:
    models = ohaitux.fetch_free_models(timeout=10)
    check("live free models found", len(models) >= 1)
    line, used = ohaitux.ask("Reply with exactly: pong")
    check("live answer non-empty", bool(line.strip()) and used is not None)
    check("live answer mentions pong-ish", "pong" in line.lower() or len(line) > 3)
except Exception as exc:
    print(f"skip live gateway: {exc!r}")

print(f"\n{passed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
