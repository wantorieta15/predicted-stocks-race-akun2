#!/usr/bin/env python3
"""Harbor Inverse Hedge — live paper-trading bot for predicted.gg.

Strategy (the bearish leg of a two-account hedge; the sibling account
runs the opposite, long-beta book):

    long  SQQQ  $35,000   (-3x Nasdaq-100 inverse leveraged ETF)
    long  SPXS  $25,000   (-3x S&P 500 inverse leveraged ETF)
    short SPY   $20,000   (plain -1x index short, sold to open)

The inverse ETFs cannot be shorted on predicted.gg but can be bought,
which is exactly what this book wants: every dollar in SQQQ/SPXS is
roughly three dollars of short index exposure, so the effective
short delta is about $35k*3 + $25k*3 + $20k = $200k against a $100k
paper account (buying power $200k). Stock fees on the venue are
~zero, so the cost of the position is mostly leveraged-ETF decay,
not commissions — see strategy.md.

Entries are split into 12 tranches (one tranche = 1/12 of each leg,
three tagged market orders) spread over the first part of the NYSE
regular session. Every order carries a client tag
``mf1.<commit8>.<n>`` so the bounty grader can attribute fills.

Risk controls, checked by polling account equity:

  * stop-loss:        flatten everything if equity falls 1.8% or
                      more from the $100,000 start (<= $98,200);
  * trailing profit:  once equity has reached $101,500, flatten if
                      it retraces 0.5% from its peak;
  * time flatten:     close everything at 20:50 UTC, ten minutes
                      before the 21:00 UTC NYSE close, so nothing
                      is held overnight into leveraged-ETF decay.

Orders are only ever sent inside the regular session
14:30-21:00 UTC. The API key comes from the CT_API_KEY environment
variable and the commit tag from RACE_COMMIT8; nothing secret is
hardcoded or logged.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, time as dtime, timezone

API_BASE = os.environ.get("PREDICTED_API_BASE", "https://api.predicted.gg").rstrip("/")

START_EQUITY = 100_000.0
STOP_LOSS_EQUITY = START_EQUITY * (1 - 0.018)      # $98,200
TRAILING_ARM_EQUITY = 101_500.0
TRAILING_DRAWDOWN = 0.005                          # 0.5% off the peak

SESSION_OPEN = dtime(14, 30)   # UTC, NYSE regular session
SESSION_CLOSE = dtime(21, 0)   # UTC
ENTRY_CUTOFF = dtime(20, 30)   # no fresh tranches after this
FLATTEN_AT = dtime(20, 50)     # close everything, 10 min pre-close

TRANCHES = 12
TRANCHE_INTERVAL_SECONDS = 150     # 12 tranches over ~30 minutes
POLL_SECONDS = 15

# (symbol, side, total notional USD). Short SPY is a plain "sell"
# that opens a short position; it is covered later with a "buy".
LEGS = (
    ("SQQQ", "buy", 35_000.0),
    ("SPXS", "buy", 25_000.0),
    ("SPY", "sell", 20_000.0),
)


def log(message: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{stamp}] {message}", flush=True)


class PredictedClient:
    """Minimal stdlib-only client for the predicted.gg paper API."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def _request(self, method: str, path: str, payload: dict | None = None):
        body = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(
            f"{API_BASE}{path}",
            data=body,
            method=method,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "X-API-Key": self._api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"{method} {path} -> HTTP {error.code}: {detail}") from error
        return json.loads(raw) if raw.strip() else {}

    def account(self) -> dict:
        return self._request("GET", "/v1/account")

    def positions(self) -> list[dict]:
        data = self._request("GET", "/v1/positions")
        if isinstance(data, dict):
            return data.get("positions", []) or []
        return data or []

    def last_price(self, symbol: str) -> float:
        data = self._request("GET", f"/v1/quotes/{symbol}")
        if isinstance(data, dict) and isinstance(data.get("quote"), dict):
            data = data["quote"]
        for field in ("last", "last_price", "price", "close", "ask", "bid"):
            value = data.get(field) if isinstance(data, dict) else None
            if value is not None and float(value) > 0:
                return float(value)
        raise RuntimeError(f"no usable price for {symbol} in quote response")

    def market_order(self, symbol: str, side: str, qty: int, tag: str) -> dict:
        return self._request(
            "POST",
            "/v1/orders",
            {
                "symbol": symbol,
                "side": side,
                "type": "market",
                "qty": qty,
                "time_in_force": "day",
                "client_order_id": tag,
            },
        )


def equity_of(account: dict) -> float | None:
    for field in ("equity", "portfolio_value", "account_value", "balance"):
        value = account.get(field)
        if value is not None:
            return float(value)
    return None


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def in_regular_session(moment: datetime) -> bool:
    return SESSION_OPEN <= moment.timetz().replace(tzinfo=None) < SESSION_CLOSE


