"""MEME-COIN SCALP PAPER ARENA (user 12/4: "be a degenerate then and fast trade meme coins in seconds ... on paper").
Solana meme coins, DexScreener free API (no key), price polled every ~10 seconds. PAPER ONLY: no wallet, no keys, no orders.
Pre-declared in results/sweep_log.csv (MC-1..MC-3) BEFORE the first paper trade. Long only (a DEX has no short side).

Each bot: $1,000 paper, $20 per trade (2% -- a rug can take the whole position, so the position IS the risk).
Cost per side: 1.25% (DEX fee + slippage + priority fee) + price impact (trade size / pool liquidity). ~2.5%+ round trip.
  MC-1 pump_follow : 5-min move >= +15%, buys >= 1.3x sells (and >= 50), pool >= $15k  -> buy.   exit +25% / -12% / 10 min
  MC-2 dip_bounce  : 5-min move <= -20%, pair older than 30 min, pool >= $15k and >= 70% of its peak (not a rug) -> buy.
                     exit +15% / -12% / 10 min
  MC-3 fresh_boost : token just showed up in DexScreener's paid-boost feed, pool >= $10k -> buy at the first price seen.
                     exit +30% / -20% / 30 min
Exits fill at the first OBSERVED price past the level (a 10-second gap fills worse, as it would live). Rug rules: pool down 70% from
entry or the pair missing from the API for 2+ minutes -> closed at -100%. One position per token per rule, 10-min cooldown after.
    python -m strategies.meme_scalp run --minutes 330     # the GitHub loop
    python -m strategies.meme_scalp status
"""
import datetime, gzip, json, os, sys, time
import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(HERE, "results", "meme_scalp.jsonl")
SNAP = os.path.join(HERE, "collected", "meme")
API = "https://api.dexscreener.com"
H = {"User-Agent": "Mozilla/5.0"}
BANK, SIZE, COST = 1000.0, 20.0, 0.0125
RULES = {"pump_follow": (0.25, 0.12, 600), "dip_bounce": (0.15, 0.12, 600), "fresh_boost": (0.30, 0.20, 1800)}
MOON = {"pump_moon": ("pump_follow", 2.0, 0.12, 300), "dip_moon": ("dip_bounce", 2.0, 0.12, 300),    # user 12/4: take profit +200%
        "boost_moon": ("fresh_boost", 2.0, 0.20, 300)}                                               # (MC-1m..3m, --fast only)
WATCH_SECS, POLL, COOLDOWN, GONE = 3 * 3600, 10, 600, 120
SNAP_FMT = "%Y-%m-%d"  # --record: one file per UTC hour (so hourly commits never rewrite old files)
SNAP_EVERY = 60      # seconds between research snapshots per token (--record: 10)
MAXHOLD = 10 ** 9   # --fast: every rule capped at 5 min (MC-1f..3f)
WIDE = False        # --fast 12/4: also watch GeckoTerminal's 5-min trending + new Solana pools and DexScreener ads (MC-*w)
LOOSE = {"pump_loose": (0.20, 0.12, 300), "dip_loose": (0.12, 0.12, 300)}   # MC-4/MC-5 (--fast only): looser triggers
# 12/4 LINES (MC-6..11, --fast): six ways to trade the same coins at once. Value: (take profit, stop, max hold secs).
LINES = {"hold_long": (1.00, 0.35, 1800),      # dip entry, hold up to 30 min, wide stop
         # "scalp_tick": (0.06, 0.05, 60),     # KILLED 12/4 (user): 46 trades, won 13, -2.6%/trade -- fees eat a +6% target. Was: in and out: price +4% in the last 20-40 s with buyers ahead -> +6% / -5% / 60 s
         "dip_2min": (0.25, 0.12, 300),        # dip entry, bail at 2 min if not up 5%+
         "dip_trail": (5.00, 0.12, 600),       # dip entry, no fixed target: once +15%, sell on a 10% pullback from the peak
         "trend_pullback": (0.20, 0.12, 300),  # 'the graph before': coin up 50%+ this hour, now down 10%+ in 5 min -> buy the dip in the run
         "breakout_3m": (0.20, 0.10, 300)}     # 'the graph before': price clears its own 3-min high, 5m up 5%+, buyers ahead
