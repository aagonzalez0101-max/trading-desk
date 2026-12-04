"""F-8c EEM-vs-TLT DAILY REBALANCE FADE -- PAPER (passed 12/2: 2016-2026 n=379 +0.41%/trade t 2.93 with a 15:45 signal; run_f8c.py).
Rule: at ~15:42 ET, d = EEM's move since yesterday's close minus TLT's. If |d| > 2% and nothing is open, fade it dollar-neutral at today's close
(EEM jumped vs bonds -> short EM stocks / long Treasuries; and the reverse), exit at the close 2 trading days later.
Paper implementation (declared in results/sweep_log.csv): $10k account, signal on EEM/TLT, executed in IEMG/SCHQ (EEM is used by the F-5 EEM
sleeve), $1,000 per leg, whole shares, market-on-close. Started by the kicker's 15:40 ET 'pension' job, right after strategies.pension_rebal.
    python -m strategies.close_fade            # one pass (paper orders only on entry/exit days)
    python -m strategies.close_fade --status
"""
import datetime, json, os, sys

from bot.alpaca import Paper
from core import guard, ledger
from strategies.pension_rebal import ET, prev_close, send, notify

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "results", "close_fade_state.json")
NAME, LEG, TH, HOLD = "eem_tlt_fade@10k", 1000.0, 0.02, 2
SIG = ("EEM", "TLT"); EXE = ("IEMG", "SCHQ")
# 12/3 F-38: the same signal in 3x funds, both legs BOUGHT (cash-account form). EEM led up -> EDZ + TMF; down -> EDC + TMV.
SLEEVES = [dict(name=NAME, leg=LEG, state=STATE, exe=EXE),
           dict(name="eem_tlt_fade_3x@10k", leg=400.0, state=os.path.join(ROOT, "results", "close_fade_3x_state.json"),
                buy3x=("EDC", "EDZ", "TMF", "TMV"))]


def load(path=STATE):
    return json.load(open(path)) if os.path.exists(path) else {"open": None, "history": []}


def trading_days(api, start, n_after):
    cal = api.calendar(start - datetime.timedelta(days=10), start + datetime.timedelta(days=15))
    days = [datetime.date.fromisoformat(d["date"]) for d in cal]
    before = [d for d in days if d < start]; after = [d for d in days if d > start]
    return before[-1], after[n_after - 1], start in days


def reconcile(api, s):
    o = s.get("open")
    if not o:
        return
    for l in o["legs"]:
        for k in ("entry", "exit"):
            if l.get(k + "_id") and l.get(k + "_px") is None:
                r = api.order(l[k + "_id"])
                if r["status"] == "filled":
                    l[k + "_px"] = float(r["filled_avg_price"])
                elif r["status"] in ("canceled", "expired", "rejected"):
                    l[k + "_px"] = "FAILED:" + r["status"]
    if all(isinstance(l.get("exit_px"), float) and isinstance(l.get("entry_px"), float) for l in o["legs"]):
        net = sum(l["dir"] * l["qty"] * (l["exit_px"] - l["entry_px"]) for l in o["legs"])
        with ledger.using(ledger.PHASE2):
            ledger.close_trade(o["tid"], exit=round(net, 2), net=net, note="fills " + ", ".join(
                "%s %+d @ %.2f->%.2f" % (l["sym"], l["dir"] * l["qty"], l["entry_px"], l["exit_px"]) for l in o["legs"]))
        s["history"].append(o); s["open"] = None
        notify("EXIT", "EEM-TLT fade (paper) %s: closed, net $%+.2f" % (o.get("name", ""), net))


def run(status=False):
    for c in SLEEVES:
        run_one(c, status)


def run_one(c, status=False):
    NAME, LEG, STATE = c["name"], c["leg"], c["state"]
    api = Paper("10k"); s = load(STATE); today = datetime.datetime.now(ET).date()
    if not status:
        reconcile(api, s)
    prev_day, exit_day, is_trading = trading_days(api, today, HOLD)
    if not is_trading:
        print("close fade: not a trading day")
    elif status:
        print("close fade %s: today %s, open: %s" % (NAME, today, bool(s.get("open"))))
        return
    elif s.get("open"):
        o = s["open"]
        if today.isoformat() >= o["exit_day"] and not any(l.get("exit_id") for l in o["legs"]):
            for l in o["legs"]:
                r = send(api, l["sym"], "sell" if l["dir"] > 0 else "buy", l["qty"]); l["exit_id"] = r["id"]; l["exit_px"] = None
            print("close fade: exit market-on-close orders sent")
        else:
            print("close fade: holding until", o["exit_day"])
    else:
        p0 = {x: prev_close(api, x, prev_day) for x in SIG}; p1 = {x: api.last_price(x) for x in SIG}
        d = (p1["EEM"] / p0["EEM"] - 1) - (p1["TLT"] / p0["TLT"] - 1)
        print("close fade: today %s, EEM-TLT move %+.2f%% (threshold +-%.0f%%)" % (today, 100 * d, 100 * TH))
        if abs(d) > TH:
            d_stock = -1 if d > 0 else 1
            ok, why = guard.allow("PAPER", 2 * LEG, strategy=NAME)
            if ok:
                legs = []
                if c.get("buy3x"):
                    L, I, LB, IB = c["buy3x"]
                    plan = ((I, 1), (LB, 1)) if d_stock < 0 else ((L, 1), (IB, 1))
                else:
                    plan = ((c["exe"][0], d_stock), (c["exe"][1], -d_stock))
                for sym, dr in plan:
                    px = api.last_price(sym); q = int(LEG // px)
                    r = send(api, sym, "buy" if dr > 0 else "sell", q)
                    legs.append(dict(sym=sym, dir=dr, qty=q, ref=px, entry_id=r["id"], entry_px=None))
                with ledger.using(ledger.PHASE2):
                    tid = ledger.open_trade("PAPER", "STRATEGY", NAME, "alpaca", "/".join(l["sym"] for l in legs), "SHORT_STOCKS" if d_stock < 0 else "LONG_STOCKS", 1,
                                            round(d, 5), 2 * LEG, note="EEM-TLT %+.2f%%; %s" % (100 * d, ", ".join("%s %+d" % (l["sym"], l["dir"] * l["qty"]) for l in legs)))
                s["open"] = dict(name=NAME, tid=tid, opened=today.isoformat(), exit_day=exit_day.isoformat(), d=d, legs=legs)
                notify("FILL", "EEM-TLT fade (paper): move %+.1f%% -> %s EM stocks / %s Treasuries, $%d per leg, market-on-close; exit %s" % (
                    100 * d, "SHORT" if d_stock < 0 else "LONG", "LONG" if d_stock < 0 else "SHORT", LEG, exit_day))
            else:
                print("guard:", why)
    if not status:
        json.dump(s, open(STATE, "w"), indent=1)


if __name__ == "__main__":
    run("--status" in sys.argv)
