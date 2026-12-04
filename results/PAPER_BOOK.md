# PAPER BOOK -- every strategy trading on paper, in one place (updated 2026-12-02)

For the user and the betting-desk session. All paper (fake money, Alpaca paper accounts); real money stays OFF until the user flips
`guard.json` himself. Everything runs on GitHub (`.github/workflows/`, started on time by `kicker.py`), so the PC can be off.

| # | Strategy (passed the backtest bar) | Account | Size | How often | Next trade | Backtest |
|---|---|---|---|---|---|---|
| 1 | **Risk parity, 8 ETFs** -- weights by calmness, monthly rebalance | $500 + $10k | $450 / $9,000 | monthly | after the Dec 31 close | 2004-26 +7.0%/yr, worst drop -21% |
| 2 | **Pre-FOMC drift (3x: UPRO since 12/3)** -- buy UPRO 1:50pm ET the day before the Fed, sell 1:50pm ET Fed day | $10k | $1,000 | ~8/yr | Tue 12/8 -> Wed 12/9 | 85 events +0.18%, t 2.6 |
| 3 | **Pension month-end rebalancing** -- 5 trading days before month-end, if stocks beat long Treasuries (or vice versa) by >2% this month, bet on the gap closing, dollar-neutral, to the last close | $10k | US $2,000/side (IVV/SPTL); developed $1,000 (VEA/VGLT); emerging $1,000 (EEM/TLH) | ~8-9/yr each | Wed 12/23 (if the gap is >2% that day) -> 12/31 | SPY t 2.26, EFA t 2.89, EEM t 2.94 (2002-26) |
| 3b | **Pension rebalancing in 3x funds (cash-account form)** -- same signal; both legs BOUGHT: stocks led -> SPXU (-3x S&P) + TMF (3x Treasuries), bonds led -> UPRO + TMV (EM: EDC/EDZ) | $10k | $400/leg, US + EM | ~8-9/yr each | Wed 12/23 (if gap >2%) -> 12/31 | 2009-26: US +2.37%/$/leg t 3.30, EM +2.68% t 3.76; worst trade ~-25% per leg (~-$200 at this size) |
| 4b | **EEM-TLT daily fade in 3x funds (cash form)** -- same signal; EEM led up -> buy EDZ + TMF, down -> EDC + TMV | $10k | $400/leg | ~35/yr | any day it triggers | 2016-26 n=379 +1.20%/$/leg t 2.92; worst -23.9% |
| 4 | **EEM-vs-TLT daily fade** -- at 3:45pm ET, if emerging stocks and long Treasuries split by >2% today, bet on it reversing, exit 2 days later | $10k | $1,000/side (IEMG/SCHQ) | ~38/yr | any day it triggers (live since 12/2) | 2016-26 n=379 +0.41%/trade t 2.93 -- **UNCONFIRMED: the same rule fails on 8 other markets; treat as a coin that paper must prove** |
| 5 | **Bond month-end index buying** -- hold LQD / AGG / TIP / SCHR / TMF (3x long Treasuries) over the last 3 trading days of each month | $10k | $1,000 each | 12/yr each | Mon 12/28 -> Thu 12/31 | LQD t 3.53, AGG t 4.49, TIP t 4.09 (2002-26); **mechanism confirmed on 1962-2026 Treasury yields: absent before bond indexing, present since 1986 (t 3.65 out-of-sample) -- the best-supported strategy here** |
| 6 | **Turn-of-month stocks (GEN-1 strategy factory)** -- EFA long from 5 trading days before month-end to the 3rd trading day of next month (TOM-INT: FTSE/DAX/Nikkei 1988-2004 pooled t 4.48); UPRO (3x S&P) from 5 trading days before month-end to the 3rd trading day of next month (GEN-3, S&P 1988-2004 out-of-sample t 3.42) | $10k | $1,000 each | 12/yr each | EFA + UPRO Thu 12/24 -> Wed 1/6 | picked on 2005-15, judged once on 2016-26: EFA +0.25%/trade over drift t 3.85; SPY +0.32% t 2.94 |
| 7 | **REIT turn-of-month (3x)** -- DRN from 7 trading days before month-end to the 2nd trading day of next month | $10k | $500 | 12/yr | Tue 12/22 -> Tue 1/5 | picked on VNQ 2005-26, judged once on Vanguard REIT fund 1997-2004: +1.02%/trade t 3.90 (+0.67% over drift t 2.51); DRN 2009-26 +1.80%/trade, worst -30% |

