# Research run 2026-12, addition: pelosi_autopilot

These portfolios are outputs of an experiment's fixed rules. They are not advice.

Run date: 2026-12-20. First version of `targets/pelosi_autopilot.json`, the half of the
`pelosi` sleeve that copies the holdings Autopilot publishes for its Pelosi Tracker+.

| Source | Date | What it gives |
| --- | --- | --- |
| [Pelosi Tracker+ page](https://start.joinautopilot.com/strategies/pelosi-tracker-8735) | 2026-12-19 | 13 holdings. PANW 17.6%, AVGO 12.7%, CRWD 10.6%. The other 10 are not named and total 59.1%. |
| [How to track Congress stock trades](https://start.joinautopilot.com/journal/how-to-track-congress-stock-trades) | 2026-10-13 | All 13 names: GOOGL, AMZN, AAPL, MSFT, NVDA, AVGO, PANW, CRWD, INTC, UBER, BE, VST, TEM. |

Result: the three named holdings at their published weights; the other 10 at 5.91% each.

Checks: 13 names in the full list equals the 13 holdings on the page; all three named
holdings are in the full list; the full list is 67 days older than the page (limit 120).

Data gap: the full list is two months old. If Autopilot swapped one of its 10 unnamed
holdings since October 13, this file does not show it. Both pages were read through a
summarizing page reader.
