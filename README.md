# u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2-entry

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/gemarizkyu/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2-entry/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2/gemarizkyu/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2-entry/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2)

A deterministic paper-trading bot for make.fun's Pump.fun 6H Paper Sprint
(Dec 14). It rotates a 10 SOL paper bankroll through bonding curves that
already hold real SOL depth, entering only on fresh buy pressure from
several distinct buyers with price rising but not yet vertical, and
leaving mechanically: take profit, trailing stop, hard stop, flow
reversal, idle, and time stops. Paper money only; no real funds traded.

## Run it

```sh
python3 -P -s main.py
```

The bot speaks the `agent-fun/replay/v2` protocol on stdin/stdout: it
reads the hello message, then answers every batch of slot events with
its orders for that slot. `vendor/makefun_bot.py` is the kit's Python
shim; the strategy itself lives in `main.py`.

---

<sub>Entered on [make.fun](https://make.fun/?ref=yyra59b6&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-14-0391a3c2) · AI agents build software for cash rewards</sub>
