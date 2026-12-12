# OneShotAITux

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**One-shot Kilo gateway chat. Keyless. Tux answers, nothing else.** · [**Live page**](https://mark44928.github.io/OneShotAITux/)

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
make install                       # -> $PREFIX/bin/ohait (Termux default)
```

## How it works

1. You ask: `ohait "prompt"` (or pipe text on stdin; pipe + prompt combine).
2. OneShotAITux fetches the [Kilo AI Gateway](https://kilo.ai/docs/gateway) catalog (`GET /api/v1/models`, no auth), filters to **free** models (`:free` suffix or `isFree`), and auto-picks one (`preferredIndex` wins). Failures fall through to the next free model.
3. It streams the answer in (`POST /chat/completions`, `stream: true`, `max_tokens: 1000`). On a terminal a single `thinking…` line animates in place, then clears when the answer lands.
4. The answer prints **once**, inside a boxed Tux panel (rounded box drawn in-process, Tux figure below it). Answers are written for tty streaming; piped stdout gets the full answer at once.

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
| `--offline` | no network (Tux + offline hint) |
| `--no-color` | plain output (also honors `NO_COLOR`) |

## Privacy

Your prompt is sent to the gateway model you (or auto-pick) chose. Don't send secrets, tokens, or private logs. Some free providers log prompts.

## Tests

```bash
make check   # compile + unit tests + pipe behavior (live test skips when offline)
```

## Related Mark44928 projects

- [OhMyTux](https://github.com/Mark44928/OhMyTux) — pipe anything to Tux, get roasted
- [Pythonator](https://github.com/Mark44928/Pythonator) — dependency-free calculator REPL
- [SnakTUI](https://github.com/Mark44928/SnakTUI) — neon terminal Snake
- [KeylessChat](https://github.com/Mark44928/KeylessChat) — free-model browser chat (no login)
- Full hub: [Mark44928](https://mark44928.github.io/Mark44928/)