class HarborInverseHedge:
    def __init__(self, client: PredictedClient, commit8: str) -> None:
        self.client = client
        self.commit8 = commit8
        self.order_counter = 0
        self.tranches_sent = 0
        self.peak_equity = START_EQUITY
        self.trailing_armed = False
        self.flattened = False
        # Signed share counts we believe we hold, as a fallback if the
        # positions endpoint is unavailable at flatten time.
        self.tracked: dict[str, int] = {}

    def next_tag(self) -> str:
        self.order_counter += 1
        return f"mf1.{self.commit8}.{self.order_counter}"

    def send_tranche(self) -> None:
        """Send one tranche: 1/12 of every leg, each order tagged."""
        for symbol, side, notional in LEGS:
            tranche_notional = notional / TRANCHES
            price = self.client.last_price(symbol)
            qty = int(tranche_notional // price)
            if qty <= 0:
                log(f"skip {symbol}: tranche ${tranche_notional:,.0f} < 1 share @ {price}")
                continue
            tag = self.next_tag()
            result = self.client.market_order(symbol, side, qty, tag)
            signed = qty if side == "buy" else -qty
            self.tracked[symbol] = self.tracked.get(symbol, 0) + signed
            log(
                f"tranche {self.tranches_sent + 1}/{TRANCHES} {side} {qty} {symbol} "
                f"(~${qty * price:,.0f}) tag={tag} -> {result.get('status', 'sent')}"
            )
        self.tranches_sent += 1

    def flatten(self, reason: str) -> None:
        """Close every open position; shorts are covered with buys."""
        if self.flattened:
            return
        log(f"flattening ({reason})")
        holdings: dict[str, int] = {}
        try:
            for position in self.client.positions():
                symbol = str(position.get("symbol", "")).upper()
                qty = int(float(position.get("qty", 0)))
                if symbol and qty != 0:
                    holdings[symbol] = qty
        except Exception as error:  # fall back to our own fill tracking
            log(f"positions lookup failed ({error}); using tracked quantities")
        if not holdings:
            holdings = {s: q for s, q in self.tracked.items() if q != 0}

        for symbol, qty in sorted(holdings.items()):
            side = "sell" if qty > 0 else "buy"   # buy covers the SPY short
            tag = self.next_tag()
            result = self.client.market_order(symbol, side, abs(qty), tag)
            log(f"close {side} {abs(qty)} {symbol} tag={tag} -> {result.get('status', 'sent')}")
            self.tracked[symbol] = 0
        self.flattened = True

    def risk_check(self, equity: float) -> str | None:
        """Return a flatten reason if a risk rule has triggered."""
        self.peak_equity = max(self.peak_equity, equity)
        if equity >= TRAILING_ARM_EQUITY:
            self.trailing_armed = True
        if equity <= STOP_LOSS_EQUITY:
            return f"stop-loss: equity ${equity:,.2f} <= ${STOP_LOSS_EQUITY:,.2f}"
        if self.trailing_armed and equity <= self.peak_equity * (1 - TRAILING_DRAWDOWN):
            return (
                f"trailing take-profit: equity ${equity:,.2f} retraced 0.5% "
                f"from peak ${self.peak_equity:,.2f}"
            )
        return None

    def run(self) -> int:
        log(
            "Harbor Inverse Hedge starting: long SQQQ $35k + SPXS $25k, "
            f"short SPY $20k, {TRANCHES} tranches, tag mf1.{self.commit8}.<n>"
        )
        next_tranche_at = 0.0
        while True:
            moment = now_utc()
            clock = moment.timetz().replace(tzinfo=None)

            if clock >= FLATTEN_AT:
                if in_regular_session(moment):
                    self.flatten("20:50 UTC time flatten")
                log("session over; bot exiting")
                return 0

            if not in_regular_session(moment):
                log(f"outside regular session ({clock:%H:%M} UTC); waiting")
                time.sleep(60)
                continue

            try:
                equity = equity_of(self.client.account())
            except Exception as error:
                log(f"account poll failed: {error}")
                equity = None

            if equity is not None:
                log(
                    f"equity ${equity:,.2f} peak ${self.peak_equity:,.2f} "
                    f"tranches {self.tranches_sent}/{TRANCHES}"
                )
                reason = self.risk_check(equity)
                if reason:
                    self.flatten(reason)
                    return 0

            if (
                self.tranches_sent < TRANCHES
                and clock < ENTRY_CUTOFF
                and time.monotonic() >= next_tranche_at
            ):
                try:
                    self.send_tranche()
                except Exception as error:
                    log(f"tranche failed, will retry next poll: {error}")
                next_tranche_at = time.monotonic() + TRANCHE_INTERVAL_SECONDS

            time.sleep(POLL_SECONDS)


def main() -> int:
    api_key = os.environ.get("CT_API_KEY", "").strip()
    if not api_key:
        print("error: CT_API_KEY environment variable is not set", file=sys.stderr)
        return 2
    commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if len(commit8) != 8 or any(c not in "0123456789abcdef" for c in commit8):
        print("error: RACE_COMMIT8 must be the 8-char commit prefix", file=sys.stderr)
        return 2
    # Entry cutoff: never open new tranches after 20:30 UTC (30 min before
    # the 21:00 UTC close) so every fill has time to settle in-window.
    now = datetime.now(timezone.utc)
    if (now.hour, now.minute) >= (20, 30) and now.hour < 23:
        print("error: past 20:30 UTC entry cutoff; not opening new tranches", file=sys.stderr)
        return 2
    return HarborInverseHedge(PredictedClient(api_key), commit8).run()


if __name__ == "__main__":
    sys.exit(main())
