# Contributing to OneShotAITux

Thanks for wanting to improve OneShotAITux! A few ground rules before you code.

## Ground rules

1. **Standard library only.** No new dependencies, ever. `cowsay` is a
   soft, optional dep for the bubble (embedded ASCII fallback required).
2. **Keyless by default.** Anonymous Kilo gateway access must keep working
   for free models (`:free` suffix or `isFree`). Never hardcode a specific
   free model id — availability churns; auto-pick from the live catalog.
3. **One-shot means one-shot.** No REPL, no sessions, no shell execution.
   One prompt in, one answer out, printed once.
4. **Match the existing layout**: `ohaitux.py` (gateway + bubble),
   `tests/test_ohaitux.py`. Pure helpers (`is_free_model`,
   `pick_free_model`, `model_candidates`, `cowsay_tux` fallback) stay
   pure and testable headlessly.
5. **Tux stays friendly.** This is the answering sibling of OhMyTux —
   helpful, concise, never roasty.

## Getting started

1. Clone and run: `python3 ohaitux.py "Hi!"`, `python3 ohaitux.py --help`.
2. Run the tests: `make check` — compile, unit tests, pipe behavior, and
   a live-gateway smoke (skips cleanly offline). All must pass.
3. Optional install: `make install` (-> `$PREFIX/bin`).

## Pull requests

- One feature/fix per PR; keep the diff focused.
- Model-picking changes need fake-catalog tests first.
- Commit style: short imperative subject (`fix: ...`, `feat: ...`).

## Reporting issues

Open an issue with your command line, `python3 --version`, Termux vs Linux,
and whether `--offline` reproduces it. Never paste secrets.
