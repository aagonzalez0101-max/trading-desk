# FUTURES + LEVERAGE HANDOFF (2026-12-01, from the betting-desk session)

**User decision 12/1:** the trading lane is **FUTURES (main) + prediction markets**. Paper first. No real futures money until a rule passes the bar below.

## What was tested tonight (all free data, costs in)

### 1. Crypto perpetual leverage grid -- `lev_backtest.py`
- Data: 90 days of Coinbase 1-min BTC and ETH (`data/coinbase_1m_*.csv`, 129,601 bars each).
- Grid: 10 rules × long/short splits × 5 exits × leverage (1x / 3x / 5x / 10x / 25x / 100x).
  - Rules: reversal3, reversal4, breakout60, US-open follow, EMA 9/21, EMA+RSI, RSI 30/70, Bollinger, always long/short, random.
- Liquidation, 0.05% taker fee on notional, and funding are all modelled.
- **0 of 1,560 combos pass** (t >= 2 and both halves positive). Luck alone would give ~36.
- **100x: 0 of 260 combos positive**, with 40-65% of trades liquidated.
- **10x: 19/260 positive, ALL short-side.** BTC/ETH fell over the window, so that's drift, not skill.
- Best cell: ETH US-open short, 2:1 exit. +3.3%/trade at 10x, n=47, t 1.85. Below the bar, so it's in forward paper (see below).
- Full table: `results/lev_backtest_1201.txt`.

### 2. Micro futures opening range -- `futures_orb.py` (5-min, 60 days) and `futures_orb_2y.py` (hourly, 2 years)
- Instruments and costs: MES ($5/pt) and MNQ ($2/pt), each with $1.50 commission + 1 tick of slippage per side.
- **"9:30 candle" (Scarface Trades YouTube, claims 59% wins and PF 4.15): LOSES.**
  - MES: 30% wins at 2R, -$12.69/trade, t -1.4.
  - MNQ: -$25/trade.
  - The claim is internally inconsistent: 59% wins at 2R works out to a PF of about 2.9.
- ORB 15/30 (Crabel / Fabio Valentini), 60 days: positive, but t < 1 (n≈48).
- 2-year hourly ORB proxy (9-11 ET range):
  - MES: +$1.05/trade, t 0.16 (n=422).
  - MNQ: +$4-6/trade, t 0.3-0.45.
- **Fading the breakout loses** (t -1.1 to -1.6). Breakout direction > fade, but it's break-even after costs.

### 3. YouTube research (via vidIQ transcripts)
- **Riley Coleman** ("Day trade with $50"):
  - Demo 1-2 months first.
  - Micro ES day margin is ~$50.
  - Use 3:1 reward:risk.
  - Trade only 1-2 h at the 8:30 CT open, 1-3 trades a week.
  - Prop firms are a trap (<5% pass).
- **Scarface "9:30 candle"**: tested above, loses.
- **Fabio Valentini**: ORB / IVB with order flow. Crabel's ORB is the base; it's break-even here without order flow.
- Nearly every video sells a course, Discord, broker or prop-firm code.

## MOVED TO GITHUB 12/1 (user: "move the futures jobs to github")
`.github/workflows/futures.yml`, started by `kicker.py` every weekday 23:15 UTC (5:15pm CT): `futures_archive.py --store collected/futures`
(one gzip per symbol per month, committed; seeded with the PC's 11/2-12/1 bars so there is no gap) + `paper_eth_open.py` (results/paper_eth_open.jsonl).
**Betting-desk session: please remove the two `run([...futures_archive.py...])` / `run([...paper_eth_open.py...])` lines from `_laptop_nightly.py`**
-- two writers on paper_eth_open.jsonl would fight. Local `data/futures_1m_*.csv` can stay as a backup copy.

## (was) Running inside `../sports betting/_laptop_nightly.py`, start of each session
- **`futures_archive.py`**:
  - What: 1-min MES/MNQ archived to `data/futures_1m_{MES,MNQ}.csv`, about 21k bars each, starting 11/2.
  - Yahoo only keeps ~30 days, so it MUST run at least every ~3 weeks.
  - Purpose: real 1-min futures tests in a few weeks (9:30-candle retest, ORB with filters).
- **`paper_eth_open.py`**:
  - What: forward paper of the ETH US-open short from 12/2, graded after the fact from Coinbase. The PC doesn't need to be on at 8:45.
  - Go-live bar: 40+ trades, t >= 2 at 1x, positive at 10x.
- `run_kalshi_btc_paper.py`: Kalshi BTC hourly/15-min paper. 12-29, +$0.72 on $11.27 (+6.4%), n=41. That's noise, and wins came in under fair (12 vs 15.2 expected).

## Next research items for futures (queue)
1. WAITING FOR DATA: the 1-min archive starts 11/2 = ~21 trading days = ~21 trades per rule; needs ~5 months for n>=100 one-a-day trades (or test across MES+MNQ+more symbols). Was: In ~3 weeks of the 1-min archive: re-test the 9:30-candle retest and ORB15 on 1-min bars.
2. ~~ORB with entry-known filters~~ **F-2 FAIL 12/1** (`run_fut_orb_filters.py`): narrow-range days LOSE (t -1.2/-0.9); gap days lean + (MNQ +$26.66/trade t 1.16) but far from t 2.5. Was: ORB with filters that are known at entry: overnight gap size, first-range width vs the 20-day average, day of week, CPI/FOMC days.
3. SKIPPED (already known: SPY overnight vs day drift FAILED in round6 -- same economics on ES). Was: Session drift checks (the overnight vs regular-hours split on MES), 2-year hourly.
4. ~~Kalshi S&P vs futures~~ **PM-12 DONE 12/1** (`run_fut_kalshi15.py`): KXINX15M vs live MES path, 307 trades +3.5c, t 1.33 (FAIL, n of days small) but every threshold positive and the stale-futures placebo loses (t -2.33). **PM-12b out-of-sample retest pre-declared for ~early Jan (>=300 new windows from 12/2).** Daily KXINX/KXNASDAQ100 ladders: only 21 events/month -- too few.

5. ~~New idea F-3 VIX-contango SVXY (volatility risk premium)~~ **FAIL 12/1** (`run_fut_vrp.py`): Sharpe 0.54 vs SPY 0.84, worst drop -67% (Feb 2018).

**Futures-lane scoreboard 12/1:** every intraday futures rule tested on free data is break-even or worse after costs; the one live lead is the
CROSSOVER -- Kalshi's S&P 15-min market vs the live futures path (PM-12, retest ~early Jan). Paper ETH short + 1-min archive keep running on GitHub.

## User context
- PrizePicks roll is $92.25 (reconciled 12/1: $77.25 cash + $15 riding).
- The user wants fast money (asked about 100x/1000x, and "100 trades in 1-2 seconds" videos).
  - Told plainly: those are binary-option apps, demo accounts or affiliate ads; 100x has no edge.
  - Futures on paper first.
- Phone: the TradingView app (free tier). Symbols MES1! / MNQ1!.
