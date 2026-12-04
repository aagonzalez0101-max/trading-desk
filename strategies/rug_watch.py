"""RUG DETECTOR (user 12/4: "build the rug detector") -- PAPER, free public Solana RPC, no key.
Why: the pump lines win 65-69% and make +7-9% on trades that don't rug, but 13-16% of entries rug (12/4 replay) -> the whole edge is
lost to rugs. DexScreener's view is ~4 s polls + feed lag. This reads the POOL'S OWN BALANCES on-chain about once a second for the coins
we hold and exits on the first sign of a dump or a drain.
Pre-declared (results/sweep_log.csv RG-1), for every pump_follow entry, side by side with the plain exit (A):
  B = same trade, exits judged on the on-chain pool price every ~1 s:
      DUMP  : pool's token balance up >= 10% vs ~10 s ago (someone sold a big bag into the pool)  -> exit
      DRAIN : pool's SOL balance down >= 25% vs ~10 s ago (liquidity pulled)                        -> exit
      STOP  : on-chain price <= -12% from the on-chain entry price; TARGET +25%; max 5 min          -> exit
  B's fill = the on-chain price at the NEXT read after the trigger (~1 s later, about when a real sell would land), minus 1.25% + 1.25%.
Pool vaults: token accounts owned by the pool (PumpSwap/Orca), else read from the pool record at offsets learned per pool program
(Meteora, Raydium...; results/rug_offsets.json). Pools quoted in SOL only.
    python -m strategies.meme_scalp run --minutes 60 --rugwatch      # arena with the detector (pump_follow, $2 flat)
    python -m strategies.rug_watch                                   # report: A vs B on the same trades
"""
import json, os, threading, time
import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(HERE, "results", "rug_watch.jsonl")
RPC = "https://api.mainnet-beta.solana.com"
WSOL = "So11111111111111111111111111111111111111112"
DUMP, DRAIN, STOP, TARGET, MAXHOLD, LOOK, COST = 0.10, 0.25, 0.12, 0.25, 300, 10, 0.0125


def rpc(method, params, tries=4):
    for k in range(tries):
        try:
            r = requests.post(RPC, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=15).json()
            if "result" in r:
                return r["result"]
            if r.get("error", {}).get("code") == 429:
                time.sleep(1.5 * (k + 1)); continue
            return None
        except (requests.RequestException, ValueError):
            time.sleep(1 + k)
    return None


B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
OFFSETS = os.path.join(HERE, "results", "rug_offsets.json")     # pool program -> byte offsets where its vault addresses sit


def b58(b):
    n = int.from_bytes(b, "big"); out = ""
    while n:
        n, r = divmod(n, 58); out = B58[r] + out
    return "1" * (len(b) - len(b.lstrip(bytes(1)))) + out


def _pick(addrs, mint):
    """Of candidate addresses, return (base_vault, sol_vault) by reading them as token accounts."""
    base = sol = None
    for i in range(0, len(addrs), 100):
        r = rpc("getMultipleAccounts", [addrs[i:i + 100], {"encoding": "jsonParsed"}])
        for a, v in zip(addrs[i:i + 100], (r or {}).get("value") or []):
            try:
                m = v["data"]["parsed"]["info"]["mint"]
            except (TypeError, KeyError):
                continue
            if m == mint and not base:
                base = a
            elif m == WSOL and not sol:
                sol = a
    return (base, sol) if base and sol else None