# 12/4 SAFE lines (MC-13, user: "filter better coins without it rugging fast"): the base rule PLUS pair >= 2h old, not a Meteora pool,
# pool >= $20k and >= 90% of its watched peak (no drain under way); exit at once if the pool drops 20% below its level at entry.
SAFE = {"safe_pump_follow": (0.25, 0.12, 300), "safe_pump_loose": (0.20, 0.12, 300), "safe_dip_bounce": (0.15, 0.12, 300),
        "safe_breakout_3m": (0.20, 0.10, 300), "safe_hold_long": (1.00, 0.35, 1800)}
LIMIT = {"pump_limit": (0.25, 0.12, 300)}   # MC-12: pump_follow signal -> paper buy 5% below, 2 min to fill, exits from the fill
SKIP = {"So11111111111111111111111111111111111111112", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"}


def get(path):
    for k in range(3):
        try:
            r = requests.get(API + path, headers=H, timeout=15)
            if r.status_code == 429:
                time.sleep(5 + 5 * k); continue
            return r.json()
        except (requests.RequestException, ValueError):
            time.sleep(2 + 2 * k)
    return None


def num(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


class Book:
    """User 12/4 '$20 overnight' paper bankroll (MC-14): $10 sub-stack per rule, 50% of the sub-stack per trade, one trade at a time per
    rule, and every time a sub-stack doubles half of it goes to that rule's VAULT (never traded again). State survives restarts."""
    PATH = os.path.join(HERE, "results", "meme_bank3_state.json")   # bank 3 (12/4 ~02:50): follow + quick; banks 1-2 files kept   # 12/4 02:55: bank 2 (moon swapped for pump_quick); bank 1 file kept

    def __init__(self, rules, start=20.0):
        self.st = json.load(open(self.PATH)) if os.path.exists(self.PATH) else {
            "started": int(time.time()), "subs": {r: {"stack": start / len(rules), "vault": 0.0, "base": start / len(rules)} for r in rules}}
        self.live = {}                          # key -> stake $

    def can(self, rule):
        return rule in self.st["subs"] and not any(k[0] == rule for k in self.live) and self.st["subs"][rule]["stack"] >= 0.05

    def open(self, key):
        self.live[key] = round(0.5 * self.st["subs"][key[0]]["stack"], 6)
        return self.live[key]

    def close(self, key, net_pct):
        stake = self.live.pop(key, None)
        if stake is None:
            return None
        sb = self.st["subs"][key[0]]; pnl = stake * net_pct / 100
        sb["stack"] += pnl
        if sb["stack"] >= 2 * sb["base"]:
            sb["vault"] += sb["stack"] / 2; sb["stack"] /= 2; sb["base"] = sb["stack"]
            try:
                from core.notify import send
                send("EXIT", "meme $20 paper: %s stack doubled -> $%.2f locked in the vault" % (key[0], sb["stack"]))
            except Exception:
                pass
        self.save()
        return stake, pnl

    def total(self):
        return sum(v["stack"] + v["vault"] for v in self.st["subs"].values())

    def line(self):
        return " | ".join("%s stack $%.2f vault $%.2f" % (r, v["stack"], v["vault"]) for r, v in self.st["subs"].items()) +             " | TOTAL $%.2f (started $20)" % self.total()

    def save(self):
        json.dump(self.st, open(self.PATH, "w"), indent=1)


class Arena:
    def __init__(self, ex=None, book=None):
        self.ex, self.book, self.last_ping = ex, book, time.time()           # strategies.meme_live.Executor (shadow quotes / live swaps) or None
        self.watch = {}        # token -> {"added": ts, "boost": bool, "peak_liq": x, "last_seen": ts}
        self.open = {}         # (rule, token) -> position
        self.cool = {}         # (rule, token) -> ts allowed again
        self.seen_boosts = set()
        self.last_disc = 0
        self.last_snap = {}
        self.hist = {}         # token -> [(ts, px)] last 10 min of our own polls
        self.entries_on = True
        self.pending = {}      # (rule, token) -> {"limit": px, "until": ts, "sym": s}

    def discover(self, now):
        first = not self.seen_boosts
        for path, boost in (("/token-profiles/latest/v1", False), ("/token-boosts/latest/v1", True), ("/token-boosts/top/v1", False)):
            for x in get(path) or []:
                if not isinstance(x, dict) or x.get("chainId") != "solana":
                    continue
                t = x.get("tokenAddress")
                new_boost = boost and t not in self.seen_boosts and not first     # first sweep = old boosts, not "just paid"
                if boost:
                    self.seen_boosts.add(t)
                w = self.watch.setdefault(t, {"added": now, "boost": False, "peak_liq": 0.0, "last_seen": now})
                w["boost"] = w["boost"] or new_boost
                w["added"] = max(w["added"], now) if new_boost else w["added"]
        if WIDE:
            for x in get("/ads/latest/v1") or []:
                if isinstance(x, dict) and x.get("chainId") == "solana" and x.get("tokenAddress"):
                    self.watch.setdefault(x["tokenAddress"], {"added": now, "boost": False, "peak_liq": 0.0, "last_seen": now})
            for path in ("trending_pools?duration=5m&page=1", "trending_pools?duration=5m&page=2", "trending_pools?duration=5m&page=3",
                         "new_pools?page=1", "new_pools?page=2"):
                try:
                    d = requests.get("https://api.geckoterminal.com/api/v2/networks/solana/" + path,
                                     headers={**H, "Accept": "application/json"}, timeout=15).json().get("data") or []
                except (requests.RequestException, ValueError):
                    d = []
                for x in d:
                    t = (((x.get("relationships") or {}).get("base_token") or {}).get("data") or {}).get("id", "").replace("solana_", "")
                    if t and t not in SKIP:
                        w = self.watch.setdefault(t, {"added": now, "boost": False, "peak_liq": 0.0, "last_seen": now})
                        w["added"] = max(w["added"], now) if "trending" in path else w["added"]   # still trending -> keep watching
        for t in [t for t, w in self.watch.items() if now - w["added"] > WATCH_SECS and not any(k[1] == t for k in self.open)]:
            del self.watch[t]

    def quotes(self):
        from concurrent.futures import ThreadPoolExecutor
        toks, out = list(self.watch), {}
        with ThreadPoolExecutor(6) as ex:
            pages = list(ex.map(lambda i: get("/tokens/v1/solana/" + ",".join(toks[i:i + 30])) or [], range(0, len(toks), 30)))
        for pg in pages:
            for p in pg:
                if not isinstance(p, dict):
                    continue
                t = (p.get("baseToken") or {}).get("address")
                liq = num((p.get("liquidity") or {}).get("usd"))
                if t in self.watch and (t not in out or liq > out[t]["liq"]):        # the token's deepest pool
                    m5 = (p.get("txns") or {}).get("m5") or {}
                    out[t] = dict(px=num(p.get("priceUsd")), liq=liq, ch5=num((p.get("priceChange") or {}).get("m5")) / 100,
                                  ch1=num((p.get("priceChange") or {}).get("h1")) / 100, buys=int(num(m5.get("buys"))), sells=int(num(m5.get("sells"))), sym=(p.get("baseToken") or {}).get("symbol"),
                                  created=num(p.get("pairCreatedAt")) / 1000, dex=p.get("dexId"), pair=p.get("pairAddress"),
                                  quote=(p.get("quoteToken") or {}).get("address"), vol5=num((p.get("volume") or {}).get("m5")))
        return out

    def signal(self, rule, t, q, now):
        if rule in SAFE:
            w = self.watch[t]
            if (now - q["created"] < 7200 or q.get("dex") == "meteora" or q["liq"] < 20000 or q["liq"] < 0.9 * w["peak_liq"]):
                return False
            rule = rule[5:]
        rule = MOON[rule][0] if rule in MOON else ("pump_follow" if (rule in LIMIT or rule == "pump_quick") else rule)
        w = self.watch[t]
        if q["px"] <= 0:
            return False
        dip = q["liq"] >= 15000 and q["ch5"] <= -0.20 and now - q["created"] >= 1800 and q["liq"] >= 0.7 * w["peak_liq"]
        if rule in ("hold_long", "dip_2min", "dip_trail"):
            return dip
        h = self.hist.get(t, [])
        if rule == "scalp_tick":
            old = [x for ts, x in h if 20 <= now - ts <= 40]
            return bool(old) and q["liq"] >= 15000 and q["px"] / old[0] - 1 >= 0.04 and q["buys"] >= q["sells"]
        if rule == "trend_pullback":
            return (q["liq"] >= 15000 and q["ch1"] >= 0.50 and q["ch5"] <= -0.10 and now - q["created"] >= 1800
                    and q["liq"] >= 0.7 * w["peak_liq"])
        if rule == "breakout_3m":
            prior = [x for ts, x in h if 3 < now - ts <= 180]
            return (bool(h) and now - h[0][0] >= 180 and q["liq"] >= 15000 and q["px"] > max(prior) and q["ch5"] >= 0.05
                    and q["buys"] >= q["sells"])
        if rule == "pump_loose":
            return q["liq"] >= 10000 and q["ch5"] >= 0.10 and q["buys"] >= 30 and q["buys"] >= 1.2 * max(q["sells"], 1)
        if rule == "dip_loose":
            return (q["liq"] >= 10000 and q["ch5"] <= -0.15 and now - q["created"] >= 1800 and q["liq"] >= 0.7 * w["peak_liq"])
        if rule == "pump_follow":
            return q["liq"] >= 15000 and q["ch5"] >= 0.15 and q["buys"] >= 50 and q["buys"] >= 1.3 * max(q["sells"], 1)
        if rule == "dip_bounce":
            return (q["liq"] >= 15000 and q["ch5"] <= -0.20 and now - q["created"] >= 1800 and q["liq"] >= 0.7 * w["peak_liq"])
        if rule == "fresh_boost":
            return w["boost"] and now - w["added"] <= 120 and q["liq"] >= 10000
        return False

    def close(self, key, now, px, how, q=None):
        p = self.open.pop(key)
        gross = px / p["entry"] - 1 if how != "rug" else -1.0
        net = (1 + gross) * (1 - p["exit_cost"]) * (1 - p["entry_cost"]) - 1 if how != "rug" else -1.0
        bk = self.book.close(key, round(100 * net, 2)) if self.book else None
        row = dict(rule=key[0], token=key[1], sym=p["sym"], entry_ts=p["ts"], exit_ts=int(now), entry=p["entry"], exit=px, how=how,
                   move_pct=round(100 * gross, 2), net_pct=round(100 * net, 2), pnl=round(SIZE * net, 2), liq_entry=p["liq"],
                   peak_pct=round(100 * (p.get("peak", p["entry"]) / p["entry"] - 1), 2), universe="wide" if WIDE else "feeds", mode="PAPER", tag="STRATEGY")
        if bk:
            row.update(stake=round(bk[0], 4), book_pnl=round(bk[1], 4), book_total=round(self.book.total(), 4))
        with open(LOG, "a") as f:
            f.write(json.dumps(row) + "\n")
        self.cool[key] = now + COOLDOWN
        if self.ex:
            self.ex.on_exit(key, px, how, net=row["net_pct"])
        print(time.strftime("%H:%M:%S"), "EXIT ", key[0], p["sym"], how, "%+.1f%%" % row["net_pct"], flush=True)

    def step(self, now):
        if now - self.last_disc >= 60:
            self.discover(now); self.last_disc = now
        qs = self.quotes()
        if self.ex is not None and hasattr(self.ex, "on_quotes"):
            self.ex.on_quotes(qs, now)
        snaps = []                                                          # 12/4: one gzip write per poll (per-row writes didn't compress)
        for t, q in qs.items():
            h = self.hist.setdefault(t, [])
            q["jump"] = (q["px"] / h[-1][1] - 1) if h and h[-1][1] > 0 and q["px"] > 0 else None   # move since our last poll
            if q["px"] > 0 and (q["jump"] is None or abs(q["jump"]) <= 0.40):
                h.append((now, q["px"]))
            while h and now - h[0][0] > 600:
                h.pop(0)
            w = self.watch[t]; w["last_seen"] = now; w["peak_liq"] = max(w["peak_liq"], q["liq"])
            if now - self.last_snap.get(t, 0) >= SNAP_EVERY:                  # research snapshot per token
                self.last_snap[t] = now
                snaps.append(json.dumps(dict(ts=int(now), t=t, **{k: q.get(k) for k in ("sym", "px", "liq", "ch5", "ch1", "buys", "sells", "vol5", "created", "dex")})))
        if snaps:
            os.makedirs(SNAP, exist_ok=True)
            with gzip.open(os.path.join(SNAP, datetime.datetime.now(datetime.timezone.utc).strftime(SNAP_FMT) + ".jsonl.gz"), "at") as f:
                f.write("\n".join(snaps) + "\n")
        for key, o in list(self.pending.items()):                             # resting paper limit buys
            q = qs.get(key[1])
            if now > o["until"]:
                del self.pending[key]; continue
            if q and q["px"] > 0 and q["jump"] is not None and abs(q["jump"]) <= 0.40 and q["px"] <= o["limit"]:
                c = COST + SIZE / max(q["liq"], 1)                            # traded through the limit -> filled AT the limit
                self.open[key] = dict(ts=int(now), entry=o["limit"], liq=q["liq"], sym=o["sym"], entry_cost=c, exit_cost=c)
                if self.ex:
                    self.ex.on_entry(key, o["limit"], o["sym"])
                del self.pending[key]
                print(time.strftime("%H:%M:%S"), "FILL ", key[0], o["sym"], "limit %.8g" % o["limit"], flush=True)
        for key, p in list(self.open.items()):                                # exits first
            tp, sl, mx = RULES[key[0]]; q = qs.get(key[1])
            if q is not None and q["jump"] is not None and abs(q["jump"]) > 0.40 and q["liq"] >= 0.3 * p["liq"]:
                continue                                                      # one-poll 40%+ jump on an intact pool = bad print, wait
            if q is not None and q["px"] > 0:
                p["peak"] = max(p.get("peak", p["entry"]), q["px"])
            if q is None or q["px"] <= 0:
                if now - self.watch.get(key[1], {}).get("last_seen", now) >= GONE:
                    self.close(key, now, 0.0, "rug")
                continue
            r = q["px"] / p["entry"] - 1
            p["exit_cost"] = COST + SIZE / max(q["liq"], 1)
            if q["liq"] < 0.3 * p["liq"]:
                self.close(key, now, q["px"], "rug")
            elif key[0] in SAFE and q["liq"] < 0.8 * p["liq"]:
                self.close(key, now, q["px"], "pool_drop")                    # liquidity leaving -> get out before the full rug
            elif r <= -sl:
                self.close(key, now, q["px"], "stop")
            elif r >= tp:
                self.close(key, now, q["px"], "target")
            elif key[0] == "dip_trail" and p["peak"] / p["entry"] - 1 >= 0.15 and q["px"] <= 0.90 * p["peak"]:
                self.close(key, now, q["px"], "trail")
            elif key[0] == "dip_2min" and now - p["ts"] >= 120 and r < 0.05:
                self.close(key, now, q["px"], "notup")
            elif now - p["ts"] >= (mx if (key[0] in LINES or key[0] in SAFE) else min(mx, MAXHOLD)):
                self.close(key, now, q["px"], "time")
        for t, q in qs.items():                                               # then entries
            if not self.entries_on or q["jump"] is None or abs(q["jump"]) > 0.25:
                continue                                                      # need a prior poll, and no glitchy one-poll jump
            for rule in RULES:
                key = (rule, t)
                if key in self.open or key in self.pending or self.cool.get(key, 0) > now or not self.signal(rule, t, q, now):
                    continue
                if self.book and not self.book.can(rule):
                    continue
                if rule in LIMIT:
                    self.pending[key] = dict(limit=0.95 * q["px"], until=now + 120, sym=q["sym"])
                    self.cool[key] = now + 120
                    continue
                c = COST + (self.book.open(key) if self.book else SIZE) / max(q["liq"], 1)
                self.open[key] = dict(ts=int(now), entry=q["px"], liq=q["liq"], sym=q["sym"], entry_cost=c, exit_cost=c)
                if rule in ("fresh_boost", "boost_moon") and all((r, t) in self.open for r in RULES if "boost" in r):
                    self.watch[t]["boost"] = False
                if self.ex:
                    self.ex.on_entry(key, q["px"], q["sym"], pair=q.get("pair"))
                print(time.strftime("%H:%M:%S"), "ENTRY", rule, q["sym"], "px %.8g liq $%.0f 5m %+.0f%%" % (q["px"], q["liq"], 100 * q["ch5"]), flush=True)

    def run(self, minutes):
        end = time.time() + 60 * minutes
        hard = end + max([mx for _, _, mx in RULES.values()] or [0]) + 120
        if self.book:
            try:
                from core.notify import send
                send("SIGNAL", "meme $20 paper run started: " + self.book.line())
            except Exception:
                pass            # entries stop at `end`; holds finish on their own clock
        while time.time() < end or (self.open and time.time() < hard):
            if time.time() >= end and self.entries_on:
                self.entries_on = False
                print(time.strftime("%H:%M:%S"), "entry window closed -- letting %d open trades finish" % len(self.open), flush=True)
            t0 = time.time()
            try:
                self.step(t0)
            except Exception as e:                                            # one bad response never kills the run
                print("error:", e, flush=True)
            if self.book and time.time() - self.last_ping >= 3600:            # hourly phone update
                self.last_ping = time.time()
                try:
                    from core.notify import send
                    send("DAILY", "meme $20 paper (hourly): " + self.book.line())
                except Exception:
                    pass
            time.sleep(max(0.0, POLL - (time.time() - t0)))
        for key, p in list(self.open.items()):                                # run over: close at the last price (no dangling)
            q = self.quotes().get(key[1])
            self.close(key, time.time(), q["px"], "end") if q and q["px"] > 0 else self.close(key, time.time(), 0.0, "rug")


def status():
    import numpy as np
    rows = [r for r in (json.loads(x) for x in open(LOG)) if r.get("tag") == "STRATEGY"] if os.path.exists(LOG) else []
    print("MEME SCALP PAPER ($%.0f/trade, $%.0f per bot, ~2.5%%+ round-trip cost): %d trades" % (SIZE, BANK, len(rows)))
    for rule in RULES:
        v = [r["net_pct"] for r in rows if r["rule"] == rule]
        if v:
            t = np.mean(v) / (np.std(v, ddof=1) / len(v) ** 0.5) if len(v) > 1 and np.std(v) > 0 else 0
            print("  %-12s n=%4d  won %3d  avg %+6.2f%%/trade  t %+.2f  P&L $%+8.2f  rugs %d" % (
                rule, len(v), sum(x > 0 for x in v), np.mean(v), t, sum(r["pnl"] for r in rows if r["rule"] == rule),
                sum(r["how"] == "rug" for r in rows if r["rule"] == rule)))
    print("  total P&L $%+.2f" % sum(r["pnl"] for r in rows))
    if rows:                                     # what-if only, NOT the sizing: the whole bankroll rolled into every trade in order
        b, free, k = BANK, 0, 0
        for r in sorted(rows, key=lambda r: (r["entry_ts"], r["exit_ts"])):
            if r["entry_ts"] >= free:                                     # one trade at a time: the whole roll is in it
                b *= 1 + r["net_pct"] / 100; free = r["exit_ts"]; k += 1
        print("  what-if ALL-IN, one trade at a time (%d of %d trades fit): $%.0f -> $%.2f" % (k, len(rows), BANK, b))
        print("  DEGEN $20 per line: ALL-IN one trade at a time | 10% of the stack on every trade (rugs = -100% of that trade):")
        for rule in RULES:
            v = sorted([r for r in rows if r["rule"] == rule], key=lambda r: (r["entry_ts"], r["exit_ts"]))
            b, free, k = 20.0, 0, 0
            for r in v:
                if r["entry_ts"] >= free:
                    b *= 1 + r["net_pct"] / 100; free = r["exit_ts"]; k += 1
            b10 = 20.0
            for r in sorted(v, key=lambda r: r["exit_ts"]):
                b10 *= 1 + 0.10 * r["net_pct"] / 100
            stk, vault, base, free2 = 20.0, 0.0, 20.0, 0          # user 12/4 VAULT plan: half the stack per trade, one at a time,
            for r in v:                                         # lock half into the vault every time the stack doubles
                if r["entry_ts"] >= free2 and stk >= 0.5:
                    stk *= 1 + 0.5 * r["net_pct"] / 100; free2 = r["exit_ts"]
                    if stk >= 2 * base:
                        vault += stk / 2; stk /= 2; base = stk
            if v:
                print("    %-15s all-in %3d trades -> $%7.2f | 10%%/trade %3d trades -> $%6.2f | 50%%+vault -> $%.2f (vault $%.2f)" % (
                    rule, k, b, len(v), b10, stk + vault, vault))


def banks(log):
    """User 12/4 scoreboard: every line as its own $20 bank -- 50% of the stack per trade, one trade at a time, half to a vault at every
    double, REBUY a fresh $20 after a bust (busts counted). Built from the logged signals in order (= what a live bank would have taken)."""
    import numpy as np
    rows = [r for r in (json.loads(x) for x in open(log)) if r.get("tag") == "STRATEGY"] if os.path.exists(log) else []
    bs = Book.PATH
    if os.path.exists(bs):
        st = json.load(open(bs)); tot = sum(v["stack"] + v["vault"] for v in st["subs"].values())
        print("THE REAL TEST -- $20 PAPER BANK ($10 pump_follow +25%% / $10 pump_quick +15%%, running since %s CT):" % datetime.datetime.fromtimestamp(st["started"]).strftime("%m-%d %H:%M"))
        for r, v in st["subs"].items():
            print("   %-12s stack $%.2f  vault $%.2f" % (r, v["stack"], v["vault"]))
        print("   TOTAL $%.2f  (started $20.00, %+.0f%%)" % (tot, 100 * (tot / 20 - 1)))
        print()
    print("EVERY LINE AS ITS OWN $20 BANK (50%% per trade + vault, rebuy $20 on a bust) -- %s, %d signals" % (os.path.basename(log), len(rows)))
    print("  %-17s %6s %5s %6s %8s %9s %8s %6s %11s" % ("line", "trades", "won", "rugs", "stack", "vault", "total", "busts", "NET MADE"))
    out = []
    for rule in sorted({r["rule"] for r in rows}):
        v = sorted([r for r in rows if r["rule"] == rule], key=lambda r: (r["entry_ts"], r["exit_ts"]))
        stk, vault, base, free, busts, n, won, rugs = 20.0, 0.0, 20.0, 0, 0, 0, 0, 0
        for r in v:
            if r["entry_ts"] < free:
                continue
            free = r["exit_ts"]; n += 1; won += r["net_pct"] > 0; rugs += r["how"] == "rug"
            stk *= 1 + 0.5 * r["net_pct"] / 100
            if stk >= 2 * base:
                vault += stk / 2; stk /= 2; base = stk
            if stk < 0.50:                                   # busted -> rebuy a fresh $20 (the vault stays)
                busts += 1; stk, base = 20.0, 20.0
        made = stk + vault - 20.0 * (1 + busts)
        out.append((made, rule, n, won, rugs, stk, vault, stk + vault, busts))
    for made, rule, n, won, rugs, stk, vault, tot, busts in sorted(out, reverse=True):
        print("  %-17s %6d %5d %6d %8.2f %9.2f %8.2f %6d %+11.2f" % (rule, n, won, rugs, stk, vault, tot, busts, made))
    print("  NET MADE = stack + vault - every $20 put in (first $20 + one per bust)")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")    # 12/4: emoji coin names crashed a print on Windows
    a = sys.argv[1:]
    if "--fast" in a:                            # user 12/4: $100, in and out in seconds, max hold 5 min, 3-second polls
        LOG = os.path.join(HERE, "results", "meme_fast.jsonl")
        BANK, SIZE, POLL, MAXHOLD, COOLDOWN = 100.0, 2.0, 3, 300, 60
        RULES.update({k: v[1:] for k, v in MOON.items()}); RULES.update(LOOSE)
        WIDE, WATCH_SECS, POLL = True, 3600, 4
        RULES.update(LINES); RULES.update(LIMIT); RULES.update(SAFE)
    if "--record" in a:                          # user 12/4: full-night price recorder for backtesting any rule tomorrow (no trades)
        SNAP, SNAP_EVERY, POLL, WIDE, WATCH_SECS = os.path.join(HERE, "collected", "meme_rec"), 10, 5, True, 3600
        SNAP_FMT = "%Y-%m-%d_%H"
        for k in list(RULES):
            del RULES[k]
    if "--rugwatch" in a:                        # RG-1 (12/4): pump_follow $2 flat on the wide universe + the on-chain rug detector shadowing it
        LOG = os.path.join(HERE, "results", "rug_watch_arena.jsonl")
        BANK, SIZE, POLL, MAXHOLD, COOLDOWN, WIDE, WATCH_SECS = 100.0, 2.0, 4, 300, 60, True, 3600
        for k in list(RULES):
            del RULES[k]
        RULES.update({"pump_follow": (0.25, 0.12, 300)})
    if "--bank20" in a:                          # user 12/4: $20 paper bankroll, pump_follow + pump_moon only, 50% + vault, runs until told
        LOG = os.path.join(HERE, "results", "meme_bank3.jsonl")
        BANK, POLL, MAXHOLD, COOLDOWN, WIDE, WATCH_SECS = 20.0, 4, 300, 60, True, 3600
        for k in list(RULES):
            del RULES[k]
        RULES.update({"pump_follow": (0.25, 0.12, 300), "pump_quick": (0.15, 0.12, 300)})   # user 12/4 ~02:50: the mix, $10 each
        if os.path.exists(os.path.join(HERE, "results", "meme_bank3_STOP")):
            print("STOP file present -- not running"); sys.exit(0)
        if "--at" in a:                          # wait for the start time (US Central), e.g. --at 02:30
            import zoneinfo
            ct = datetime.datetime.now(zoneinfo.ZoneInfo("America/Chicago"))
            hh, mm = map(int, a[a.index("--at") + 1].split(":"))
            go = ct.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if ct < go and not os.path.exists(Book.PATH):
                print("waiting until", go.isoformat()); time.sleep((go - ct).total_seconds())
    if "--log" in a:                             # separate file per runner (GitHub overnight vs local sessions)
        LOG = os.path.join(HERE, "results", a[a.index("--log") + 1])
    if a and a[0] == "banks":                    # python -m strategies.meme_scalp banks [--log meme_night.jsonl]
        banks(os.path.join(HERE, "results", a[a.index("--log") + 1]) if "--log" in a else LOG); sys.exit(0)
    if a and a[0] == "run":
        ex = None
        if "--rugwatch" in a:
            from strategies.rug_watch import RugWatch, DumpBounce, Hooks
            ex = Hooks(RugWatch(), DumpBounce())
        if "--shadow" in a or "--live" in a:     # real Jupiter quotes for the pump lines (shadow) / real swaps (live, user-gated)
            from strategies.meme_live import Executor
            ex = Executor(rules=("pump_follow", "pump_loose", "pump_limit"), live="--live" in a)
        Arena(ex, Book(list(RULES)) if "--bank20" in a else None).run(float(a[a.index("--minutes") + 1]) if "--minutes" in a else 330)
    status()
