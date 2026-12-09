# ADR-0007: Initial markets and broker shortlist

**Status:** Accepted (2026-12-09, operator delegated the choice)

## Context
UK-based operator, £1,000, 0.5% risk per trade (£5), leverage disabled,
costs must stay well under the £5 risk budget.

## Decision — markets, in order
1. **Tier 1 (Phases 2–11): LSE-listed UCITS ETFs and ETCs.** One universe
   covers four of the brief's asset classes: equity indices (US, UK, Europe,
   world, emerging), sectors, bonds and commodities (gold, broad commodity
   ETCs). No UK stamp duty on ETFs. Traded in GBP (or with GBP lines), so
   little FX cost. Deep liquidity, no single-company earnings shocks, and
   trend-following and momentum research on them is well documented.
2. **Tier 2 (after Tier 1 validates): spot crypto, BTC and ETH only**, with a
   smaller risk budget (e.g. 0.25% per trade) because of 24/7 gaps and
   exchange risk.
3. **Tier 3 (later): US large-cap shares** via fractional shares. No stamp
   duty, but FX conversion fees and earnings-gap risk.
4. **FX: data only, no trading.** In the UK, retail FX trading is mostly done
   through CFDs or spread bets, which are leveraged products. Leverage is
   disabled, so FX prices feed the macro and regime agents (04, 06) but are
   not traded until an unleveraged route is confirmed.

US-listed ETFs (e.g. SPY) have generally not been available to UK retail
investors because of disclosure rules. UK rules in this area are changing,
so this is to be rechecked in Phase 7. Tier 1 uses UCITS equivalents.

## Decision — brokers (shortlist; final choice in Phase 7)
Paper trading up to Phase 11 uses the built-in broker simulator, with cost
models for each shortlisted broker so we can see which one the strategy can
actually afford.

| Use | Shortlist | Why | Concern to verify |
|---|---|---|---|
| ETFs/ETCs, shares | **Trading 212** (Invest account) | Commission-free, fractional shares, GBP account, public API | API maturity and order-type coverage; 0.15% FX fee on non-GBP lines |
| ETFs/ETCs, shares | **Interactive Brokers UK** | Most mature API, free paper account, wide market access | Minimum commission (around £3 on LSE) is large against a £5 risk budget |
| Spot crypto | **Kraken** | FCA-registered for crypto, API keys can have withdrawals disabled | Fees and spread on small orders |

The cost model (Agent 21) will reject trades on whichever broker makes them
uneconomic. Phase 7 checks each item against the broker's current terms
before any account is connected.

## Consequences
- Phase 2 data work starts with ~20–30 liquid UCITS ETFs/ETCs (daily bars),
  plus FX and macro series as inputs only.
- Strategy research in Phase 3/6 focuses first on trend, momentum, relative
  strength and pullback strategies across ETFs.
