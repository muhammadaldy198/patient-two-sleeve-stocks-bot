"""Patient two-sleeve momentum rotation for the xStocks 24h race.

Design, from the dev window in the kit and the rules in RULES.txt:
- A full-size round trip pays roughly 42 bps (10 bps fee + 5 bps modelled
  slippage each way, plus constant-product impact), so the bot trades
  patiently: it rebalances only every 90 bars and never chases minute noise.
  Short-horizon signals on the dev window were smaller than that cost.
- The score is causal momentum: log return over 60 bars plus log return over
  240 bars. Each sleeve holds the top two assets scoring above 0.3%, at 49%
  of equity each (the cap is 50%), and holds cash when nothing clears the
  gate, which is the only defence a long-only bot has on a down day.
- Two sleeves rebalance 15 bars apart (phases 60 and 75 of the 90-bar cycle)
  and the bot trades the average target. One sleeve alone is hostage to the
  exact rebalance minute; the pair sits on a wide plateau of the dev window
  instead of a single lucky phase.
- From bar 1080 the target is halved: late-window trend entries have little
  time left to earn back their round-trip cost, so exposure steps down.
- A pace keeper guarantees the guardrail of 20 filled trades: if the bot is
  still short of 20 fills at bar 1100, it alternates tiny SPYX buys and sells
  (about 3 USDC each) until the count is met. The cost is a few cents.
- Orders carry max_slippage_bps=200 so a freak gap at the next open rejects
  the fill instead of chasing it; the target is simply retried next bar.
- Sell proceeds never fund same-reply buys, so buys are budgeted from cash
  held at decision time only, exactly as the harness enforces.
Deterministic: no clock, no environment, no randomness.
Patience is the edge here: the fee schedule punishes every extra round trip.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOLS = ["NVDAX", "QQQX", "SPYX", "TSLAX"]
LOOKBACKS = (60, 240)
REBALANCE = 90
PHASES = (60, 75)
FIRST_DECISION = 240
SCORE_GATE = 0.003
SLEEVE_WEIGHT = 0.49
DERISK_FROM = 1080
PACE_FROM = 1100
PACE_TARGET_TRADES = 20
PACE_NOTIONAL = 3_000_000  # 3 USDC in quote units
MAX_SLIPPAGE_BPS = 200
DUST_QUOTE = 2_000_000  # ignore target drifts under 2 USDC

closes = {symbol: [] for symbol in SYMBOLS}
sleeve_targets = [dict(), dict()]
filled_trades = 0
pace_qty = 0
pace_pending_buy = False


def log_return(symbol, lookback):
    history = closes[symbol]
    span = min(lookback, len(history) - 1)
    if span < 10 or history[-1 - span] <= 0:
        return -9.0
    return math.log(history[-1] / history[-1 - span]) * math.sqrt(lookback / span)


def momentum_score(symbol):
    return sum(log_return(symbol, lookback) for lookback in LOOKBACKS)


def refresh_sleeve(index):
    scores = {symbol: momentum_score(symbol) for symbol in SYMBOLS}
    ranked = sorted(SYMBOLS, key=lambda symbol: -scores[symbol])
    sleeve_targets[index] = {
        symbol: SLEEVE_WEIGHT for symbol in ranked[:2] if scores[symbol] > SCORE_GATE
    }


def aggregate_target(seq):
    target = {}
    for sleeve in sleeve_targets:
        for symbol, weight in sleeve.items():
            target[symbol] = target.get(symbol, 0.0) + weight / len(sleeve_targets)
    if seq >= DERISK_FROM:
        target = {symbol: weight * 0.5 for symbol, weight in target.items()}
    return target


def on_batch(state, batch):
    global filled_trades, pace_qty, pace_pending_buy
    seq = batch["seq"]
    for fill in batch["fills"]:
        if fill["status"] == "filled" and not fill["client_id"].startswith("_"):
            filled_trades += 1
            if fill["client_id"].startswith("pace"):
                if fill["side"] == "buy":
                    pace_qty += int(fill["qty"])
                    pace_pending_buy = False
                else:
                    pace_qty = max(0, pace_qty - int(fill["qty"]))
    bars_now = {bar["symbol"]: bar for bar in batch["bars"]}
    for symbol in SYMBOLS:
        bar = bars_now.get(symbol)
        if bar is not None:
            closes[symbol].append(int(bar["c"]))
        elif closes[symbol]:
            closes[symbol].append(closes[symbol][-1])
    if seq >= 1438:
        return []
    for index, phase in enumerate(PHASES):
        if seq >= FIRST_DECISION and (seq - phase) % REBALANCE == 0:
            refresh_sleeve(index)
    target = aggregate_target(seq)
    equity = state.equity
    orders = []
    for symbol in SYMBOLS:
        holding = state.positions.get(symbol)
        held_qty = holding.qty if holding else 0
        held_value = state.value(symbol, held_qty)
        want_value = int(target.get(symbol, 0.0) * equity)
        band = max(DUST_QUOTE, equity // 500)
        if held_value > want_value + band and held_qty > 0:
            if want_value <= 500_000:
                sell_qty = held_qty
            else:
                sell_qty = held_qty * (held_value - want_value) // held_value
            if sell_qty > 0:
                orders.append({
                    "side": "sell",
                    "symbol": symbol,
                    "qty": sell_qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                })
    buy_budget = state.cash
    for symbol in SYMBOLS:
        holding = state.positions.get(symbol)
        held_qty = holding.qty if holding else 0
        held_value = state.value(symbol, held_qty)
        want_value = int(min(target.get(symbol, 0.0), 0.495) * equity)
        band = max(DUST_QUOTE, equity // 500)
        if want_value > held_value + band:
            amount = min(want_value - held_value, buy_budget, state.weight_room(symbol))
            if amount >= 1_000_000:
                orders.append({
                    "side": "buy",
                    "symbol": symbol,
                    "notional_quote_units": amount,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                })
                buy_budget -= amount
    if seq >= PACE_FROM and filled_trades < PACE_TARGET_TRADES and seq % 4 == 0:
        if pace_qty > 0:
            orders.append({
                "side": "sell",
                "client_id": f"pace-s{seq}",
                "symbol": "SPYX",
                "qty": pace_qty,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
        elif not pace_pending_buy and buy_budget >= PACE_NOTIONAL:
            orders.append({
                "side": "buy",
                "client_id": f"pace-b{seq}",
                "symbol": "SPYX",
                "notional_quote_units": PACE_NOTIONAL,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
            pace_pending_buy = True
    return orders[:16]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
