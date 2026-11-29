#!/usr/bin/env python3
"""Import daily step counts from an Apple Health export into data/steps.csv.

    python3 steps.py ~/Downloads/export.zip     # import (replaces the store)
    python3 steps.py --show                     # weekly averages, last 8 weeks

Takes the zip from Health > profile > Export All Health Data (or the unzipped
export.xml) and streams it, so the ~100 MB file never sits in memory. Steps are
summed per day per source. When two sources count the same day (an iPhone and a
Garmin synced into Health), the larger one is kept rather than adding them,
because both are counting the same walking.

The export is the whole history, so each import rewrites the store.

Lives beside log.py and lifts.py, outside the ingest/engine boundary: steps are
not training sessions and carry no load.
"""
import argparse
import csv
import sys
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from xml.etree.ElementTree import iterparse

STEP = "HKQuantityTypeIdentifierStepCount"
DATA = Path(__file__).resolve().parent / "data"
STORE = DATA / "steps.csv"
FIELDS = ["date", "steps", "source"]


def open_export(path):
    path = Path(path)
    if path.suffix == ".zip":
        z = zipfile.ZipFile(path)
        name = next((n for n in z.namelist() if n.endswith("/export.xml") or n == "export.xml"), None)
        if not name:
            sys.exit(f"{path}: no export.xml inside; is this an Apple Health export?")
        return z.open(name)
    return open(path, "rb")


def parse_export(path):
    """-> {date: (steps, source)} with the largest source per day."""
    by_day = defaultdict(lambda: defaultdict(float))
    with open_export(path) as f:
        for _, el in iterparse(f, events=("end",)):
            if el.tag == "Record":
                if el.get("type") == STEP:
                    # startDate carries the local offset, so its date part is the local day
                    d = el.get("startDate", "")[:10]
                    try:
                        by_day[d][el.get("sourceName", "?")] += float(el.get("value"))
                    except (TypeError, ValueError):
                        pass
                el.clear()
    out = {}
    for d, src in by_day.items():
        name, n = max(src.items(), key=lambda kv: kv[1])
        out[d] = (round(n), name)
    return out


def save(days):
    tmp = STORE.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for d in sorted(days):
            w.writerow([d, days[d][0], days[d][1]])
    tmp.replace(STORE)


def load():
    return list(csv.DictReader(open(STORE))) if STORE.exists() else []


def show(rows, weeks=8):
    if not rows:
        print("no steps imported yet")
        return
    steps = {r["date"]: int(r["steps"]) for r in rows}
    last = date.fromisoformat(max(steps))
    monday = last - timedelta(last.weekday())
    print(f"{len(steps)} days, {min(steps)} to {max(steps)}. Weekly average (days with data):")
    for i in range(weeks - 1, -1, -1):
        w0 = monday - timedelta(7 * i)
        v = [steps[d.isoformat()] for d in (w0 + timedelta(k) for k in range(7)) if d.isoformat() in steps]
        if v:
            print(f"  week of {w0}  {round(sum(v) / len(v)):>6} /day  ({len(v)} days)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("export", nargs="?", help="Apple Health export.zip or export.xml")
    ap.add_argument("--show", action="store_true", help="print weekly averages")
    a = ap.parse_args()
    if not a.export and not a.show:
        ap.error("give an export file, or --show")
    if a.export:
        days = parse_export(a.export)
        if not days:
            sys.exit("no step records found; store left unchanged")
        save(days)
        print(f"{len(days)} days of steps, {min(days)} to {max(days)} -> {STORE.relative_to(DATA.parent)}")
    show(load())


if __name__ == "__main__":
    main()
