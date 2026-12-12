# Security policy

<!-- Project: Mark44928/OneShotAITux -->
OneShotAITux sends your one-shot prompt to a Kilo gateway free model (chosen by auto-pick) unless you pass `--offline`. It stores nothing locally and needs no credentials; `KILO_API_KEY` is optional and only sent to the gateway over HTTPS.

Privacy notes:
- Do not submit secrets, tokens, private logs, or personal data unless you use `--offline`.
- Anonymous free-model requests are rate-limited by IP (200/hour) and may be logged by upstream providers that train on prompts. Prefer `--offline` for anything sensitive.

To report a vulnerability (e.g., credential leakage, unsafe handling of piped input):

1. Preferred: open a [GitHub Security Advisory](https://github.com/Mark44928/OneShotAITux/security/advisories/new) on this repository (private disclosure).
2. Or email the maintainer at the address listed on the owner profile.

Include: platform + version, steps to reproduce, and impact if you can. We will acknowledge and fix — usually quickly for a solo-maintained hobby project.

Do not disclose publicly until a fix is available.
