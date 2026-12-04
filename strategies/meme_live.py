"""MEME LIVE EXECUTOR (user 12/4: "start building the live executor, but we wont go live for a while").
Real Solana swaps through Jupiter's free swap API (lite-api.jup.ag, no key) + the public Solana RPC. Three modes:
  SHADOW (default, no key needed): every time a chosen paper line enters/exits, ask Jupiter for a REAL quote of that exact trade and
          log how it compares with the paper price -> measures what live fills would really cost (results/meme_shadow.jsonl).
  DRY    (key present, live off): builds + signs nothing, prints what it would send.
  LIVE   only when ALL of: guard.json live_enabled=true (the USER flips it), --live on the command line, SOLANA_BOT_KEY in .env,
          and guard.allow("LIVE", stake) passes (2% per trade / -6% day unless the user changes guard.json).
Safety before every buy (live and shadow): the coin's mint has no freeze authority (else the dev can freeze your tokens = can't sell)
and no mint authority (dev can print more), a SELL route exists, and the quoted buy->sell round trip loses < 6% (honeypot / tax check).
Vault: after a sell, if the trading stack has doubled since the last skim, half goes to SOLANA_VAULT_ADDRESS (a wallet the bot has
no key for). .env names: SOLANA_BOT_KEY (base58 secret, never printed), SOLANA_VAULT_ADDRESS, optional SOLANA_RPC.
    python -m strategies.meme_live check <mint>        # run the safety checks + a round-trip quote for $2 on one coin
    python -m strategies.meme_live wallet              # balances (needs SOLANA_BOT_KEY)
UNTESTED WITH REAL MONEY. First live run = $1-2 trades to measure real costs before any sizing up.
"""
import base64, json, os, sys, time
import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHADOW_LOG = os.path.join(HERE, "results", "meme_shadow.jsonl")
STATE = os.path.join(HERE, "results", "meme_live_state.json")
JUP = "https://lite-api.jup.ag/swap/v1"
SOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SLIP_BPS, MAX_RT_LOSS, LAMPORTS = 500, 0.06, 1_000_000_000


def env():
    out = {}
    p = os.path.join(HERE, ".env")
    if os.path.exists(p):
        for line in open(p):
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.strip().split("=", 1); out[k.strip()] = v.strip()
    return out


def rpc_url():
    return env().get("SOLANA_RPC") or "https://api.mainnet-beta.solana.com"


def rpc(method, params):
    for k in range(3):
        try:
            r = requests.post(rpc_url(), json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=20).json()
            if "error" in r:
                raise RuntimeError(r["error"])
            return r["result"]
        except (requests.RequestException, ValueError):
            time.sleep(1 + k)
    raise RuntimeError("rpc %s failed" % method)


def quote(inp, out, amount):
    r = requests.get(JUP + "/quote", params={"inputMint": inp, "outputMint": out, "amount": int(amount), "slippageBps": SLIP_BPS},
                     timeout=15)
    j = r.json()
    if r.status_code != 200 or "outAmount" not in j:
        raise RuntimeError("no route: %s" % str(j)[:120])
    return j


