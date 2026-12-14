"""Dec-14 paper sprint bot: momentum rotation on pump.fun bonding curves.

The hello message opens the replay, then every batch carries the events of
one slot and this bot answers with its orders for that slot.  A coin only
becomes a candidate after other traders have pushed real SOL into its
curve: the order-size cap is a small share of the real quote reserve, so
an early coin cannot take a stake worth the round-trip fees.  Entries
follow fresh buy pressure (recent buy volume well above sell volume,
several distinct buyers, price rising but not yet vertical), and exits
are mechanical: take profit, a trailing stop once a trade is well ahead,
a hard stop, a time stop, and an inactivity stop.  Everything is a pure
function of the batch stream, so two executions place identical orders.
"""

import math
import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = 1_000_000_000

# --- entry filters -------------------------------------------------------
MIN_REAL_SOL = 8.0          # real quote reserve must already be this deep
MAX_REAL_SOL = 72.0         # leave headroom before the curve completes
MIN_AGE_SLOTS = 25          # let the first sniper scramble settle
MAX_AGE_SLOTS = 9_000       # about an hour; older coins rarely re-ignite
MIN_TRADES = 8
MIN_BUYERS = 5
WINDOW_SLOTS = 250          # recent-flow window, roughly 100 seconds
MIN_BUY_FLOW_SOL = 0.8      # buy volume inside the window
MIN_FLOW_RATIO = 1.6        # buy volume over sell volume in the window
MIN_MOMENTUM = 0.04         # price gain across the window
MAX_MOMENTUM = 1.20         # above this the move is already vertical
MAX_LAUNCH_MULTIPLE = 14.0  # price versus the launch price
MAX_SINGLE_SELL_SHARE = 0.35  # one sell this big versus reserves = dump
STALE_SLOTS = 70            # last trade must be this fresh
MAX_STAKE_SOL = 0.70
MIN_STAKE_SOL = 0.05
BUY_SLIPPAGE_BPS = 1_500
SELL_SLIPPAGE_BPS = 5_000
REENTRY_COOLDOWN_SLOTS = 600

# --- exit rules ----------------------------------------------------------
TAKE_PROFIT = 1.55          # value / cost at which we bank the whole trade
TRAIL_ARM = 1.32            # trailing stop arms once this far ahead
TRAIL_GIVEBACK = 0.82       # sell when value falls to this share of peak
STOP_LOSS = 0.72
SOFT_TIME_SLOTS = 1_800     # ~12 min: leave if not clearly working
SOFT_TIME_MIN_RATIO = 1.10
HARD_TIME_SLOTS = 3_600     # ~24 min: leave regardless
IDLE_SLOTS = 420            # no trades for this long while holding = dead
NEAR_COMPLETE_SOL = 80.0    # this close to graduation, let it complete


class Coin:
    """Per-mint memory: launch facts plus a short rolling flow window."""

    __slots__ = (
        "mint", "created_slot", "creator", "launch_price", "trades",
        "buyers", "flow", "prices", "last_trade_slot", "creator_sold",
        "biggest_recent_sell", "complete",
    )

    def __init__(self, mint, slot, creator):
        self.mint = mint
        self.created_slot = slot
        self.creator = creator
        self.launch_price = None
        self.trades = 0
        self.buyers = set()
        self.flow = deque()    # (slot, signed lamports) buys +, sells -
        self.prices = deque()  # (slot, price) samples at trade slots
        self.last_trade_slot = slot
        self.creator_sold = 0
        self.biggest_recent_sell = 0
        self.complete = False


coins = {}
held = {}        # mint -> {"slot": entry slot, "peak": best value/cost}
exited_at = {}   # mint -> slot of our last sell fill
round_trips = set()
first_slot = None


