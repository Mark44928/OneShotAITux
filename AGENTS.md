# AGENTS.md — OhShotAITux

## Project

Tiny Python CLI (stdlib only, no deps, no build): one-shot Kilo gateway chat. `ohaitux "prompt"` (or piped stdin) gets one streamed answer from a keyless free model, printed once in a `cowsay -f tux` bubble. Sibling of OhMyTux (roasts) — this one just answers. Termux + Linux. One file ships: `ohaitux.py`. Tests in `tests/test_ohaitux.py` (pure helpers + pipe behavior + live-gateway smoke that skips when offline).

## Termux Notes

- Working dir: `~/repos/OhShotAITux` (/data/data/com.termux/files/home/repos/OhShotAITux)
- Use `TMPDIR=/data/data/com.termux/files/usr/tmp` for any temp work.
- Shebangs are Termux: `#!/data/data/com.termux/files/usr/bin/env python3`. Never `/usr/bin/env`.
- Install target is `$PREFIX/bin` (`make install`); no sudo, no FHS paths.

## Invariants

- **Stdlib only.** No `pip install`. `urllib` + `json` + SSE parsing is the whole stack. `cowsay` is a soft dep for the bubble only (embedded ASCII fallback when absent — never hard-fail).
- **Keyless by default.** Anonymous gateway access works only for free models (`:free` suffix or `isFree: true`). Zero pricing alone is NOT enough (some paid ids price prompt at 0 but still 401 keyless). `KILO_API_KEY` is optional opt-in.
- **Never hardcode a free model.** Free availability churns. Auto-pick follows the gateway `/models` catalog order / `preferredIndex`; fall through remaining free models on empty/failed replies, then the offline hint. `--list-models` is the live source of truth.
- **One-shot means one-shot.** No REPL, no sessions, no shell execution. Print the answer once (cowsay bubble on stdout); thinking line only on a tty and always cleared before printing. Never stream tokens over a printed bubble.
- **Tokens:** `max_tokens` is 1000 (reasoning models burn tokens thinking; 120/300 produced empty replies). Input capped at `MAX_INPUT_CHARS`. Keep caps.
- **`make check` is the gate**: py_compile + full test suite incl. live-gateway smoke (skips cleanly offline). It must stay fast and green.
- Prompts are sent to the gateway model. Never log/store them. `--offline` sends nothing.

## Commands

```bash
make check
make install                      # -> $PREFIX/bin/ohaitux
python3 ohaitux.py "Hi!"
echo "explain this" | python3 ohaitux.py
python3 ohaitux.py --list-models
```

## Tasks

- New flag/mode: keep one-shot semantics; add checks in `tests/test_ohmytux.py` style (tests/test_ohaitux.py).
- Model picking change: `is_free_model` / `pick_free_model` / `model_candidates` are pure — test them with fake catalogs first.
- Gateway change: base URL is `https://ai-gateway.kilo.ai/api/v1` (OpenAI-compatible `/models`, `/chat/completions`, SSE `data:` chunks). Verify against live docs before changing; free = `:free` or `isFree`, 200 req/h/IP anonymous.