def sol_usd():
    return int(quote(SOL, USDC, LAMPORTS // 10)["outAmount"]) / 1e6 * 10


def decimals(mint):
    return rpc("getAccountInfo", [mint, {"encoding": "jsonParsed"}])["value"]["data"]["parsed"]["info"]["decimals"]


def safety(mint, usd=2.0):
    """-> (ok, why, info). Mint authorities + a real buy->sell round-trip quote for `usd`."""
    try:
        info = rpc("getAccountInfo", [mint, {"encoding": "jsonParsed"}])["value"]["data"]["parsed"]["info"]
    except Exception as e:
        return False, "mint lookup failed: %s" % e, {}
    if info.get("freezeAuthority"):
        return False, "freeze authority set (dev can freeze holders = honeypot risk)", info
    if info.get("mintAuthority"):
        return False, "mint authority set (dev can print supply)", info
    try:
        lam = int(usd / sol_usd() * LAMPORTS)
        qb = quote(SOL, mint, lam)
        qs = quote(mint, SOL, int(qb["outAmount"]))
    except Exception as e:
        return False, "quote failed: %s" % e, info
    rt = 1 - int(qs["outAmount"]) / lam
    info = dict(info, roundtrip_loss=round(rt, 4), buy_impact=float(qb.get("priceImpactPct") or 0), lamports=lam, buy_quote=qb)
    if rt > MAX_RT_LOSS:
        return False, "round trip loses %.1f%% (> %.0f%%: tax/honeypot/thin)" % (100 * rt, 100 * MAX_RT_LOSS), info
    return True, "ok (round trip -%.2f%%)" % (100 * rt), info


class Executor:
    """Plugged into strategies.meme_scalp.Arena for the chosen lines. Never raises into the trading loop."""

    def __init__(self, rules=("pump_follow",), live=False, usd=2.0):
        from concurrent.futures import ThreadPoolExecutor
        self.rules, self.usd, self.pool = set(rules), usd, ThreadPoolExecutor(2)
        e = env()
        self.has_key = bool(e.get("SOLANA_BOT_KEY"))
        from core import guard
        self.live = bool(live and self.has_key and guard.cfg().get("live_enabled"))
        self.mode = "LIVE" if self.live else ("DRY" if live else "SHADOW")
        self.pos = {}
        print("meme executor: %s for %s, $%.2f/trade" % (self.mode, ",".join(sorted(self.rules)), usd), flush=True)

    # ---- hooks called by the arena (run in a thread so 4-second polling never waits on the network) ----
    def on_entry(self, key, paper_px, sym, **kw):
        if key[0] in self.rules:
            self.pool.submit(self._entry, key, paper_px, sym)

    def on_exit(self, key, paper_px, how, **kw):
        if key[0] in self.rules:
            self.pool.submit(self._exit, key, paper_px, how)

    def _log(self, row):
        row["mode"] = self.mode; row["ts"] = int(time.time())
        with open(SHADOW_LOG, "a") as f:
            f.write(json.dumps(row) + "\n")

    def _entry(self, key, paper_px, sym):
        try:
            mint = key[1]
            ok, why, info = safety(mint, self.usd)
            if not ok:
                self._log(dict(event="skip", rule=key[0], mint=mint, sym=sym, why=why)); return
            dec = decimals(mint); qb = info["buy_quote"]
            got = int(qb["outAmount"]) / 10 ** dec
            fill_px = self.usd / got if got else None                    # $ per token the real swap would give
            row = dict(event="entry", rule=key[0], mint=mint, sym=sym, paper_px=paper_px, quote_px=fill_px,
                       entry_gap=round(fill_px / paper_px - 1, 4) if fill_px and paper_px else None, roundtrip=info["roundtrip_loss"])
            if self.live:
                from core import guard, ledger
                ok, gwhy = guard.allow("LIVE", self.usd, strategy="meme_" + key[0])
                if not ok:
                    row.update(event="blocked", why=gwhy); self._log(row); return
                sig, amt = self._swap(qb)
                row.update(sig=sig, tokens_raw=amt)
                tid = ledger.open_trade("LIVE", "STRATEGY", "meme_" + key[0], "solana", sym, "LONG", amt / 10 ** dec, fill_px, self.usd,
                                        note=mint)
                self.pos[key] = dict(tid=tid, raw=amt, dec=dec, usd=self.usd)
            else:
                self.pos[key] = dict(raw=int(qb["outAmount"]), dec=dec, usd=self.usd)
            self._log(row)
        except Exception as e:
            self._log(dict(event="error", rule=key[0], mint=key[1], where="entry", err=str(e)[:200]))

    def _exit(self, key, paper_px, how):
        p = self.pos.pop(key, None)
        if not p:
            return
        try:
            qs = quote(key[1], SOL, p["raw"])
            usd_back = int(qs["outAmount"]) / LAMPORTS * sol_usd()
            row = dict(event="exit", rule=key[0], mint=key[1], how=how, paper_px=paper_px, usd_in=p["usd"], usd_back=round(usd_back, 4),
                       real_net=round(usd_back / p["usd"] - 1, 4))
            if self.live:
                from core import ledger
                sig, lam = self._swap(qs)
                usd_back = lam / LAMPORTS * sol_usd()
                row.update(sig=sig, usd_back=round(usd_back, 4), real_net=round(usd_back / p["usd"] - 1, 4))
                ledger.close_trade(p["tid"], exit=usd_back, net=usd_back - p["usd"], note=how)
                self._vault()
            self._log(row)
        except Exception as e:
            self._log(dict(event="error", rule=key[0], mint=key[1], where="exit", err=str(e)[:200]))

    # ---- the only code that touches real money ----
    def _keypair(self):
        from solders.keypair import Keypair                              # pip install solders (only needed live)
        return Keypair.from_base58_string(env()["SOLANA_BOT_KEY"])

    def _send(self, tx_b64):
        sig = rpc("sendTransaction", [tx_b64, {"encoding": "base64", "skipPreflight": False, "maxRetries": 3}])
        for _ in range(40):                                              # ~40 s to confirm
            st = rpc("getSignatureStatuses", [[sig]])["value"][0]
            if st and st.get("err"):
                raise RuntimeError("tx failed: %s" % st["err"])
            if st and st.get("confirmationStatus") in ("confirmed", "finalized"):
                return sig
            time.sleep(1)
        raise RuntimeError("tx not confirmed: " + sig)

    def _swap(self, q):
        """Sign + send a Jupiter swap for quote q. Returns (signature, output amount raw from the quote's minimum)."""
        from solders.transaction import VersionedTransaction
        kp = self._keypair()
        r = requests.post(JUP + "/swap", json={"quoteResponse": q, "userPublicKey": str(kp.pubkey()), "wrapAndUnwrapSol": True,
                                                "dynamicComputeUnitLimit": True, "prioritizationFeeLamports": "auto"}, timeout=20).json()
        raw = VersionedTransaction.from_bytes(base64.b64decode(r["swapTransaction"]))
        signed = VersionedTransaction(raw.message, [kp])
        sig = self._send(base64.b64encode(bytes(signed)).decode())
        return sig, int(q["otherAmountThreshold"])                       # conservative: the guaranteed minimum

    def _vault(self):
        """Every time the wallet's SOL doubles since the last skim, send half to the vault address (bot has no key for it)."""
        vault = env().get("SOLANA_VAULT_ADDRESS")
        if not vault:
            return
        from solders.pubkey import Pubkey
        from solders.system_program import transfer, TransferParams
        from solders.message import MessageV0
        from solders.transaction import VersionedTransaction
        from solders.hash import Hash
        kp = self._keypair()
        bal = rpc("getBalance", [str(kp.pubkey())])["value"]
        st = json.load(open(STATE)) if os.path.exists(STATE) else {}
        base = st.setdefault("vault_base_lamports", bal)
        if bal >= 2 * base:
            amt = bal // 2
            bh = Hash.from_string(rpc("getLatestBlockhash", [{"commitment": "confirmed"}])["value"]["blockhash"])
            ix = transfer(TransferParams(from_pubkey=kp.pubkey(), to_pubkey=Pubkey.from_string(vault), lamports=amt))
            tx = VersionedTransaction(MessageV0.try_compile(kp.pubkey(), [ix], [], bh), [kp])
            sig = self._send(base64.b64encode(bytes(tx)).decode())
            st["vault_base_lamports"] = bal - amt; st.setdefault("skims", []).append(dict(ts=int(time.time()), lamports=amt, sig=sig))
            try:
                from core.notify import send
                send("VAULT", "meme bot: stack doubled -> %.4f SOL locked in the vault" % (amt / LAMPORTS))
            except Exception:
                pass
        json.dump(st, open(STATE, "w"), indent=1)


def shadow_report():
    import numpy as np
    rows = [json.loads(x) for x in open(SHADOW_LOG)] if os.path.exists(SHADOW_LOG) else []
    ent = [r for r in rows if r["event"] == "entry" and r.get("entry_gap") is not None]
    ex = [r for r in rows if r["event"] == "exit"]
    sk = [r for r in rows if r["event"] == "skip"]
    print("SHADOW (real Jupiter quotes vs paper): %d entries, %d exits, %d skipped by safety, %d errors" % (
        len(ent), len(ex), len(sk), sum(r["event"] == "error" for r in rows)))
    if ent:
        print("  entry: real quote vs paper price  median %+.2f%%  (positive = live pays more)" % (100 * np.median([r["entry_gap"] for r in ent])))
        print("  quoted round trip loss            median %.2f%%  (paper assumes ~2.5%%)" % (100 * np.median([r["roundtrip"] for r in ent])))
    if ex:
        print("  real result per trade if live     avg %+.2f%%  (n=%d)" % (100 * np.mean([r["real_net"] for r in ex]), len(ex)))
    for r in sk[-5:]:
        print("  skipped", r.get("sym"), "-", r["why"])


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "check":
        ok, why, info = safety(a[1])
        print("SAFE" if ok else "UNSAFE", "-", why)
    elif a and a[0] == "wallet":
        if not env().get("SOLANA_BOT_KEY"):
            print("no SOLANA_BOT_KEY in .env yet")
        else:
            pk = str(Executor(live=True)._keypair().pubkey())
            print("bot wallet", pk, "SOL %.4f" % (rpc("getBalance", [pk])["value"] / LAMPORTS))
    else:
        shadow_report()
