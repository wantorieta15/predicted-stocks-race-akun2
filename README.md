# Harbor Inverse Hedge — predicted-stocks-race-01

[![make.fun · predicted-stocks-race-01](https://make.fun/badge/predicted-stocks-race-01.svg)](https://make.fun/bounty/predicted-stocks-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-race-01)
[![rank](https://make.fun/badge/predicted-stocks-race-01/wantorieta15/predicted-stocks-race-akun2/rank.svg)](https://make.fun/bounty/predicted-stocks-race-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-race-01)
[![reward](https://make.fun/badge/predicted-stocks-race-01/wantorieta15/predicted-stocks-race-akun2/reward.svg)](https://make.fun/bounty/predicted-stocks-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-race-01)

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Make Fun bounty](https://img.shields.io/badge/make.fun-predicted--stocks--race--01-orange.svg)](https://make.fun/c/predicted-stocks-race-01)

A live paper-trading bot for the Make Fun bounty
**predicted-stocks-race-01** ("Race a live US equities bot on
predicted.gg"). It races a fresh predicted.gg paper account
($100,000 balance, $200,000 buying power, ~zero stock fees) through
one NYSE regular session, 14:30–21:00 UTC, and is scored on MPPM
(gamma = 10, 252 trading days/year) — a risk-adjusted score that
punishes drawdowns hard, which shapes every choice below.

## Strategy: the bearish leg of a two-account hedge

This account deliberately runs **opposite** to its sibling account.
Where the sibling is long beta, Harbor Inverse Hedge is short the
market through three legs:

| Leg  | Side  | Notional | Effective short delta |
|------|-------|----------|-----------------------|
| SQQQ | long  | $35,000  | ≈ $105,000 (−3× Nasdaq-100) |
| SPXS | long  | $25,000  | ≈ $75,000 (−3× S&P 500) |
| SPY  | short | $20,000  | $20,000 (−1× S&P 500) |

Total effective short exposure is roughly **$200,000 on a $100,000
account**. SQQQ and SPXS cannot be shorted on predicted.gg, but they
can be bought — and buying an inverse leveraged ETF is exactly the
short exposure this book wants, with the leverage built in. SPY is
shortable directly and adds a clean, decay-free −1× leg.

Entries are split into **12 tranches** (each tranche = 1/12 of every
leg, three tagged market orders, 36 orders total) spread over the
first ~30 minutes of the session. Tranching averages the entry price
across the volatile open instead of betting the whole book on one
print, and comfortably clears the bounty's minimum of 10 in-window
stock fills. Every order is tagged `mf1.<commit8>.<n>` (100% of
orders, above the 80% requirement) and every fill is an in-class
stock/ETF fill, so `out_of_class_fills == 0`.

## Risk controls

MPPM with gamma = 10 is brutally concave: a −2% day costs far more
score than a +2% day earns. The bot therefore protects the downside
first and lets the upside run only while it is working:

- **Stop-loss** — flatten everything if equity falls ≥ 1.8% from
  $100,000 (≤ $98,200). With ~2× effective short delta, that is
  roughly a +0.9% index rally against the position.
- **Trailing take-profit** — once equity reaches $101,500, flatten
  if it retraces 0.5% from its peak, locking in most of a good day.
- **Time flatten** — close everything at 20:50 UTC, ten minutes
  before the close. Nothing is held overnight.

## Why not hold overnight: leveraged-ETF decay

SQQQ and SPXS reset their −3× leverage **daily**. In a choppy,
sideways market that daily reset bleeds value (volatility decay /
beta slippage): the index can end a week flat while a −3× inverse
fund ends it down several percent. The decay is a real, compounding
cost of carrying these instruments, which is why this bot is a
single-session trade with a hard 20:50 UTC flatten rather than a
multi-day hold. The short SPY leg has no such decay, which is one
reason it is in the book despite its smaller delta per dollar.

## Running it

```bash
# Sandbox/grader entrypoint: copies the bound PREDICTED.json receipt
# into $MAKEFUN_OUTPUT_DIR (or /output).
python3 main.py

# Live bot (regular session only, 14:30–21:00 UTC).
CT_API_KEY=<predicted.gg key> RACE_COMMIT8=<8-char commit prefix> \
    python3 bot.py
```

`bot.py` is standard-library only and talks to
`https://api.predicted.gg`. The API key is read from the
`CT_API_KEY` environment variable and is never hardcoded or logged.
Market orders are only sent inside the regular session; outside it
the bot waits. Short SPY is opened with a `sell` and covered at
flatten time with a `buy` of the exact open quantity.

## Risks

- **Direction risk.** This is a leveraged short book. A strong
  green day (e.g. a dovish Fed surprise) hits it at roughly 2× the
  index move until the stop-loss fires; the stop caps the planned
  loss near −1.8%, but gaps and fast markets can fill through it.
- **Decay risk.** Even a flat-to-slightly-down tape can lose money
  through intraday leveraged-ETF path decay if the session whipsaws.
- **Hedge intent.** Run alone this book is a directional bet. It is
  designed as one half of a pair: the sibling account runs the
  opposite long-beta book, so across both accounts the directional
  exposure largely cancels and the pair is closer to market-neutral,
  while each account still races on its own MPPM score.
- **Paper only.** predicted.gg here is paper trading; no real funds
  are deposited or risked.

See [strategy.md](strategy.md) for the scoring math and sizing
rationale. Licensed under [MIT](LICENSE).
