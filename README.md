# OneShotAITux

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**One-shot Kilo gateway chat. Keyless. Tux answers, nothing else.** · [**Live page**](https://mark44928.github.io/OneShotAITux/)

![OneShotAITux (live site)](docs/screenshot-web.png)

```bash
ohait "Hi!"
# ╭ Tux ───────────────────────────────────────────╮
# │ Hello, how can Tux help you?                   │
# ╰────────────────────────────────────────────────╯
#
#       .--.
#      |o_o |
```

(The real output is a boxed Tux panel — see below.)

One prompt in, one answer out. No REPL, no modes to learn, no API key, no `pip install` — Python standard library only. Works on Termux and Linux.

## Quick start

```bash
python3 ohait.py "Hi!"
echo "explain this code" | python3 ohait.py
python3 ohait.py --code "fizzbuzz in python" > fizz.py
python3 ohait.py --list-models   # today's free models (keyless)
python3 ohait.py --offline "Hi!" # no network: Tux says so in a panel
python3 ohait.py --save "Hi!" && python3 ohait.py --last  # opt-in local history
make install                       # -> $PREFIX/bin/ohait (Termux default)
```

## How it works

1. You ask: `ohait "prompt"` (or pipe text on stdin; pipe + prompt combine).
2. OneShotAITux fetches the [Kilo AI Gateway](https://kilo.ai/docs/gateway) catalog (`GET /api/v1/models`, no auth), filters to **free** models (`:free` suffix or `isFree`), and auto-picks one (`preferredIndex` wins). Failures fall through to the next free model.
3. It streams the answer in (`POST /chat/completions`, `stream: true`, `max_tokens: 2000`). On a terminal a single `thinking…` line (with elapsed seconds) animates in place, then clears when the answer lands. Transient gateway hiccups — timeouts, HTTP 429, HTTP 5xx — are retried once per model before falling through to the next free model; the failure message tells you what actually went wrong (offline vs rate-limited vs auth).
4. The answer prints **once**, inside a boxed Tux panel (rounded box drawn in-process, Tux figure below it), with line breaks and code indentation preserved. Answers are written for tty streaming; piped stdout gets the full answer at once.

No key needed for free models (anonymous allowance: 200 req/h/IP). Optional `KILO_API_KEY` unlocks paid models too. Pin one with `--model ID`, `ONESHOT_MODEL`, or `SKILO_MODEL`. Don't hardcode a free model id — availability churns; `--list-models` is the live truth.

## Real output

```
$ ohait "Hi!"
╭ Tux ─────────────────────────────────────────────────╮
│ Hello, how can Tux help you?                         │
╰──────────────────────────────────────────────────────╯

      .--.
     |o_o |
     |:_/ |
    //   \ \
   (|     | )
  /'\_   _/`\
  \___)=(___/
(via nvidia/nemotron-3.5-lightning:free · Kilo free gateway)
```

(Auto-picked model varies; the answer is generated live.)

## Options

| Flag | Effect |
|---|---|
| `--code` | code-only answer (no fences) |
| `--model ID` | pin a model id |
| `--no-stream` | wait for the full answer |
| `--list-models` | list free models |
| `--offline` | skip the gateway entirely (no network call, exit 0) |
| `--save` | append this answer to the local history (opt-in) |
| `--last` | reprint the last saved answer (no gateway call) |
| `--history-clear` | delete the local history file |
| `--no-color` | plain output (also honors `NO_COLOR`) |
| `--version` | print the version |

## Offline mode

`ohait --offline "Hi!"` never touches the network: Tux prints an offline
panel and exits 0. Handy on a dead connection, in CI, or when you just
want the panel without burning the anonymous rate limit. Gateway errors
during a normal run are classified for you — offline vs rate-limited vs
auth vs server — so the exit-1 message says what to do next.

## Local history (opt-in)

By default nothing is stored. With `--save` (or `ONESHOT_HISTORY=1` to
auto-save every answer), each answer is appended to
`~/.local/state/ohait/history.jsonl` (override with `OHAIT_HISTORY_FILE`):

```bash
ohait --save "what is a monad?"   # answer + model + timestamp, nothing else
ohait --last                      # reprint it later, no gateway call
ohait --history-clear             # wipe the file
```

**Prompts are never stored** — only the answer, the model id, and a
timestamp. The file is capped at the last 20 entries (long answers
truncated), created with mode 0600, and written atomically.

## Privacy

Your prompt is sent to the gateway model you (or auto-pick) chose. Don't send secrets, tokens, or private logs. Some free providers log prompts. Locally, nothing is stored unless you opt in with `--save` / `ONESHOT_HISTORY=1` (answers only, never prompts — see [Local history](#local-history-opt-in)).

## Tests

```bash
make check   # compile + unit tests + pipe behavior (live test skips when the gateway is unreachable)
```

## Related Mark44928 projects

- [OhMyTux](https://github.com/Mark44928/OhMyTux) — pipe anything to Tux, get roasted
- [Pythonator](https://github.com/Mark44928/Pythonator) — stdlib-core calculator REPL (optional Textual TUI extra)
- [SnakTUI](https://github.com/Mark44928/SnakTUI) — neon terminal Snake
- [KeylessChat](https://github.com/Mark44928/KeylessChat) — free-model browser chat (no login)
- Full hub: [Mark44928](https://mark44928.github.io/Mark44928/)
