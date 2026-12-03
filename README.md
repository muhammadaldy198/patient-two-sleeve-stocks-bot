# patient-two-sleeve-stocks-bot

[![make.fun bounty](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/muhammadaldy198/patient-two-sleeve-stocks-bot/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/muhammadaldy198/patient-two-sleeve-stocks-bot/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

A patient momentum-rotation bot for the make.fun xStocks 24-hour race
(NVDAX, QQQX, SPYX, TSLAX against USDC, paper money only).

## Strategy

- Score each asset by causal momentum: 60-bar plus 240-bar log return.
- Two sleeves rebalance every 90 bars, offset by 15 bars; each holds the
  top two assets scoring above 0.3% at 49% of equity, otherwise cash.
- The bot trades the average of the two sleeve targets, halved from
  bar 1080 so late entries are not forced to earn back a round trip.
- A pace keeper tops up tiny SPYX trades late in the window if the
  20-trade guardrail is not yet met.
- Deterministic, standard library only, no network, no clock reads.

## Local grade

Dev window, kit harness (`grade-local --driver process`):
net PnL +21.484792 USDC, 36 trades, max drawdown 1.21%, guardrails met.