def vaults(mint, pool):
    """-> (base_vault, sol_vault) or None. 1) token accounts owned by the pool (PumpSwap, Orca); 2) read the pool record and take the
    addresses at the byte offsets learned for that pool program (Meteora, Raydium...); unknown program -> scan every offset once, cache."""
    got = []
    for m in (mint, WSOL):
        r = rpc("getTokenAccountsByOwner", [pool, {"mint": m}, {"encoding": "jsonParsed"}], tries=6)
        v = (r or {}).get("value") or []
        got.append(v[0]["pubkey"] if v else None)
    if all(got):
        return tuple(got)
    import base64
    info = (rpc("getAccountInfo", [pool, {"encoding": "base64"}], tries=6) or {}).get("value")
    if not info:
        return None
    data, prog = base64.b64decode(info["data"][0]), info["owner"]
    cache = json.load(open(OFFSETS)) if os.path.exists(OFFSETS) else {}
    if prog in cache:
        return _pick([b58(data[i:i + 32]) for i in cache[prog] if i + 32 <= len(data)], mint)
    cands = [(i, b58(data[i:i + 32])) for i in range(0, len(data) - 31)]
    hits = []
    for k in range(0, len(cands), 100):                                   # first time for this program: ~len/100 calls
        chunk = cands[k:k + 100]
        r = rpc("getMultipleAccounts", [[c[1] for c in chunk], {"encoding": "jsonParsed"}])
        for (i, a), v in zip(chunk, (r or {}).get("value") or []):
            try:
                if v["data"]["parsed"]["info"]["mint"] in (mint, WSOL):
                    hits.append(i)
            except (TypeError, KeyError):
                pass
        time.sleep(0.15)
    if len(hits) >= 2:
        cache[prog] = hits; json.dump(cache, open(OFFSETS, "w"), indent=1)
        return _pick([b58(data[i:i + 32]) for i in hits], mint)
    return None


def balances(accts):
    """-> {account: ui amount} for token accounts, one RPC call."""
    out = {}
    for i in range(0, len(accts), 100):
        r = rpc("getMultipleAccounts", [accts[i:i + 100], {"encoding": "jsonParsed"}], tries=2)
        for a, v in zip(accts[i:i + 100], (r or {}).get("value") or []):
            try:
                out[a] = float(v["data"]["parsed"]["info"]["tokenAmount"]["uiAmount"] or 0)
            except (TypeError, KeyError):
                pass
    return out


class RugWatch:
    """Hook for strategies.meme_scalp.Arena (same interface as the live Executor)."""

    def __init__(self, rules=("pump_follow",)):
        self.rules, self.pos, self.lock = set(rules), {}, threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()
        print("rug watch: on-chain pool reads ~1/s for", ",".join(sorted(self.rules)), flush=True)

    def on_entry(self, key, px, sym, pair=None, **kw):
        if key[0] in self.rules and pair:
            threading.Thread(target=self._start, args=(key, px, sym, pair), daemon=True).start()

    def _start(self, key, px, sym, pair):
        v = vaults(key[1], pair)
        if not v:
            self._log(dict(event="no_vaults", rule=key[0], mint=key[1], sym=sym)); return
        b = balances(list(v))
        if v[0] not in b or v[1] not in b or not b[v[0]]:
            return
        p0 = b[v[1]] / b[v[0]]
        with self.lock:
            self.pos[key] = dict(sym=sym, pair=pair, v=v, t0=time.time(), p0=p0, dex_px=px, hist=[(time.time(), b[v[0]], b[v[1]])],
                                 trig=None, B=None, A=None)

    def on_exit(self, key, px, how, net=None, **kw):
        with self.lock:
            p = self.pos.get(key)
            if p:
                p["A"] = dict(how=how, net=net, t=time.time())
                self._maybe_done(key)

    def _maybe_done(self, key):
        p = self.pos[key]
        if p["A"] and p["B"]:
            self._log(dict(event="trade", rule=key[0], mint=key[1], sym=p["sym"], A_how=p["A"]["how"], A_net=p["A"]["net"],
                           B_how=p["B"]["how"], B_net=p["B"]["net"], B_secs=round(p["B"]["t"] - p["t0"], 1),
                           A_secs=round(p["A"]["t"] - p["t0"], 1), entry_ts=int(p["t0"])))
            del self.pos[key]

    def _loop(self):
        while True:
            t0 = time.time()
            try:
                with self.lock:
                    live = {k: p for k, p in self.pos.items() if not p["B"]}
                accts = sorted({a for p in live.values() for a in p["v"]})
                b = balances(accts) if accts else {}
                now = time.time()
                with self.lock:
                    for k, p in live.items():
                        bt, st = b.get(p["v"][0]), b.get(p["v"][1])
                        if not bt or st is None:
                            continue
                        price = st / bt
                        if p["trig"]:                                     # fill at the read AFTER the trigger
                            mv = price / p["p0"] - 1
                            p["B"] = dict(how=p["trig"], net=round(100 * ((1 + mv) * (1 - COST) ** 2 - 1), 2), t=now)
                            self._maybe_done(k); continue
                        old = [h for h in p["hist"] if now - h[0] >= LOOK - 2]
                        ref = old[-1] if old else p["hist"][0]
                        mv = price / p["p0"] - 1
                        trig = ("dump" if bt >= (1 + DUMP) * ref[1] else "drain" if st <= (1 - DRAIN) * ref[2] else
                                "stop" if mv <= -STOP else "target" if mv >= TARGET else "time" if now - p["t0"] >= MAXHOLD else None)
                        p["hist"].append((now, bt, st)); p["hist"] = [h for h in p["hist"] if now - h[0] <= 30]
                        if trig:
                            p["trig"] = trig
            except Exception as e:
                print("rug watch error:", e, flush=True)
            time.sleep(max(0.0, 1.0 - (time.time() - t0)))

    def _log(self, row):
        row["ts"] = int(time.time())
        with open(LOG, "a") as f:
            f.write(json.dumps(row) + "\n")


