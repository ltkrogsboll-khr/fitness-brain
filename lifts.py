#!/usr/bin/env python3
"""Import a StrongLifts CSV export into data/lifts.csv and summarise progress.

    python3 lifts.py ~/Downloads/StrongLifts20261128.csv   # import (re-run safely)
    python3 lifts.py --show                                # progress per lift

One row per (date, lift). Re-importing a newer export replaces matching rows and
adds new ones, so the latest export can simply be fed in again.

Every workout is stored, including the 2017-18 history, so the dashboard can
show it. Progress (--show, stall flags) counts only from CUTOFF: the old numbers
are disregarded for programming (journal 2026-11-21); the restart is the baseline.

Lives beside log.py, outside the ingest/engine boundary: strength counts as zero
training load in the policy, so sets and reps never enter sessions.csv.
"""
import argparse
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

CUTOFF = "2026-11-21"          # StrongLifts 5x5 Lite restart: progress counts from here
TARGET_REPS = 5
STALL_AFTER = 2                # sessions in a row with missed reps -> stall flag

DATA = Path(__file__).resolve().parent / "data"
STORE = DATA / "lifts.csv"
FIELDS = ["date", "workout", "lift", "top_kg", "top_reps", "backoff_kg", "backoff_reps",
          "sets", "reps", "volume_kg", "short", "bodyweight_kg"]


def num(s):
    s = (s or "").strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def fmt(x):
    return "" if x is None else f"{x:g}"


def parse_export(path):
    text = Path(path).read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(text.splitlines()))
    if not rows or "Exercise" not in rows[0]:
        sys.exit(f"{path}: not a StrongLifts export (no 'Exercise' column)")
    out, old, skipped = [], 0, 0
    for r in rows:
        d = datetime.strptime(r["Date (yyyy/mm/dd)"].strip(), "%Y/%m/%d").date().isoformat()
        if d < CUTOFF:
            old += 1
        scheme = (r.get("Sets×Reps") or "").strip()
        if scheme.lower() == "skipped":
            skipped += 1
            continue
        m = re.fullmatch(r"\d+×(\d+)", scheme)
        target = int(m.group(1)) if m else TARGET_REPS
        sets = []
        for i in range(1, 11):
            reps, kg = num(r.get(f"Set {i} (Reps)")), num(r.get(f"Set {i} (KG)"))
            if reps is None and kg is None:
                continue
            sets.append((int(reps or 0), kg or 0.0))
        done = [s for s in sets if s[0] > 0]
        if not done:
            skipped += 1
            continue
        # bodyweight work (push-ups, chin-ups) has no load to track
        if all(kg == 0 for _, kg in done):
            continue
        top = max(done, key=lambda s: (s[1], s[0]))
        back = [s for s in done if s is not top]
        out.append({
            "date": d,
            "workout": (r.get("Workout Name") or "").replace("Workout ", "").strip(),
            "lift": r["Exercise"].strip(),
            "top_kg": fmt(top[1]), "top_reps": str(top[0]),
            "backoff_kg": fmt(back[0][1]) if back else "",
            "backoff_reps": str(back[0][0]) if back else "",
            "sets": str(len(done)),
            "reps": str(sum(s[0] for s in done)),
            "volume_kg": fmt(sum(s[0] * s[1] for s in done)),
            "short": "1" if any(s[0] < target for s in sets) else "0",
            "bodyweight_kg": fmt(num(r.get("Body Weight (KG)"))),
        })
    return out, old, skipped


def load():
    return list(csv.DictReader(open(STORE))) if STORE.exists() else []


def save(rows):
    rows.sort(key=lambda r: (r["date"], r["lift"]))
    tmp = STORE.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(STORE)


def summary(rows):
    """Per lift since CUTOFF: first and latest top set, gain, sessions, stall flag."""
    by = {}
    for r in sorted((r for r in rows if r["date"] >= CUTOFF), key=lambda r: r["date"]):
        by.setdefault(r["lift"], []).append(r)
    out = []
    for lift, rs in by.items():
        first, last = rs[0], rs[-1]
        streak = 0
        for r in reversed(rs):
            if r["short"] != "1":
                break
            streak += 1
        out.append({
            "lift": lift, "sessions": len(rs),
            "first": f"{first['top_kg']} ({first['date']})",
            "latest": f"{last['top_kg']} ({last['date']})",
            "gain_kg": float(last["top_kg"]) - float(first["top_kg"]),
            "stalled": streak >= STALL_AFTER,
        })
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("export", nargs="?", help="StrongLifts CSV export")
    ap.add_argument("--show", action="store_true", help="print progress per lift")
    a = ap.parse_args()
    if not a.export and not a.show:
        ap.error("give an export file, or --show")

    rows = load()
    if a.export:
        new, old, skipped = parse_export(a.export)
        keys = {(r["date"], r["lift"]) for r in new}
        added = len(keys - {(r["date"], r["lift"]) for r in rows})
        rows = [r for r in rows if (r["date"], r["lift"]) not in keys] + new
        save(rows)
        print(f"{len(new)} lift rows ({added} new), {old} of them from before the "
              f"{CUTOFF} restart (stored, not counted as progress); {skipped} skipped lifts")
    if a.show or a.export:
        days = sorted({r["date"] for r in rows if r["date"] >= CUTOFF})
        print(f"\nSince the {CUTOFF} restart: {len(days)} sessions, "
              f"{days[0] if days else '-'} to {days[-1] if days else '-'}")
        for s in summary(rows):
            flag = "  STALLED: missed reps twice running, deload" if s["stalled"] else ""
            print(f"  {s['lift']:<15} {s['first']:>18} -> {s['latest']:<18} "
                  f"{s['gain_kg']:+g} kg over {s['sessions']} sessions{flag}")


if __name__ == "__main__":
    main()