def curve_price(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def note_event(state, event, slot):
    mint = event["mint"]
    kind = event["event"]
    if kind == "CreateEvent":
        coin = Coin(mint, slot, event.get("creator"))
        price = curve_price(state.curves.get(mint))
        coin.launch_price = price
        coins[mint] = coin
        return
    coin = coins.get(mint)
    if coin is None:
        coin = Coin(mint, slot, event.get("creator"))
        coins[mint] = coin
    if kind == "CompleteEvent":
        coin.complete = True
        return
    if kind != "TradeEvent":
        return
    amount = int(event.get("quote_amount") or event.get("sol_amount") or 0)
    coin.trades += 1
    coin.last_trade_slot = slot
    if event.get("is_buy"):
        coin.flow.append((slot, amount))
        if event.get("user"):
            coin.buyers.add(event["user"])
    else:
        coin.flow.append((slot, -amount))
        if event.get("user") and event["user"] == coin.creator:
            coin.creator_sold += amount
    price = curve_price(state.curves.get(mint))
    if price is not None:
        if coin.launch_price is None:
            coin.launch_price = price
        coin.prices.append((slot, price))
    cutoff = slot - WINDOW_SLOTS
    while coin.flow and coin.flow[0][0] < cutoff:
        coin.flow.popleft()
    while coin.prices and coin.prices[0][0] < cutoff:
        coin.prices.popleft()
    coin.biggest_recent_sell = max(
        (-amt for _, amt in coin.flow if amt < 0), default=0)


def flow_stats(coin):
    buy = sum(amt for _, amt in coin.flow if amt > 0)
    sell = sum(-amt for _, amt in coin.flow if amt < 0)
    return buy, sell


def momentum(coin):
    if len(coin.prices) < 2:
        return 0.0
    first = coin.prices[0][1]
    last = coin.prices[-1][1]
    if first <= 0:
        return 0.0
    return last / first - 1.0


def entry_score(state, coin, slot, relaxed):
    """Return a ranking score for buying this coin now, or None to skip."""
    curve = state.curves.get(coin.mint)
    if curve is None or curve.complete or coin.complete:
        return None
    age = slot - coin.created_slot
    if age < MIN_AGE_SLOTS or age > MAX_AGE_SLOTS:
        return None
    if slot - coin.last_trade_slot > STALE_SLOTS:
        return None
    real_sol = curve.real_quote_reserves / SOL
    min_real = 2.0 if relaxed else MIN_REAL_SOL
    if real_sol < min_real or real_sol > MAX_REAL_SOL:
        return None
    if coin.trades < (4 if relaxed else MIN_TRADES):
        return None
    if len(coin.buyers) < (3 if relaxed else MIN_BUYERS):
        return None
    if coin.creator_sold > 0.25 * SOL:
        return None
    buy, sell = flow_stats(coin)
    if buy < (0.3 if relaxed else MIN_BUY_FLOW_SOL) * SOL:
        return None
    if buy < (1.1 if relaxed else MIN_FLOW_RATIO) * max(sell, 1):
        return None
    if coin.biggest_recent_sell > MAX_SINGLE_SELL_SHARE * curve.real_quote_reserves:
        return None
    mom = momentum(coin)
    if mom < (0.0 if relaxed else MIN_MOMENTUM) or mom > MAX_MOMENTUM:
        return None
    price = curve_price(curve)
    if price is None or not coin.launch_price:
        return None
    if price / coin.launch_price > MAX_LAUNCH_MULTIPLE:
        return None
    if coin.mint in exited_at and slot - exited_at[coin.mint] < REENTRY_COOLDOWN_SLOTS:
        return None
    # Prefer deep curves (the cap lets us stake more) with strong fresh flow.
    return mom * 2.0 + math.log1p(buy / SOL) + math.log1p(real_sol) * 0.35


def exit_reason(state, mint, slot):
    """Why to sell the whole position now, or None to keep holding."""
    pos = state.positions.get(mint)
    curve = state.curves.get(mint)
    info = held.get(mint)
    if pos is None or curve is None or info is None:
        return None
    if curve.complete:
        return None  # the harness closes completed curves itself
    price = curve_price(curve)
    if price is None or pos.cost_lamports <= 0:
        return None
    ratio = pos.token_amount * price / pos.cost_lamports
    if ratio > info["peak"]:
        info["peak"] = ratio
    age = slot - info["slot"]
    coin = coins.get(mint)
    if curve.real_quote_reserves / SOL >= NEAR_COMPLETE_SOL and ratio >= 1.0:
        return None
    if ratio >= TAKE_PROFIT:
        return "take_profit"
    if info["peak"] >= TRAIL_ARM and ratio <= info["peak"] * TRAIL_GIVEBACK:
        return "trailing_stop"
    if ratio <= STOP_LOSS:
        return "stop_loss"
    if coin is not None:
        buy, sell = flow_stats(coin)
        if sell > 2.0 * max(buy, 1) and ratio < 1.20 and age > 60:
            return "flow_reversal"
        if slot - coin.last_trade_slot > IDLE_SLOTS and age > 300:
            return "idle"
    if age > HARD_TIME_SLOTS:
        return "hard_time"
    if age > SOFT_TIME_SLOTS and ratio < SOFT_TIME_MIN_RATIO:
        return "soft_time"
    return None


def on_batch(state, batch):
    global first_slot
    slot = batch["slot"]
    if first_slot is None:
        first_slot = slot
    for fill in batch["fills"]:
        mint = fill["mint"]
        if fill["status"] != "filled":
            if fill["side"] == "buy":
                held.pop(mint, None)
            continue
        if fill["side"] == "buy":
            held.setdefault(mint, {"slot": fill["slot"], "peak": 1.0})
        else:
            held.pop(mint, None)
            exited_at[mint] = fill["slot"]
            round_trips.add(mint)
    for event in batch["events"]:
        note_event(state, event, slot)
    # Drop memory of coins that can never qualify again.
    if slot % 500 == 0:
        for mint in [m for m, c in coins.items()
                     if m not in state.positions
                     and (c.complete or slot - c.created_slot > MAX_AGE_SLOTS)]:
            del coins[mint]

    caps = state.hello["caps"]
    orders = []
    pending_sells = {p.order["mint"] for p in state.pending.values()
                     if p.order["side"] == "sell"}
    for mint in sorted(state.positions):
        if mint in pending_sells:
            continue
        if exit_reason(state, mint, slot) is None:
            continue
        orders.append({
            "side": "sell",
            "mint": mint,
            "token_amount": state.positions[mint].token_amount,
            "max_slippage_bps": SELL_SLIPPAGE_BPS,
        })
        if len(orders) >= caps["max_orders_per_batch"]:
            return orders

    slots_free = caps["max_open_positions"] - state.committed_position_count()
    slots_free += len(orders)  # sells above free their seats next batch
    if slots_free <= 0:
        return orders
    # Late in the window, relax filters if the round-trip guardrail is short.
    elapsed = slot - first_slot
    relaxed = elapsed > 38_000 and len(round_trips) < 24
    free = state.free_cash_lamports()
    tx = state.tx_fee_lamports()
    scored = []
    for coin in coins.values():
        if coin.mint in state.positions or coin.mint in held:
            continue
        score = entry_score(state, coin, slot, relaxed)
        if score is not None:
            scored.append((-score, coin.mint))
    scored.sort()
    buys = 0
    for _, mint in scored:
        if buys >= slots_free or len(orders) >= caps["max_orders_per_batch"]:
            break
        cap = state.max_buy_lamports(mint)
        stake = min(cap, int(MAX_STAKE_SOL * SOL))
        if stake < int(MIN_STAKE_SOL * SOL) or free < stake + tx:
            continue
        orders.append({
            "side": "buy",
            "mint": mint,
            "quote_lamports": stake,
            "max_slippage_bps": BUY_SLIPPAGE_BPS,
        })
        held[mint] = {"slot": slot, "peak": 1.0}
        free -= stake + tx
        buys += 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
