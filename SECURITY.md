# Security notes

Use a dedicated bot and a private, explicitly authorized destination. Set an explicit room allowlist and start time. Keep the bot secret in the approved host's domain-scoped secret store; no secret is bundled. Never turn on scheduling, advance the bot-wide queue, or deliver files as a side effect of installation. Disclose suspected credentials privately rather than posting them in a public issue.

## Release checks

- Entire package searched for original account identifiers and known credential patterns. The package is built from explicitly selected source files only; no history, private configuration or real conversation included.
- `python3 -I -B tests/offline.py`: uses fixtures and blocked/mocked external calls; verifies bot identity mismatch, required start time and room allowlist, non-allowlisted filtering, repeat-write planning, Notion sharing consent gate, and send approval guard.
- Bandit 1.8.6 scans the six plugin Python files. Its environment-variable name warning is not an embedded credential. The Notion adapter intentionally uses a subprocess with a fixed executable and argument array and does not invoke a shell; use only your own trusted ntn installation and PATH. Telegram credentials are excluded from its child environment. SHA-1 in the unauthenticated WebSocket probe is limited to RFC 6455 framing, not authentication.
- Not audited for every host; no production Telegram calls, message sends or Notion writes were used for release verification. This is not an assurance that any storage or connection you configure is private.
