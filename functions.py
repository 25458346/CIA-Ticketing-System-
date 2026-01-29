from __future__ import annotations

import csv
import os
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Tuple


# Zone id -> zone name (CTA zoning model)
ZONES: Dict[int, str] = {
    1: "Central",
    2: "Midtown",
    3: "Downtown",
}

# Fixed fares (cents) per zone for each traveller category
FARES_CENTS_PER_ZONE: Dict[str, int] = {
    "adult": 2105,
    "child": 1410,
    "senior": 1025,
    "student": 1750,
}

# Fallback stations list (used if stations.csv is missing)
DEFAULT_STATIONS_BY_ZONE: Dict[int, List[str]] = {
    1: ["Centrala Main", "Jaund", "Soth"],
    2: ["Midtown Junction", "Oak Street", "West Market"],
    3: ["Downtown Central", "Riverside", "Zord"],
}

# Raised when user input is not valid (zone or counts)
class ValidationError(ValueError):
    pass

# One line in the voucher table (per category)
@dataclass(frozen=True)
class VoucherLine:
    category: str
    count: int
    fare_per_zone_cents: int
    zones_travelled: int
    total_cents: int

# Full voucher result (what we show in the UI and log to CSV)
@dataclass(frozen=True)
class Voucher:
    voucher_id: str
    issued_at: datetime
    start_zone: int
    dest_zone: int
    zones_travelled: int
    lines: Tuple[VoucherLine, ...]
    total_passengers: int
    total_cents: int

# Zones travelled rule for linear zones: |start - dest| + 1
def compute_zones_travelled(start_zone: int, dest_zone: int) -> int:
    if start_zone not in ZONES:
        raise ValidationError("Invalid start zone")
    if dest_zone not in ZONES:
        raise ValidationError("Invalid destination zone")
    return abs(start_zone - dest_zone) + 1

# Ensure we have all categories and all values are >= 0 integers
def normalize_counts(counts: Dict[str, int]) -> Dict[str, int]:
    normalized: Dict[str, int] = {}
    for k in FARES_CENTS_PER_ZONE.keys():
        v = counts.get(k, 0)
        if not isinstance(v, int):
            raise ValidationError("Passenger counts must be integers")
        if v < 0:
            raise ValidationError("Passenger counts cannot be negative")
        normalized[k] = v
    return normalized

# Build a voucher: compute zones, compute totals, validate passengers
def compute_voucher(
    *,
    start_zone: int,
    dest_zone: int,
    counts: Dict[str, int],
    issued_at: Optional[datetime] = None,
    voucher_id: Optional[str] = None,
) -> Voucher:
    issued_at = issued_at or datetime.now()
    voucher_id = voucher_id or uuid.uuid4().hex

    zones_travelled = compute_zones_travelled(start_zone, dest_zone)
    counts_norm = normalize_counts(counts)
    lines: List[VoucherLine] = []
    total_passengers = 0
    total_cents = 0
    for category, fare_per_zone in FARES_CENTS_PER_ZONE.items():
        count = counts_norm[category]
        line_total = count * fare_per_zone * zones_travelled
        lines.append(
            VoucherLine(
                category=category,
                count=count,
                fare_per_zone_cents=fare_per_zone,
                zones_travelled=zones_travelled,
                total_cents=line_total,
            )
        )
        total_passengers += count
        total_cents += line_total
    if total_passengers <= 0:
        raise ValidationError("At least 1 passenger is required")

    return Voucher(
        voucher_id=voucher_id,
        issued_at=issued_at,
        start_zone=start_zone,
        dest_zone=dest_zone,
        zones_travelled=zones_travelled,
        lines=tuple(lines),
        total_passengers=total_passengers,
        total_cents=total_cents,
    )

# Read stations.csv if present; otherwise use fallback station data
def load_stations_by_zone(csv_path: str) -> Dict[int, List[str]]:
    if not os.path.exists(csv_path):
        return {k: sorted(v) for k, v in DEFAULT_STATIONS_BY_ZONE.items()}

    stations: Dict[int, List[str]] = {k: [] for k in ZONES.keys()}

    with open(csv_path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            return {k: sorted(v) for k, v in DEFAULT_STATIONS_BY_ZONE.items()}

        lower_fields = {name.lower(): name for name in reader.fieldnames}
        zone_field = lower_fields.get("zone")
        station_field = lower_fields.get("station") or lower_fields.get("station_name")
        if not zone_field or not station_field:
            return {k: sorted(v) for k, v in DEFAULT_STATIONS_BY_ZONE.items()}

        for row in reader:
            zone_raw = (row.get(zone_field) or "").strip()
            station = (row.get(station_field) or "").strip()
            if not zone_raw or not station:
                continue

            try:
                zone_id = int(zone_raw)
            except ValueError:
                zone_id = None

            if zone_id in stations:
                stations[zone_id].append(station)

    for z in list(stations.keys()):
        if not stations[z]:
            stations[z] = list(DEFAULT_STATIONS_BY_ZONE.get(z, []))
        stations[z] = sorted(set(stations[z]))

    return stations

# Friendly label for UI: "1 - Central"
def format_zone_label(zone_id: int) -> str:
    name = ZONES.get(zone_id, "Unknown")
    return f"{zone_id} - {name}"

# Append one voucher row to voucher_log.csv (creates file + header if needed)
def append_voucher_log(csv_path: str, voucher: Voucher) -> None:
    os.makedirs(os.path.dirname(csv_path) or ".", exist_ok=True)
    file_exists = os.path.exists(csv_path)

    header = [
        "timestamp",
        "voucher_id",
        "start_zone",
        "dest_zone",
        "zones_travelled",
        "adults",
        "children",
        "seniors",
        "students",
        "total_cents",
    ]

    counts_by_category = {line.category: line.count for line in voucher.lines}

    row = {
        "timestamp": voucher.issued_at.isoformat(sep=" ", timespec="seconds"),
        "voucher_id": voucher.voucher_id,
        "start_zone": voucher.start_zone,
        "dest_zone": voucher.dest_zone,
        "zones_travelled": voucher.zones_travelled,
        "adults": counts_by_category.get("adult", 0),
        "children": counts_by_category.get("child", 0),
        "seniors": counts_by_category.get("senior", 0),
        "students": counts_by_category.get("student", 0),
        "total_cents": voucher.total_cents,
    }

    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=header)
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)

