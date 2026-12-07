"""Validate a private maintenance schedule without exporting its source values."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from app.maintenance_schedule import MaintenanceSchedule, schedule_events

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("private_csv", type=Path)
    parser.add_argument("--months", type=int, default=120)
    parser.add_argument("--total-distance-km", type=float, default=150000)
    parser.add_argument("--private-output", type=Path, required=True)
    args = parser.parse_args()
    if not args.private_output.resolve().is_relative_to(
        (ROOT / "data/private").resolve()
    ):
        parser.error("output must stay in ignored data/private")
    if args.months <= 0 or args.total_distance_km < 0:
        parser.error("horizon must be positive and distance nonnegative")
    distances = [
        args.total_distance_km * month / args.months for month in range(args.months + 1)
    ]
    with args.private_csv.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    failures: list[int] = []
    for index, row in enumerate(rows, start=1):
        schedule = MaintenanceSchedule(
            component=row["component"],
            operation="replacement",
            distance_interval_km=float(row["distance_interval_km"])
            if row["distance_interval_km"]
            else None,
            time_interval_months=float(row["time_interval_months"])
            if row["time_interval_months"]
            else None,
            explicit_km_milestones=[
                float(v) for v in row["explicit_km_milestones"].split(";") if v
            ],
            explicit_month_milestones=[
                float(v) for v in row["explicit_month_milestones"].split(";") if v
            ],
        )
        events = schedule_events(schedule, distances)
        if len(events) != int(row["example_event_count"]):
            failures.append(index)
    result = {
        "private_schedule_count": len(rows),
        "event_count_matches": len(rows) - len(failures),
        "mismatched_row_numbers": failures,
        "numerical_source_values_exported": False,
    }
    args.private_output.parent.mkdir(parents=True, exist_ok=True)
    args.private_output.write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
