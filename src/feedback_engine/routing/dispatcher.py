"""Deterministic five-team functional routing and SLA lookup."""

from __future__ import annotations

from typing import Any


def route_issue_to_owner(
    issue_type: str,
    routing_cfg: dict[str, Any],
) -> str:
    """Map an operational issue_type deterministically to one of the 5 owning functions."""
    mapping = routing_cfg.get("issue_to_owner", {})
    default_owner = routing_cfg.get("default_owner", "Store Ops")
    valid_owners = set(
        routing_cfg.get(
            "owning_functions",
            ["Store Ops", "Supply Chain", "Merchandising", "Digital", "HR"],
        )
    )
    owner = mapping.get(issue_type, default_owner)
    if owner not in valid_owners:
        return default_owner
    return owner


def lookup_sla_target(
    disposition_key: str,
    routing_cfg: dict[str, Any],
) -> str:
    """Return configured SLA string for a disposition & severity key."""
    sla_map = routing_cfg.get("sla_by_disposition", {})
    return sla_map.get(disposition_key, "Standard weekly operational review")
