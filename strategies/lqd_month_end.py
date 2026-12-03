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
           ("tmf_month_end@10k", "TMF", 1000.0)]                         # 12/3 F-32: 3x long Treasuries, +0.94%/month-end t 3.51 (volatile)                       # 12/2 F-23: Treasuries pass too (SCHR t 3.85)


def run(status=False):
    api = Paper("10k"); today = datetime.datetime.now(ET).date()
    allst = json.load(open(STATE)) if os.path.exists(STATE) else {}
    for NAME, SYM, SIZE in SLEEVES:
        s = allst.setdefault(NAME, {"open": None, "history": []})
        one(api, today, s, NAME, SYM, SIZE, status)
    if not status:
        json.dump(allst, open(STATE, "w"), indent=1)


def one(api, today, s, NAME, SYM, SIZE, status):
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
                ledger.close_trade(o["tid"], exit=o["exit_px"], net=net, note="LQD %d @ %.2f -> %.2f" % (o["qty"], o["entry_px"], o["exit_px"]))
            s["history"].append(o); s["open"] = o = None
            notify("EXIT", "%s month-end (paper): closed, net $%+.2f" % (SYM, net))
    days, _ = month_days(api, today)
    if today not in days:
        print("%s month-end: not a trading day" % SYM)
    else:
        entry_day, exit_day = days[-4], days[-1]
        print("%s month-end: today %s | buy %s, sell %s | open: %s" % (SYM, today, entry_day, exit_day, bool(o)))
        if not status:
            if today == entry_day and not o:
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
