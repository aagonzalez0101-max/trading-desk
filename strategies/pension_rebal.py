"""F-5 PENSION MONTH-END REBALANCING -- PAPER (passed the backtest 12/1: 2002-2026 n=207 +0.51%/trade t 2.26; run_fut_monthend.py).
Rule: on the 5th-to-last trading day of the month, if SPY's month-to-date return minus TLT's is beyond +-2%, fade it dollar-neutral
(stocks led -> short S&P / long Treasuries; bonds led -> the reverse) and hold to the month's last close.
Paper implementation (declared in results/sweep_log.csv before any trade): $10k Alpaca paper account; signal on SPY/TLT, executed in IVV/SPTL
(Phase 2 holds SPY/TLT there); $2,000 per leg, whole shares, market-on-close orders sent ~15:40 ET; exit market-on-close on the last day.
Run by the GitHub kicker at ~15:40 ET every weekday (phase2.yml job 'pension'); it also reconciles fills from earlier days.
    python -m strategies.pension_rebal            # one pass (needs Alpaca keys; places paper orders only on entry/exit days)
    python -m strategies.pension_rebal --status   # read-only
"""
import datetime, json, os, sys
from zoneinfo import ZoneInfo

from bot.alpaca import Paper
from core import guard, ledger

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "results", "pension_state.json")
ET = ZoneInfo("America/New_York")
NAME, LEG, TH, WIN = "pension_rebal@10k", 2000.0, 0.02, 5
SIG = ("SPY", "TLT"); EXE = ("IVV", "SPTL")


def load():
    return json.load(open(STATE)) if os.path.exists(STATE) else {"open": None, "history": []}


def save(s):
    json.dump(s, open(STATE, "w"), indent=1)


def notify(kind, text):
    try:
        from core.notify import send
        send(kind, text)
    except Exception:
        pass


def month_days(api, today):
    first = today.replace(day=1); nxt = (first + datetime.timedelta(days=32)).replace(day=1)
    cal = api.calendar(first - datetime.timedelta(days=10), nxt - datetime.timedelta(days=1))
    days = [datetime.date.fromisoformat(d["date"]) for d in cal]
    return [d for d in days if d.month == today.month], max(d for d in days if d < first)


def prev_close(api, sym, day):
    bars = api.daily_bars([sym], day - datetime.timedelta(days=7), (day + datetime.timedelta(days=1)).isoformat())
    rows = [b for b in bars.get(sym, []) if b[0] <= day.isoformat()]
    return float(rows[-1][1])


def send(api, sym, side, qty):
    """market-on-close if there is still time (Alpaca cutoff ~15:50 ET); a GitHub queue delay past that -> plain market order (fills near the close)."""
    if datetime.datetime.now(ET).time() < datetime.time(15, 49):
        return api.order_moc(sym, side, qty)
    return api._req("POST", "/v2/orders", json={"symbol": sym, "side": side, "type": "market", "time_in_force": "day", "qty": str(int(qty))})


def reconcile(api, s):
    """record fills of the open position's orders; close the ledger row once the exit orders have filled."""
    o = s.get("open")
    if not o:
        return
    for leg in o["legs"]:
        for k in ("entry", "exit"):
            if leg.get(k + "_id") and leg.get(k + "_px") is None:
                r = api.order(leg[k + "_id"])
                if r["status"] == "filled":
                    leg[k + "_px"] = float(r["filled_avg_price"])
                elif r["status"] in ("canceled", "expired", "rejected"):
                    leg[k + "_px"] = "FAILED:" + r["status"]
    if all(isinstance(l.get("exit_px"), float) and isinstance(l.get("entry_px"), float) for l in o["legs"]):
        net = sum(l["dir"] * l["qty"] * (l["exit_px"] - l["entry_px"]) for l in o["legs"])
        with ledger.using(ledger.PHASE2):
            ledger.close_trade(o["tid"], exit=round(net, 2), net=net, note="fills " + ", ".join(
                "%s %+d @ %.2f->%.2f" % (l["sym"], l["dir"] * l["qty"], l["entry_px"], l["exit_px"]) for l in o["legs"]))
        s["history"].append(o); s["open"] = None
        notify("EXIT", "pension rebalance (paper): closed, net $%+.2f" % net)


def run(status=False):
    api = Paper("10k"); s = load()
    now = datetime.datetime.now(ET); today = now.date()
    if not status:
        reconcile(api, s)
    days, last_prev = month_days(api, today)
    if today not in days:
        print("not a trading day"); save(s) if not status else None; return
    i = days.index(today); n = len(days)
    entry_day, exit_day = days[n - 1 - WIN], days[-1]
    msg = "pension rebal: today %s | entry day %s, exit day %s | open: %s" % (today, entry_day, exit_day, bool(s.get("open")))
    if status:
        print(msg); return
    if today == entry_day and not s.get("open"):
        p0 = {x: prev_close(api, x, last_prev) for x in SIG}
        p1 = {x: api.last_price(x) for x in SIG}
        mtd = (p1["SPY"] / p0["SPY"] - 1) - (p1["TLT"] / p0["TLT"] - 1)
        print(msg, "| MTD SPY-TLT %+.2f%%" % (100 * mtd))
        if abs(mtd) >= TH:
            d_stock = -1 if mtd > 0 else 1               # stocks led -> short S&P, long Treasuries
            ok, why = guard.allow("PAPER", 2 * LEG, strategy=NAME)
            if ok:
                legs = []
                for sym, dr in ((EXE[0], d_stock), (EXE[1], -d_stock)):
                    px = api.last_price(sym); q = int(LEG // px)
                    r = send(api, sym, "buy" if dr > 0 else "sell", q)
                    legs.append(dict(sym=sym, dir=dr, qty=q, ref=px, entry_id=r["id"], entry_px=None))
                with ledger.using(ledger.PHASE2):
                    tid = ledger.open_trade("PAPER", "STRATEGY", NAME, "alpaca", "IVV/SPTL", "SHORT_STOCKS" if d_stock < 0 else "LONG_STOCKS",
                                            1, round(mtd, 5), 2 * LEG, note="MTD SPY-TLT %+.2f%%; %s" % (100 * mtd, ", ".join(
                                                "%s %+d" % (l["sym"], l["dir"] * l["qty"]) for l in legs)))
                s["open"] = dict(tid=tid, opened=today.isoformat(), exit_day=exit_day.isoformat(), mtd=mtd, legs=legs)
                notify("FILL", "pension rebalance (paper): MTD SPY-TLT %+.1f%% -> %s stocks / %s Treasuries, $%d per leg, market-on-close" % (
                    100 * mtd, "SHORT" if d_stock < 0 else "LONG", "LONG" if d_stock < 0 else "SHORT", LEG))
            else:
                print("guard:", why)
        else:
            s["history"].append(dict(skipped=today.isoformat(), mtd=mtd))
    elif s.get("open") and today.isoformat() >= s["open"]["exit_day"] and not any(l.get("exit_id") for l in s["open"]["legs"]):
        for l in s["open"]["legs"]:
            r = send(api, l["sym"], "sell" if l["dir"] > 0 else "buy", l["qty"])
            l["exit_id"] = r["id"]; l["exit_px"] = None
        print(msg, "| exit market-on-close orders sent")
    else:
        print(msg)
    save(s)


if __name__ == "__main__":
    run("--status" in sys.argv)
