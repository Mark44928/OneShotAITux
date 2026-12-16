# Security policy

<!-- Project: Mark44928/OneShotAITux -->
OneShotAITux sends your one-shot prompt to a Kilo gateway free model (chosen by auto-pick). It stores nothing locally by default and needs no credentials; `KILO_API_KEY` is optional and only sent to the gateway over HTTPS. If you opt in with `--save` or `ONESHOT_HISTORY=1`, answers (never prompts) are appended to `~/.local/state/ohait/history.jsonl` (override with `OHAIT_HISTORY_FILE`): mode 0600, trimmed to the last 20 entries, delete with `--history-clear`.

Privacy notes:
- Do not submit secrets, tokens, private logs, or personal data. If the gateway is unreachable, the answer is skipped and Tux says so.
- Anonymous free-model requests are rate-limited by IP (200/hour) and may be logged by upstream providers that train on prompts.

To report a vulnerability (e.g., credential leakage, unsafe handling of piped input):

1. Preferred: open a [GitHub Security Advisory](https://github.com/Mark44928/OneShotAITux/security/advisories/new) on this repository (private disclosure).
2. Or email the maintainer at the address listed on the owner profile.

Include: platform + version, steps to reproduce, and impact if you can. We will acknowledge and fix — usually quickly for a solo-maintained hobby project.

Do not disclose publicly until a fix is available.
