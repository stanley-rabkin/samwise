"""Run log: one JSON line per scheduled job or helper-agent run in logs/run-log.jsonl, so failures and model
usage are visible in one place.

Fields: ts (local time, ISO with offset, when the run ended), job, model (haiku | sonnet | opus | none, or "a+b"
when a run used two), status (ok | fail | skipped), seconds, note. Optional: cost_usd, turns (claude -p runs
report them).

Writers:
  jobs/windows/RunLog.ps1 (dot-sourced by Common.ps1) logs every Run-*.ps1 job on its own.
  The chat session logs each helper-agent handoff (quick, worker, deep, judge) with the add command below.

Commands (python scripts/run_log.py <cmd> ...):
  add --job J [--model M] [--status ok|fail|skipped] [--seconds N] [--note T] [--cost C]
  report [--days N]      runs by job and model, failures and cost, for the last N days (default 7)
  failures [--hours H]   failed runs in the last H hours (default 24), one line each
"""
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

VAULT = Path(__file__).resolve().parent.parent
LOG = VAULT / "logs" / "run-log.jsonl"


def _tz():
    """Timezone from config/assistant.json ("timezone"), else the computer's local zone."""
    try:
        name = json.loads((VAULT / "config" / "assistant.json").read_text(encoding="utf-8-sig")).get("timezone") or ""
        if name:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
    except Exception:
        pass
    return None


TZ = _tz()
STATUSES = ("ok", "fail", "skipped")


def now_local():
    now = dt.datetime.now(TZ) if TZ else dt.datetime.now().astimezone()
    return now.replace(microsecond=0)


def add(job, model="none", status="ok", seconds=0, note="", cost=None, turns=None, path=LOG):
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    rec = {"ts": now_local().isoformat(), "job": job, "model": model or "none", "status": status,
           "seconds": round(float(seconds or 0), 1), "note": (note or "")[:300]}
    if cost not in (None, ""):
        rec["cost_usd"] = round(float(cost), 4)
    if turns not in (None, ""):
        rec["turns"] = int(turns)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read(path=LOG, since=None):
    if not path.exists():
        return []
    out = []
    for ln in path.read_text(encoding="utf-8-sig").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            r = json.loads(ln)
            t = dt.datetime.fromisoformat(r["ts"])
        except (ValueError, KeyError):
            continue
        if since and t < since:
            continue
        r["_t"] = t
        out.append(r)
    return out


def report(days=7, path=LOG):
    since = now_local() - dt.timedelta(days=days)
    rows = read(path, since)
    if not rows:
        return f"Run log: no runs in the last {days} days."
    by_job = defaultdict(lambda: {"runs": 0, "ok": 0, "fail": 0, "skipped": 0, "secs": 0.0, "cost": 0.0, "models": set()})
    by_model = defaultdict(lambda: {"runs": 0, "cost": 0.0})
    for r in rows:
        j = by_job[r["job"]]
        j["runs"] += 1
        j[r.get("status", "ok")] = j.get(r.get("status", "ok"), 0) + 1
        j["secs"] += float(r.get("seconds") or 0)
        j["cost"] += float(r.get("cost_usd") or 0)
        j["models"].add(r.get("model", "none"))
        if r.get("status") != "skipped":
            for m in str(r.get("model", "none")).split("+"):
                by_model[m]["runs"] += 1
            by_model[r.get("model", "none").split("+")[0]]["cost"] += float(r.get("cost_usd") or 0)
    lines = [f"Run log, last {days} days ({len(rows)} runs since {since:%a %b %d %I:%M %p})", "", "By model:"]
    for m, v in sorted(by_model.items(), key=lambda kv: -kv[1]["runs"]):
        lines.append(f"- {m}: {v['runs']} runs" + (f", ${v['cost']:.2f} reported" if v["cost"] else ""))
    lines += ["", "By job:"]
    for name, v in sorted(by_job.items(), key=lambda kv: (-kv[1]["fail"], -kv[1]["runs"])):
        bits = [f"{v['runs']} runs", f"{v['ok']} ok"]
        if v["fail"]:
            bits.append(f"{v['fail']} FAILED")
        if v["skipped"]:
            bits.append(f"{v['skipped']} skipped")
        bits.append("model " + "/".join(sorted(v["models"])))
        if v["cost"]:
            bits.append(f"${v['cost']:.2f}")
        bits.append(f"avg {v['secs'] / max(1, v['runs']):.0f}s")
        lines.append(f"- {name}: " + ", ".join(bits))
    fails = [r for r in rows if r.get("status") == "fail"]
    if fails:
        lines += ["", "Recent failures:"]
        for r in fails[-8:]:
            lines.append(f"- {r['_t']:%a %m/%d %I:%M %p} {r['job']}: {r.get('note', '')[:140]}")
    return "\n".join(lines)


def failures(hours=24, path=LOG):
    since = now_local() - dt.timedelta(hours=hours)
    return [r for r in read(path, since) if r.get("status") == "fail"]


def _opt(args, name, default=None):
    return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else default


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        sys.exit(__doc__)
    cmd, a = sys.argv[1], sys.argv[2:]
    if cmd == "add":
        job = _opt(a, "--job")
        if not job:
            sys.exit("add needs --job")
        rec = add(job, _opt(a, "--model", "none"), _opt(a, "--status", "ok"), _opt(a, "--seconds", 0),
                  _opt(a, "--note", ""), _opt(a, "--cost"), _opt(a, "--turns"))
        print(json.dumps(rec, ensure_ascii=False))
    elif cmd == "report":
        print(report(int(_opt(a, "--days", 7))))
    elif cmd == "failures":
        for r in failures(float(_opt(a, "--hours", 24))):
            print(f"{r['ts']} {r['job']} ({r.get('model')}): {r.get('note', '')}")
    else:
        sys.exit(f"unknown command {cmd}\n{__doc__}")
