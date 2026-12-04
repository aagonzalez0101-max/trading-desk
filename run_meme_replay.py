"""MEME REPLAY (12/4): rebuild what the $20 bank would have done overnight from the GitHub price recorder (collected/meme_rec, every
watched coin every ~10-30 s). The live bank's own trades were lost (workflow `git add` bug), so this replays the SAME rules on the SAME feed:
  entry (pump signal): 5m change >= +15%, buys >= 50 and >= 1.3x sells, pool >= $15k, move since the coin's previous snapshot <= 25%
  pump_follow: +25% / -12% / 5 min      pump_quick: +15% / -12% / 5 min
  cost 1.25%/side + stake/pool impact; exits at the first SNAPSHOT price past the level (coarser than live 4-s polls -> gaps fill worse);
  rug = pool < 30% of entry -> -100%; a coin that vanishes from the recorder closes at its last price ("gone").
Bank: $10 per rule, 50% of the stack per trade, one trade at a time per rule, half to the vault at every double.
Also prints EVERY signal (not just the bank's) per rule with the desk's stats.
    python run_meme_replay.py [--from 2026-12-04_08] [--to 2026-12-04_15]
"""
import gzip, io, json, subprocess, sys
import numpy as np

RULES = {"pump_follow": (0.25, 0.12, 300), "pump_quick": (0.15, 0.12, 300)}
COST, COOL = 0.0125, 60


def load(lo, hi):
    names = subprocess.run(["git", "ls-tree", "-r", "--name-only", "origin/main", "collected/meme_rec"], capture_output=True, text=True).stdout.split()
    rows = []
    for n in names:
        h = n.split("/")[-1][:13]
        if lo <= h <= hi:
            raw = subprocess.run(["git", "show", "origin/main:" + n], capture_output=True).stdout
            for line in gzip.GzipFile(fileobj=io.BytesIO(raw)).read().decode().splitlines():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    rows.sort(key=lambda r: (r["ts"], r["t"]))
    return rows


def signal(r, prev):
    if not prev or not r.get("px") or not prev.get("px") or abs(r["px"] / prev["px"] - 1) > 0.25:
        return False
    return (r.get("liq") or 0) >= 15000 and (r.get("ch5") or 0) >= 0.15 and (r.get("buys") or 0) >= 50 and r["buys"] >= 1.3 * max(r.get("sells") or 0, 1)


def replay(rows, bank_mode):
    """bank_mode: one trade at a time per rule with 50% stakes; else every signal at $2 flat."""
    last, opn, cool, trades = {}, {}, {}, []
    book = {r: dict(stack=10.0, vault=0.0, base=10.0) for r in RULES}
    for r in rows:
        t, now = r["t"], r["ts"]
        for key in [k for k in opn if k[1] == t]:                                  # exits on this coin's snapshot
            p = opn[key]; tp, sl, mx = RULES[key[0]]
            if not r.get("px"):
                continue
            mv = r["px"] / p["px"] - 1
            how = "rug" if (r.get("liq") or 0) < 0.3 * p["liq"] else "stop" if mv <= -sl else "target" if mv >= tp else "time" if now - p["ts"] >= mx else None
            if how:
                c = COST + p["stake"] / max(r.get("liq") or 1, 1)
                net = -1.0 if how == "rug" else (1 + mv) * (1 - c) * (1 - p["c"]) - 1
                trades.append(dict(rule=key[0], sym=r.get("sym"), ts=p["ts"], exit=now, how=how, net=net, stake=p["stake"]))
                if bank_mode:
                    b = book[key[0]]; b["stack"] += p["stake"] * net
                    if b["stack"] >= 2 * b["base"]:
                        b["vault"] += b["stack"] / 2; b["stack"] /= 2; b["base"] = b["stack"]
                del opn[key]; cool[key] = now + COOL
        for key in [k for k, p in opn.items() if now - p["seen"] > 600]:           # vanished from the recorder: close at last price
            p = opn.pop(key); mv = p["lastpx"] / p["px"] - 1; net = (1 + mv) * (1 - COST) * (1 - p["c"]) - 1
            trades.append(dict(rule=key[0], sym=p["sym"], ts=p["ts"], exit=now, how="gone", net=net, stake=p["stake"]))
            if bank_mode:
                book[key[0]]["stack"] += p["stake"] * net
        for key, p in opn.items():
            if key[1] == t and r.get("px"):
                p["seen"], p["lastpx"] = now, r["px"]
        if signal(r, last.get(t)):
            for rule in RULES:
                key = (rule, t)
                if key in opn or cool.get(key, 0) > now:
                    continue
                if bank_mode and (any(k[0] == rule for k in opn) or book[rule]["stack"] < 0.05):
                    continue
                stake = 0.5 * book[rule]["stack"] if bank_mode else 2.0
                opn[key] = dict(ts=now, px=r["px"], liq=r["liq"], stake=stake, c=COST + stake / r["liq"], seen=now, lastpx=r["px"], sym=r.get("sym"))
        last[t] = r
    return trades, book


if __name__ == "__main__":
    a = sys.argv[1:]
    lo = a[a.index("--from") + 1] if "--from" in a else "2026-12-04_08"
    hi = a[a.index("--to") + 1] if "--to" in a else "2026-12-04_23"
    from core.backtest import report
    rows = load(lo, hi)
    print("recorder rows %d, coins %d, %s -> %s UTC" % (len(rows), len({r["t"] for r in rows}), lo, hi))
    allt, _ = replay(rows, False)
    print("\nEVERY SIGNAL ($2 flat, %% per trade after costs):")
    for rule in RULES:
        v = [x for x in allt if x["rule"] == rule]
        if v:
            report("  " + rule, [100 * x["net"] for x in v], [x["ts"] // 3600 for x in v], unit="%")
            print("    won %d of %d | rugs %d | exits %s" % (sum(x["net"] > 0 for x in v), len(v), sum(x["how"] == "rug" for x in v),
                                                       {h: sum(x["how"] == h for x in v) for h in ("target", "stop", "time", "rug", "gone")}))
    bt, book = replay(rows, True)
    print("\nTHE $20 BANK REPLAYED ($10 each, 50%% per trade + vault, one at a time):")
    tot = 0
    for rule, b in book.items():
        v = [x for x in bt if x["rule"] == rule]
        tot += b["stack"] + b["vault"]
        print("  %-12s %3d trades, won %3d, rugs %d -> stack $%.2f + vault $%.2f = $%.2f" % (
            rule, len(v), sum(x["net"] > 0 for x in v), sum(x["how"] == "rug" for x in v), b["stack"], b["vault"], b["stack"] + b["vault"]))
    print("  TOTAL $%.2f (started $20.00)" % tot)
    import datetime
    for rule in RULES:                                  # hour-by-hour path of the bank (CT)
        v = sorted([x for x in bt if x["rule"] == rule], key=lambda x: x["exit"])
        s, vault, base, path = 10.0, 0.0, 10.0, {}
        for x in v:
            s += x["stake"] * x["net"]
            if s >= 2 * base:
                vault += s / 2; s /= 2; base = s
            path[datetime.datetime.fromtimestamp(x["exit"]).strftime("%I%p").lstrip("0")] = s + vault
        print("  %s by hour (CT): %s" % (rule, "  ".join("%s $%.0f" % kv for kv in path.items())))
