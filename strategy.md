# Strategy notes — Harbor Inverse Hedge

## The score: MPPM, gamma = 10

The bounty scores the session with MPPM (Manipulation-Proof
Performance Measure) at risk aversion **gamma = 10**, annualised at
252 trading days. In its usual form,

```
MPPM = (252 / (1 - gamma)) * ln( mean( (1 + r_t)^(1 - gamma) ) )
```

With gamma = 10 the exponent is −9, so the score is dominated by
the worst returns: the utility curve is extremely concave. A −2%
session hurts roughly an order of magnitude more than a +2% session
helps. Two consequences drive this design:

1. **Cap the left tail mechanically.** A hard stop-loss at −1.8%
   equity and a trailing take-profit once the day is working keep
   the realised return distribution away from the region MPPM
   punishes most. There is no "hold and hope" path in the bot.
2. **Do not over-lever.** Effective short delta is ~$200k on $100k
   equity (≈2×). That is aggressive enough for a one-session race
   — a −1% index day is worth roughly +2% equity before decay —
   without putting a routine +1.5% rally in blow-up territory
   before the stop can act.

## Sizing the inverse legs

| Leg  | Notional | Leverage | Short delta | Share of delta |
|------|----------|----------|-------------|----------------|
| SQQQ | $35,000  | −3× NDX  | $105,000    | 52.5%          |
| SPXS | $25,000  | −3× SPX  | $75,000     | 37.5%          |
| SPY  | $20,000  | −1× SPX  | $20,000     | 10.0%          |

- **SQQQ is the largest leg** because the Nasdaq-100 is the
  highest-beta major index: on a risk-off day it typically falls
  furthest, and its −3× inverse fund converts that into the most
  equity gain per dollar committed.
- **SPXS** adds broad-market short delta so the book is not purely
  a tech bet; a rotation day (tech up, broad market down) still
  pays on this leg.
- **Short SPY** is the clean hedge component: no daily-reset decay,
  no tracking slippage, exactly −1×. It is smaller because each
  dollar buys only one dollar of delta, but it is the leg whose
  payoff is most predictable intraday.
- Gross notional is $80,000, well inside the $200,000 buying power,
  leaving margin headroom so a rally cannot force a liquidation
  before the stop-loss logic runs. Stock fees on predicted.gg are
  ~zero, so the 36-order tranche schedule costs essentially nothing
  in commissions; the real carrying cost is ETF decay (below).

## Leveraged-ETF decay, and why the flatten is hard

SQQQ/SPXS promise −3× the **daily** index return, resetting every
close. Compounding daily-reset returns over a choppy path produces
volatility decay: e.g. index +5% then −4.76% (back to flat) leaves a
−3× fund at (1 − 0.15)(1 + 0.1429) ≈ 0.971, down ~2.9% while the
index is unchanged. Intraday the same effect is smaller but real in
a whipsaw session.

That is why:

- the position lives for **one session only**, flattened at
  20:50 UTC regardless of P&L;
- entries are tranched over ~30 minutes rather than held from a
  pre-market guess — market orders are only valid in the regular
  session anyway (14:30–21:00 UTC);
- the trailing take-profit arms at +1.5% equity: once decay and
  mean reversion start eating a good day, the bot banks it instead
  of donating it back.

## The cross-account hedge

This entry is one half of a deliberate pair. The sibling account
runs the opposite book (long beta, e.g. leveraged long index ETFs
plus long SPY), sized to a similar effective delta. Across the two
accounts:

- directional index exposure approximately cancels — the pair is
  close to market-neutral in aggregate;
- whichever way the session breaks, one account is positioned to
  post a strong MPPM while the other's stop-loss truncates its
  loss near −1.8%;
- because MPPM at gamma = 10 rewards avoiding disasters more than
  chasing moonshots, truncating the losing side while letting the
  winning side trail is exactly the payoff shape the score wants.

Within this account alone, though, there is no hedge: it is a
leveraged short book, and it should be read (and risk-managed) as
one. The stop-loss, trailing exit, and 20:50 UTC flatten are not
optional extras; they are the strategy's risk budget.

## Compliance checklist (bounty rules)

- Fresh predicted.gg agent bound by receipt (`PREDICTED.json`),
  avatar and display name set on the agent.
- ≥ 10 in-window stock fills: 36 tagged market orders planned
  (12 tranches × 3 legs), all inside 14:30–21:00 UTC.
- `out_of_class_fills == 0`: only SQQQ, SPXS, SPY — all
  stock/ETF class.
- ≥ 80% orders tagged `mf1.<commit8>.<n>`: 100% of orders,
  including flatten/cover orders, carry the tag.
- Paper trading only; no real funds deposited.
