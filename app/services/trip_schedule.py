"""Evaluate user-supplied appointment windows against sourced route-leg estimates."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from itertools import permutations


def evaluate_trip_schedule(stops: list[dict], departure_at: datetime, legs: list[dict]) -> dict:
    if departure_at.tzinfo is None or departure_at.utcoffset() is None:
        raise ValueError("Departure time needs an explicit timezone")
    if len(legs) != len(stops) - 1:
        raise ValueError("Provider did not return one leg per stop pair")
    current = departure_at.astimezone(timezone.utc)
    rows = []
    feasible = True
    for index, stop in enumerate(stops):
        if index:
            current += timedelta(seconds=legs[index - 1]["duration_s"])
        arrival = current
        earliest = datetime.fromisoformat(stop["window_start"]) if stop.get("window_start") else None
        latest = datetime.fromisoformat(stop["window_end"]) if stop.get("window_end") else None
        service_start = max(arrival, earliest) if earliest else arrival
        late = bool(latest and service_start > latest)
        feasible = feasible and not late
        departure = service_start + timedelta(minutes=stop.get("dwell_minutes", 0))
        rows.append({"stop_index": index, "label": stop["label"],
                     "arrival_at": arrival.isoformat(), "service_start_at": service_start.isoformat(),
                     "departure_at": departure.isoformat(), "wait_s": max(0, (service_start - arrival).total_seconds()),
                     "window_start": stop.get("window_start"), "window_end": stop.get("window_end"),
                     "dwell_minutes": stop.get("dwell_minutes", 0), "window_met": not late,
                     "late_s": (service_start - latest).total_seconds() if late and latest else 0,
                     "leg_from_previous": legs[index - 1] if index else None})
        current = departure
    return {"feasible_for_user_windows": feasible, "stops": rows,
            "finished_at": current.isoformat(),
            "note": "Uses provider-estimated route-leg durations at retrieval time and user-entered windows. "
                    "Not a live-traffic guarantee; opening hours were not verified."}


def optimize_trip_schedule(stops: list[dict], departure_at: datetime,
                           durations: list[list[float | None]],
                           distances: list[list[float | None]]) -> dict:
    """Exhaustively rank fixed-endpoint orders for at most six user-entered stops."""
    size = len(stops)
    if not 2 <= size <= 6 or len(durations) != size or len(distances) != size or any(
        len(row) != size for row in [*durations, *distances]
    ):
        raise ValueError("Schedule optimization needs a valid 2–6 stop matrix")
    candidates = 0
    feasible_candidates = 0
    best = None
    best_score = None
    for middle in permutations(range(1, size - 1)):
        order = [0, *middle, size - 1]
        legs = []
        for origin, destination in zip(order, order[1:]):
            duration = durations[origin][destination]
            distance = distances[origin][destination]
            if duration is None or distance is None:
                break
            legs.append({"duration_s": duration, "distance_m": distance})
        if len(legs) != size - 1:
            continue
        candidates += 1
        schedule = evaluate_trip_schedule([stops[index] for index in order], departure_at, legs)
        misses = sum(not stop["window_met"] for stop in schedule["stops"])
        late_s = sum(stop["late_s"] for stop in schedule["stops"])
        travel_s = sum(leg["duration_s"] for leg in legs)
        distance_m = sum(leg["distance_m"] for leg in legs)
        if schedule["feasible_for_user_windows"]:
            feasible_candidates += 1
        score = (misses > 0, misses, late_s, schedule["finished_at"], travel_s, order)
        if best_score is None or score < best_score:
            best_score = score
            best = {"order": order, "schedule": schedule,
                    "travel_duration_s": travel_s, "travel_distance_m": distance_m}
    if best is None:
        raise ValueError("No reachable stop order was returned by the provider matrix")
    return {**best, "reachable_candidates": candidates, "feasible_candidates": feasible_candidates,
            "selection_rule": "Fixed first/last stop; feasible orders first, then fewer and smaller window misses, earlier finish and shorter travel. All reachable middle-stop permutations evaluated."}
