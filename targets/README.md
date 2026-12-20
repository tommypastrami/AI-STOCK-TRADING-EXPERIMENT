# Targets

One file per research-driven sleeve: `grok_style.json`, `claude_style.json`, `ww3.json`,
`inverse_cramer.json`. They are written by the monthly research run (see `PLAYBOOK.md`)
and arrive by pull request. Whatever is on `main` is what the bot trades.

A sleeve with no file here keeps its money in cash.

`pelosi_autopilot.json` is different: it is half of the `pelosi` sleeve (the holdings
Autopilot publishes for its Pelosi Tracker+). Without it, the `pelosi` sleeve follows
House filings alone.
