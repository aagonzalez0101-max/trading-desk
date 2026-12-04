"""KICKER -- the scheduler that actually fires. GitHub's cron never triggered in this repo (11/22-23: speed.yml and phase2.yml
schedules never ran), so the always-on speed-collector job runs this alongside its loop and starts the trading workflows itself
via `gh workflow run` (a workflow_dispatch started with the job's token DOES create a run).
Targets (UTC, weekdays): phase2 'fomc' at 17:15, phase2 'daily' at 21:30. Each is started once per UTC day, within a 45-min window,
and only if no phase2 run with that job already exists today (scheduled runs count too). Duplicates are harmless anyway:
run_phase2.py does nothing the second time once the month's decision is made, and the FOMC buy checks the ledger first.
    python kicker.py 335        # check every minute for 335 minutes
"""
import datetime, json, subprocess, sys, time

TARGETS = [("phase2.yml", "fomc", 17, 15), ("phase2.yml", "daily", 21, 30),
           ("futures.yml", "nightly", 23, 15),          # 12/1: futures archive + ETH paper moved off the PC
           ("phase2.yml", "pension", 15, 40, "America/New_York")]   # 12/1: F-5 pension rebalance, 15:40 ET (market-on-close cutoff ~15:50)
WINDOW = 45
WINDOWS = {"pension": 8}                            # must land before the ~15:50 ET market-on-close cutoff


def early_close(d):
    """NYSE 1pm-ET half days: Dec 24 and Jul 3 (weekdays, Jul 4 also a weekday), and the day after Thanksgiving (4th Thursday of Nov)."""
    if d.weekday() >= 5:
        return False
    if (d.month, d.day) == (12, 24):
        return True
    if (d.month, d.day) == (7, 3) and datetime.date(d.year, 7, 4).weekday() < 5:
        return True
    if d.month == 11 and d.weekday() == 4:
        thu = [x for x in range(1, 31) if datetime.date(d.year, 11, x).weekday() == 3][3]
        return d.day == thu + 1
    return False


def gh(*args):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def ran_today(job, now, since=None, wf="phase2.yml"):
    code, out, _ = gh("run", "list", "--workflow", wf, "--limit", "40", "--json", "createdAt,displayTitle,event")
    if code:
        return True                                   # can't tell -> don't risk a storm of dispatches
    day = now.date().isoformat()
    sched = {"fomc": "15 17,18", "daily": "30 21", "status": "status", "nightly": "nightly", "pension": "pension"}[job]
    for r in json.loads(out or "[]"):
        created = datetime.datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00"))
        # 12/1 fix: GitHub's cron for YESTERDAY fires hours late (seen 03:00-10:00 UTC) and used to count as today's run -> the real one
        # was skipped (12/1 daily). Only runs started at/after today's target time (minus 10 min) count.
        if r["createdAt"][:10] == day and (since is None or created >= since) and (job in r["displayTitle"] or sched in r["displayTitle"]):
            return True
    return False


def tick():
    now = datetime.datetime.now(datetime.timezone.utc)
    # daily health check: a read-only phase2 'status' run (Alpaca keys + data reachable?), once per UTC day, any time
    if not ran_today("status", now):
        code, out, err = gh("workflow", "run", "phase2.yml", "--ref", "main", "-f", "job=status")
        print(now.isoformat(timespec="seconds"), "kicked phase2 status ->", code, out or err, flush=True)
    if now.weekday() >= 5:
        return
    for tgt in TARGETS:
        wf, job, h, m = tgt[:4]
        if len(tgt) > 4:                                  # a local-time target (follows daylight saving), e.g. 15:40 New York
            from zoneinfo import ZoneInfo
            loc = now.astimezone(ZoneInfo(tgt[4]))
            if job == "pension" and early_close(loc.date()):
                h = 12                                    # 12/3: half day (1pm ET close) -> run at 12:40 ET, before the ~12:50 MOC cutoff
            t0 = loc.replace(hour=h, minute=m, second=0, microsecond=0).astimezone(datetime.timezone.utc)
        else:
            t0 = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if t0 <= now <= t0 + datetime.timedelta(minutes=WINDOWS.get(job, WINDOW)) and not ran_today(job, now, since=t0 - datetime.timedelta(minutes=10), wf=wf):
            code, out, err = gh("workflow", "run", wf, "--ref", "main", "-f", f"job={job}")
            print(now.isoformat(timespec="seconds"), "kicked", wf, job, "->", code, out or err, flush=True)


if __name__ == "__main__":
    end = time.time() + 60 * float(sys.argv[1] if len(sys.argv) > 1 else 335)
    while time.time() < end:
        try:
            tick()
        except Exception as e:
            print("kicker error:", e, flush=True)
        time.sleep(60)