def report():
    import numpy as np
    rows = [json.loads(x) for x in open(LOG)] if os.path.exists(LOG) else []
    tr = [r for r in rows if r["event"] == "trade" and r["A_net"] is not None and r["B_net"] is not None]
    print("RUG DETECTOR (paper): %d paired trades, %d entries with no on-chain vaults found" % (len(tr), sum(r["event"] == "no_vaults" for r in rows)))
    if not tr:
        return
    A = np.array([r["A_net"] for r in tr]); B = np.array([r["B_net"] for r in tr]); d = B - A
    t = d.mean() / (d.std(ddof=1) / len(d) ** 0.5) if len(d) > 1 and d.std() > 0 else 0
    print("  plain exits (A)      avg %+.2f%%/trade  won %d  rugs %d" % (A.mean(), (A > 0).sum(), sum(r["A_how"] == "rug" for r in tr)))
    print("  with detector (B)    avg %+.2f%%/trade  won %d" % (B.mean(), (B > 0).sum()))
    print("  detector minus plain %+.2f%%/trade  t %+.2f" % (d.mean(), t))
    rugs = [r for r in tr if r["A_how"] == "rug"]
    if rugs:
        print("  on the %d plain rugs, the detector got out at avg %+.1f%% (vs -100%%), exits: %s" % (
            len(rugs), np.mean([r["B_net"] for r in rugs]), {h: sum(r["B_how"] == h for r in rugs) for h in ("dump", "drain", "stop", "target", "time")}))
    print("  detector exit reasons:", {h: sum(r["B_how"] == h for r in tr) for h in ("dump", "drain", "stop", "target", "time")})


DB_LOG = os.path.join(HERE, "results", "dump_bounce.jsonl")
DB_N, DB_DUMP, DB_KEEP, DB_DROP, DB_TP, DB_SL, DB_MAX = 30, 0.10, 0.85, 0.08, 0.10, 0.10, 180


