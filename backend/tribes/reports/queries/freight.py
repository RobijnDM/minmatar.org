"""Freight program stats and hauling leaderboard (FL33T freight corp contracts)."""

from statistics import median

from freight.helpers.contract_display import (
    completed_by_display,
    resolve_characters,
)
from freight.models import FreightContract, freight_corporation_id
from tribes.reports.queries.common import period_window
from tribes.reports.types import PeriodBounds, ReportScope

COLUMNS = [
    "primary_character_name",
    "contracts_completed",
    "isk_rewards",
]


def _leaderboard(contracts) -> list[dict]:
    """Finished contracts and their rewards per hauler, most contracts first.

    A hauler is whoever History shows as "Completed by": the acceptor's main.
    A character the site doesn't know keeps its own row, with no name.
    """
    # Accepted in the corporation's name: no pilot to credit.
    corporation_id = freight_corporation_id()
    accepted = [
        c
        for c in contracts
        if c.acceptor_id and c.acceptor_id != corporation_id
    ]
    characters = resolve_characters({c.acceptor_id for c in accepted})
    haulers = {
        acceptor_id: completed_by_display(character)
        for acceptor_id, character in characters.items()
    }

    rows = {}
    for c in accepted:
        hauler = haulers.get(c.acceptor_id)
        character_id = hauler.character_id if hauler else c.acceptor_id
        row = rows.setdefault(
            character_id,
            {
                "primary_character_id": character_id,
                "primary_character_name": (
                    (hauler.character_name or "") if hauler else ""
                ),
                "contracts_completed": 0,
                "isk_rewards": 0.0,
            },
        )
        row["contracts_completed"] += 1
        row["isk_rewards"] += float(c.reward or 0)

    return sorted(
        rows.values(),
        key=lambda row: (
            -row["contracts_completed"],
            -row["isk_rewards"],
            row["primary_character_name"].lower(),
        ),
    )


def run_freight_report(
    tribe_group, period: PeriodBounds, scope: ReportScope, params
):
    start_dt, end_dt = period_window(period)

    contracts = list(
        FreightContract.objects.finished().filter(
            date_completed__gte=start_dt,
            date_completed__lte=end_dt,
        )
    )

    if not contracts:
        return [], _empty_totals(), COLUMNS

    completion_hours = []
    accept_to_complete_hours = []
    total_reward = 0.0
    total_volume = 0.0

    for c in contracts:
        reward = float(c.reward or 0)
        volume = float(c.volume or 0)
        total_reward += reward
        total_volume += volume
        if c.date_issued and c.date_completed:
            delta = c.date_completed - c.date_issued
            completion_hours.append(delta.total_seconds() / 3600.0)
        if c.date_accepted and c.date_completed:
            delta = c.date_completed - c.date_accepted
            accept_to_complete_hours.append(delta.total_seconds() / 3600.0)

    def stats(hours_list):
        if not hours_list:
            return {"avg": 0.0, "median": 0.0, "min": 0.0, "max": 0.0}
        return {
            "avg": round(sum(hours_list) / len(hours_list), 1),
            "median": round(median(hours_list), 1),
            "min": round(min(hours_list), 1),
            "max": round(max(hours_list), 1),
        }

    completion = stats(completion_hours)
    accept_complete = stats(accept_to_complete_hours)

    totals = {
        "contracts_completed": len(contracts),
        "total_isk_rewards": round(total_reward, 2),
        "total_volume_m3": round(total_volume, 2),
        "avg_completion_hours": completion["avg"],
        "median_completion_hours": completion["median"],
        "fastest_completion_hours": completion["min"],
        "slowest_completion_hours": completion["max"],
        "avg_accept_to_complete_hours": accept_complete["avg"],
        "avg_volume_per_contract": round(total_volume / len(contracts), 2),
    }
    return _leaderboard(contracts), totals, COLUMNS


def _empty_totals():
    return {
        "contracts_completed": 0,
        "total_isk_rewards": 0.0,
        "total_volume_m3": 0.0,
        "avg_completion_hours": 0.0,
        "median_completion_hours": 0.0,
        "fastest_completion_hours": 0.0,
        "slowest_completion_hours": 0.0,
        "avg_accept_to_complete_hours": 0.0,
        "avg_volume_per_contract": 0.0,
    }
