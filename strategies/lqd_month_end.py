"""F-16 LQD MONTH-END INDEX EXTENSION -- PAPER (passed 12/2: 2002-2026, 292 months, +0.14%/3-day hold, t 3.53; results/f16_report.txt).
Rule: buy LQD at the close 4 trading days before month-end, sell at the month's last close (corporate bond indexes extend duration at
month-end and index funds must buy). Paper: $10k account, $1,000, whole shares, market-on-close, started by the kicker's 15:40 ET job.
    python -m strategies.lqd_month_end            # one pass
    python -m strategies.lqd_month_end --status
"""
import datetime, json, os, sys

from bot.alpaca import Paper
from core import guard, ledger
from strategies.pension_rebal import ET, month_days, send, notify

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "results", "lqd_month_end_state.json")
# 12/2: AGG and TIP passed too (F-16b, t 4.49 / 4.09) -> one sleeve per ETF, same rule
SLEEVES = [("lqd_month_end@10k", "LQD", 1000.0), ("agg_month_end@10k", "AGG", 1000.0), ("tip_month_end@10k", "TIP", 1000.0),
           ("schr_month_end@10k", "SCHR", 1000.0),
           ("tmf_month_end@10k", "TMF", 1000.0),
           # 12/3 GEN-1 strategy factory (picked on 2005-15, passed once on 2016-26, beats the drift baseline):
           ("efa_month_end@10k", "EFA", 1000.0, -5, "next3", None),         # TOM-INT 12/3: same 7-day window as UPRO (FTSE/DAX 1988-2004 pooled t 4.48)
           ("spy_tom_3x@10k", "UPRO", 1000.0, -5, "next3", None),
           ("reit_tom_3x@10k", "DRN", 500.0, -7, "next2", None)]        # GEN-5 12/4: REIT window, VGSIX 1997-2004 t 3.90 out-of-sample; 3x, $500  # GEN-3 12/3: 5 days before month-end -> 3rd day of next month (was -1/+1 >200d); S&P 1988-2004 t 3.42                         # 12/3 F-32: 3x long Treasuries, +0.94%/month-end t 3.51 (volatile)                       # 12/2 F-23: Treasuries pass too (SCHR t 3.85)


def run(status=False):
    api = Paper("10k"); today = datetime.datetime.now(ET).date()
    allst = json.load(open(STATE)) if os.path.exists(STATE) else {}
    for sl in SLEEVES:
        NAME, SYM, SIZE = sl[:3]; ENT, EXIT, COND = sl[3:] if len(sl) == 6 else (-4, "last", None)
        s = allst.setdefault(NAME, {"open": None, "history": []})
        one(api, today, s, NAME, SYM, SIZE, status, ENT, EXIT, COND)
    if not status:
        json.dump(allst, open(STATE, "w"), indent=1)


def cond_ok(api, COND, today):
    if COND is None:
        return True, ""
    if COND == "spy_above200":                              # SPY's PRIOR close vs its 200-day average (as backtested)
        b = api.daily_bars(["SPY"], today - datetime.timedelta(days=320), (today - datetime.timedelta(days=1)).isoformat() + "T23:59:00Z")["SPY"]
        b = [x for x in b if str(x[0])[:10] < today.isoformat()][-200:]
        sma = sum(x[1] for x in b) / len(b); last = b[-1][1]
        return last > sma, "SPY prior close %.2f vs 200-day avg %.2f" % (last, sma)
    return False, "unknown condition " + COND


def next_day(api, d, k=1):
    cal = api.calendar(d + datetime.timedelta(days=1), d + datetime.timedelta(days=15))
    return datetime.date.fromisoformat(cal[k - 1]["date"])


def one(api, today, s, NAME, SYM, SIZE, status, ENT=-4, EXIT="last", COND=None):
    o = s.get("open")
    if o and not status:                                 # record fills
        for k in ("entry", "exit"):
            if o.get(k + "_id") and o.get(k + "_px") is None:
                r = api.order(o[k + "_id"])
                if r["status"] == "filled":
                    o[k + "_px"] = float(r["filled_avg_price"])
                elif r["status"] in ("canceled", "expired", "rejected"):
                    o[k + "_px"] = "FAILED:" + r["status"]
        if isinstance(o.get("entry_px"), float) and isinstance(o.get("exit_px"), float):
            net = o["qty"] * (o["exit_px"] - o["entry_px"])
            with ledger.using(ledger.PHASE2):
                ledger.close_trade(o["tid"], exit=o["exit_px"], net=net, note="%s %d @ %.2f -> %.2f" % (SYM, o["qty"], o["entry_px"], o["exit_px"]))
            s["history"].append(o); s["open"] = o = None
            notify("EXIT", "%s month-end (paper): closed, net $%+.2f" % (SYM, net))
    days, _ = month_days(api, today)
    if today not in days:
        print("%s month-end: not a trading day" % SYM)
    else:
        entry_day = days[ENT]
        exit_day = days[-1] if EXIT == "last" else next_day(api, days[-1], int(EXIT[4:]))
        print("%s month-end: today %s | buy %s, sell %s | open: %s" % (SYM, today, entry_day, exit_day, bool(o)))
        if not status:
            if today == entry_day and not o:
                c_ok, c_why = cond_ok(api, COND, today)
                if not c_ok:
                    print("%s: condition not met (%s) -- no trade" % (NAME, c_why)); s["history"].append(dict(skipped=today.isoformat(), why=c_why)); return
                ok, why = guard.allow("PAPER", SIZE, strategy=NAME)
                if ok:
                    px = api.last_price(SYM); q = int(SIZE // px); r = send(api, SYM, "buy", q)
                    with ledger.using(ledger.PHASE2):
                        tid = ledger.open_trade("PAPER", "STRATEGY", NAME, "alpaca", SYM, "LONG", q, px, q * px, note="month-end index extension")
                    s["open"] = dict(tid=tid, qty=q, opened=today.isoformat(), exit_day=exit_day.isoformat(), entry_id=r["id"], entry_px=None)
                    notify("FILL", "%s month-end (paper): buy %d %s market-on-close, sell %s" % (SYM, q, SYM, exit_day))
                else:
                    print("guard:", why)
            elif o and today.isoformat() >= o["exit_day"] and not o.get("exit_id"):
                r = send(api, SYM, "sell", o["qty"]); o["exit_id"] = r["id"]; o["exit_px"] = None
                print("%s month-end: exit market-on-close sent" % SYM)


if __name__ == "__main__":
    run("--status" in sys.argv)
