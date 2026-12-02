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
           ("futures.yml", "nightly", 23, 15)]          # 12/1: futures archive + ETH paper moved off the PC
WINDOW = 45


def gh(*args):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def ran_today(job, now, since=None, wf="phase2.yml"):
    code, out, _ = gh("run", "list", "--workflow", wf, "--limit", "40", "--json", "createdAt,displayTitle,event")
    if code:
        return True                                   # can't tell -> don't risk a storm of dispatches
    day = now.date().isoformat()
    sched = {"fomc": "15 17,18", "daily": "30 21", "status": "status", "nightly": "nightly"}[job]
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
    for wf, job, h, m in TARGETS:
        t0 = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if t0 <= now <= t0 + datetime.timedelta(minutes=WINDOW) and not ran_today(job, now, since=t0 - datetime.timedelta(minutes=10), wf=wf):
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