Also running (data, not trading): news-speed collector (Pinnacle vs Kalshi/Polymarket, test ~12/13-15), in-game collector (Kalshi game
prices + ESPN live score, test ~12/16+), Polymarket props scanner (forward paper; failed as a strategy, kept collecting), 1-min futures
archive + ETH US-open short paper (futures lane, nightly).

## Money math (backtest averages x paper sizes, before any paper evidence)
| Strategy | Paper size | Expected |
|---|---|---|
| Risk parity | $9,450 | ~$660/yr |
| Pension rebalancing (3 sleeves) | $2k/$1k/$1k per side | ~$205/yr |
| EEM-TLT daily fade (unconfirmed) | $1k per side | ~$155/yr |
| Bond month-end (4 sleeves + TMF) | $1k each | ~$60/yr + ~$110/yr TMF |
| Pension 3x (US + EM, cash-account form) | $400/leg | ~$90/yr + ~$95/yr |
| EEM-TLT fade 3x | $400/leg | ~$170/yr |
| Pre-FOMC drift (UPRO) | $1k | ~$45/yr |
| Turn-of-month EFA + UPRO (7-day window) | $1k each | ~$30/yr + ~$185/yr |
| **Total** | **~$20k deployed** | **~$1,100/yr (~$90/month)** |
To reach $1,000/month at these rates the sizes would need to be ~11x (~$100k risk parity + scaled sleeves) -- the same ~$100k the
Phase 2 math showed on 11/22. These edges are steady but small; the $1k/month in the near term still has to come from the betting desk.

## The whole stack on $50 (12/3 simulation, run_stack_sim.py -- mostly IN-SAMPLE, a projection not a test)
One cash account, all-in, 2009-2026: each month-end window splits 3 ways (UPRO turn-of-month / TMF / 3x pension or more UPRO), the 3x
EEM fade on its days outside the window (close-signal approximation: only +0.06%/trade here vs +0.6% with the tested 15:45 signal), FOMC in UPRO.
Result: $50 -> ~$550 in 17.4 years (~+15%/yr), worst drop -43%, losing years 2009/2011/2014/2015 (-16% worst).
Deposits are what move it: $100/month -> $1k in ~10 months, $5k in ~40; $250/month -> $5k in ~18 months; $500/month -> $5k in ~10.

## What "normal" looks like
- #1: a bad month is about -3.4%, 1 month in 3 is down; worst month in 22 years -10.6%. Details: `results/PHASE2_STATUS.md`.
- #3/#4/#5 are small, frequent bets: most single trades are +/- a fraction of a percent; a losing streak of 3-5 trades is normal.
  Each needs ~100 paper trades before a paper verdict (#4 ~2.5 years, #3/#5 longer) -- the 10-25-year backtests are the proof; paper
  proves the fills, costs and timing are real.
- Costs matter for #4 and #5: they pass at ~0.03-0.05% per side (orders fill at the closing auction) and NOT at 0.10%. The paper fills
  will show the real cost -- the first thing to check in each monthly review.

## Where the records live
`results/phase2_trades.jsonl` (paper ledger rows for #1-#5), `results/*_state.json` (open positions), `results/phase2_equity.csv` (#1 daily),
`results/phase2_fills.csv` (#1 fills), `results/sweep_log.csv` (every test ever run, pass or fail), `results/RESEARCH_LOG.md`.
