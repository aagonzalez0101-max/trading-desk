"""F-5 PENSION MONTH-END REBALANCING -- PAPER (passed the backtest 12/1: 2002-2026 n=207 +0.51%/trade t 2.26; run_fut_monthend.py).
Rule: on the 5th-to-last trading day of the month, if a stock index's month-to-date return minus TLT's is beyond +-2%, fade it dollar-neutral
(stocks led -> short S&P / long Treasuries; bonds led -> the reverse) and hold to the month's last close.
Paper implementation (declared in results/sweep_log.csv before any trade): $10k Alpaca paper account; signal on SPY/TLT, executed in IVV/SPTL
(Phase 2 holds SPY/TLT there); $2,000 per leg, whole shares, market-on-close orders sent ~15:40 ET; exit market-on-close on the last day.
12/2: + EFA sleeve (VEA/VGLT, $1,000/leg) and EEM sleeve (EEM/TLH, $1,000/leg) -- each passed the full bar on its own (see SLEEVES).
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
TH, WIN = 0.02, 5
# one sleeve per stock market (each passed the full bar on its own; 12/2). Distinct execution tickers per sleeve: no two sleeves trade one symbol,
# and none overlaps Phase 2's SPY/QQQ/TLT/IEF/GLD/DBC/EFA/VNQ.
SLEEVES = [
    dict(name="pension_rebal@10k",     sig=("SPY", "TLT"), exe=("IVV", "SPTL"), leg=2000.0),
    dict(name="pension_rebal_efa@10k", sig=("EFA", "TLT"), exe=("VEA", "VGLT"), leg=1000.0),
    dict(name="pension_rebal_eem@10k", sig=("EEM", "TLT"), exe=("EEM", "TLH"),  leg=1000.0),
    # 12/3 F-36b: the same signal in 3x funds, both legs BOUGHT (inverse 3x fund instead of a short) -> works in a cash account.
    # buy3x = (3x stocks, -3x stocks, 3x Treasuries, -3x Treasuries). $400/leg: worst backtest trade ~-$200 = 2% of the account.
    dict(name="pension_3x@10k",        sig=("SPY", "TLT"), buy3x=("UPRO", "SPXU", "TMF", "TMV"), leg=400.0),
    dict(name="pension_3x_eem@10k",    sig=("EEM", "TLT"), buy3x=("EDC", "EDZ", "TMF", "TMV"),   leg=400.0),
]


def load():
    s = json.load(open(STATE)) if os.path.exists(STATE) else {}
    for c in SLEEVES:
        s.setdefault(c["name"], {"open": None, "history": []})
    return s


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
    # end at the END of `day` (not "day+1"): the free data plan refuses bars from the last 15 minutes, so a request reaching into today -> 403
    bars = api.daily_bars([sym], day - datetime.timedelta(days=7), day.isoformat() + "T23:59:00Z")
    rows = [b for b in bars.get(sym, []) if b[0] <= day.isoformat()]
    return float(rows[-1][1])


def send(api, sym, side, qty):
    """market-on-close if there is still time (Alpaca cutoff ~15:50 ET); a GitHub queue delay past that -> plain market order (fills near the close)."""
    from kicker import early_close
    now = datetime.datetime.now(ET)
    if now.time() < (datetime.time(12, 49) if early_close(now.date()) else datetime.time(15, 49)):   # half days close at 1pm ET
        return api.order_moc(sym, side, qty)
    return api._req("POST", "/v2/orders", json={"symbol": sym, "side": side, "type": "market", "time_in_force": "day", "qty": str(int(qty))})


def reconcile(api, s):
    """record fills of one sleeve's open orders; close its ledger row once the exit orders have filled."""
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
        notify("EXIT", "pension rebalance (paper) %s: closed, net $%+.2f" % (o.get("name", ""), net))


def run(status=False):
    api = Paper("10k"); S = load()
    today = datetime.datetime.now(ET).date()
    if not status:
        for c in SLEEVES:
            reconcile(api, S[c["name"]])
    days, last_prev = month_days(api, today)
    if today not in days:
        print("not a trading day")
        if not status:
            save(S)
        return
    entry_day, exit_day = days[len(days) - 1 - WIN], days[-1]
    print("pension rebal: today %s | entry day %s, exit day %s | open: %s" % (
        today, entry_day, exit_day, [c["name"] for c in SLEEVES if S[c["name"]].get("open")]))
    if status:
        return
    for c in SLEEVES:
        s, name, (st, bd), LEG = S[c["name"]], c["name"], c["sig"], c["leg"]
        xs, xb = c.get("exe") or (c["buy3x"][0], c["buy3x"][2])
        if today == entry_day and not s.get("open"):
            p0 = {x: prev_close(api, x, last_prev) for x in (st, bd)}
            p1 = {x: api.last_price(x) for x in (st, bd)}
            mtd = (p1[st] / p0[st] - 1) - (p1[bd] / p0[bd] - 1)
            print("  %s: MTD %s-%s %+.2f%%" % (name, st, bd, 100 * mtd))
            if abs(mtd) < TH:
                s["history"].append(dict(skipped=today.isoformat(), mtd=mtd)); continue
            d_stock = -1 if mtd > 0 else 1               # stocks led -> short stocks, long Treasuries
            ok, why = guard.allow("PAPER", 2 * LEG, strategy=name)
            if not ok:
                print("  guard:", why); continue
            legs = []
            if c.get("buy3x"):                            # cash-account version: stocks led -> buy -3x stocks + 3x Treasuries; else 3x stocks + -3x Treasuries
                L, I, LB, IB = c["buy3x"]
                plan = ((I, 1), (LB, 1)) if d_stock < 0 else ((L, 1), (IB, 1))
                xs, xb = plan[0][0], plan[1][0]
            else:
                plan = ((xs, d_stock), (xb, -d_stock))
            for sym, dr in plan:
                px = api.last_price(sym); q = int(LEG // px)
                r = send(api, sym, "buy" if dr > 0 else "sell", q)
                legs.append(dict(sym=sym, dir=dr, qty=q, ref=px, entry_id=r["id"], entry_px=None))
            with ledger.using(ledger.PHASE2):
                tid = ledger.open_trade("PAPER", "STRATEGY", name, "alpaca", "%s/%s" % (xs, xb), "SHORT_STOCKS" if d_stock < 0 else "LONG_STOCKS",
                                        1, round(mtd, 5), 2 * LEG, note="MTD %s-%s %+.2f%%; %s" % (st, bd, 100 * mtd, ", ".join(
                                            "%s %+d" % (l["sym"], l["dir"] * l["qty"]) for l in legs)))
            s["open"] = dict(name=name, tid=tid, opened=today.isoformat(), exit_day=exit_day.isoformat(), mtd=mtd, legs=legs)
            notify("FILL", "pension rebalance (paper) %s: MTD %s-%s %+.1f%% -> %s stocks / %s Treasuries, $%d per leg, market-on-close" % (
                name, st, bd, 100 * mtd, "SHORT" if d_stock < 0 else "LONG", "LONG" if d_stock < 0 else "SHORT", LEG))
        elif s.get("open") and today.isoformat() >= s["open"]["exit_day"] and not any(l.get("exit_id") for l in s["open"]["legs"]):
            for l in s["open"]["legs"]:
                r = send(api, l["sym"], "sell" if l["dir"] > 0 else "buy", l["qty"])
                l["exit_id"] = r["id"]; l["exit_px"] = None
            print("  %s: exit market-on-close orders sent" % name)
    save(S)


if __name__ == "__main__":
    run("--status" in sys.argv)