class DumpBounce:
    """DB-1 (user 12/4 'test the dump bounce'): a whale dumps into a pool that is NOT being drained -> buy the bounce.
    Watches the 30 busiest SOL-quoted coins (pool >= $15k, pair >= 30 min old) on-chain ~1/s. Trigger: pool token balance +10% vs
    ~10 s ago AND pool SOL >= 85% of ~10 s ago AND on-chain price -8% vs ~10 s ago. Entry = the price at the NEXT read; exits +10% / -10% /
    3 min on the on-chain price, or a drain (SOL -25% vs ~10 s ago). 1.25%/side. Logs results/dump_bounce.jsonl."""

    def __init__(self):
        self.lock, self.watch, self.vcache, self.pos, self.cool, self.want = threading.Lock(), {}, {}, {}, {}, []
        threading.Thread(target=self._loop, daemon=True).start()
        threading.Thread(target=self._resolver, daemon=True).start()
        print("dump bounce: watching up to %d coins on-chain" % DB_N, flush=True)

    def on_quotes(self, qs, now):
        c = [(q.get("vol5") or 0, t, q) for t, q in qs.items() if q.get("pair") and q.get("quote") == WSOL and (q.get("liq") or 0) >= 15000
             and now - (q.get("created") or now) >= 1800]
        c.sort(reverse=True)
        with self.lock:
            self.want = [(t, q["pair"], q.get("sym")) for _, t, q in c[:DB_N]]

    def _resolver(self):
        while True:
            with self.lock:
                want = list(self.want)
            for t, pair, sym in want:
                if t not in self.vcache:
                    self.vcache[t] = vaults(t, pair)
                    self._rebuild(want)                                    # start watching each coin as soon as it resolves
            self._rebuild(want)
            time.sleep(5)

    def _rebuild(self, want):
            with self.lock:
                self.watch = {t: dict(v=self.vcache[t], sym=sym, hist=self.watch.get(t, {}).get("hist", []))
                              for t, _, sym in want if self.vcache.get(t)}
                for t in list(self.pos):                                   # keep watching coins we hold
                    if t not in self.watch and self.vcache.get(t):
                        self.watch[t] = dict(v=self.vcache[t], sym=self.pos[t]["sym"], hist=[])

    def _loop(self):
        while True:
            t0 = time.time()
            try:
                with self.lock:
                    w = dict(self.watch)
                b = balances(sorted({a for x in w.values() for a in x["v"]})) if w else {}
                now = time.time()
                with self.lock:
                    for t, x in w.items():
                        bt, st = b.get(x["v"][0]), b.get(x["v"][1])
                        if not bt or not st:
                            continue
                        px = st / bt
                        h = self.watch.get(t, x)["hist"]
                        old = [e for e in h if now - e[0] >= 8]
                        ref = old[-1] if old else None
                        p = self.pos.get(t)
                        if p:
                            if p.get("pending"):                           # fill at this read
                                p.update(entry=px, pending=False, t_in=now); continue
                            mv = px / p["entry"] - 1
                            drain = ref and st <= 0.75 * ref[2]
                            how = "drain" if drain else "target" if mv >= DB_TP else "stop" if mv <= -DB_SL else "time" if now - p["t_in"] >= DB_MAX else None
                            if how:
                                net = 100 * ((1 + mv) * (1 - COST) ** 2 - 1)
                                with open(DB_LOG, "a") as f:
                                    f.write(json.dumps(dict(mint=t, sym=p["sym"], ts=int(p["t_in"]), secs=round(now - p["t_in"], 1), how=how,
                                                            net=round(net, 2), dump=p["dump"], mode="PAPER", tag="STRATEGY")) + "\n")
                                print(time.strftime("%H:%M:%S"), "DUMP-BOUNCE EXIT", p["sym"], how, "%+.1f%%" % net, flush=True)
                                del self.pos[t]; self.cool[t] = now + 120
                        elif ref and self.cool.get(t, 0) < now and bt >= (1 + DB_DUMP) * ref[1] and st >= DB_KEEP * ref[2] and px <= (1 - DB_DROP) * (ref[2] / ref[1]):
                            self.pos[t] = dict(sym=x["sym"], pending=True, dump=round(bt / ref[1] - 1, 3))
                            print(time.strftime("%H:%M:%S"), "DUMP-BOUNCE ENTRY", x["sym"], "pool tokens +%.0f%%" % (100 * (bt / ref[1] - 1)), flush=True)
                        h.append((now, bt, st))
                        while h and now - h[0][0] > 30:
                            h.pop(0)
                        if t in self.watch:
                            self.watch[t]["hist"] = h
            except Exception as e:
                print("dump bounce error:", e, flush=True)
            time.sleep(max(0.0, 1.0 - (time.time() - t0)))


class Hooks:
    """Fan the arena's hooks out to several watchers."""

    def __init__(self, *hs):
        self.hs = hs

    def __getattr__(self, name):
        def call(*a, **k):
            for h in self.hs:
                if hasattr(h, name):
                    getattr(h, name)(*a, **k)
        return call


def db_report():
    import numpy as np
    rows = [json.loads(x) for x in open(DB_LOG)] if os.path.exists(DB_LOG) else []
    if not rows:
        print("DUMP BOUNCE: no trades yet"); return
    v = np.array([r["net"] for r in rows]); t = v.mean() / (v.std(ddof=1) / len(v) ** 0.5) if len(v) > 1 and v.std() > 0 else 0
    print("DUMP BOUNCE (paper): n=%d won %d avg %+.2f%%/trade t %+.2f | exits %s" % (len(v), (v > 0).sum(), v.mean(), t,
          {h: sum(r["how"] == h for r in rows) for h in ("target", "stop", "time", "drain")}))


if __name__ == "__main__":
    report()
    db_report()
