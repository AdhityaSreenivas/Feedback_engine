"""Deterministic five-team functional routing, policy-domain overrides, and configurable triage guidance."""

from __future__ import annotations

from typing import Any


class RoutingConfigurationError(ValueError):
    """Raised when policy-domain or functional routing configuration is missing or invalid."""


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


def resolve_policy_domain_route(
    matched_categories: list[str],
    routing_cfg: dict[str, Any],
) -> tuple[str, str, str]:
    """Resolve (primary_domain, owner, policy_issue_label) strictly from policy_domain_routing.

    Raises RoutingConfigurationError when policy_domain_routing is missing or any matched
    policy domain is unmapped or points to an unknown owning team.
    """
    if not matched_categories:
        raise RoutingConfigurationError(
            "Policy alert triggered without matched policy categories; cannot determine policy route."
        )
    policy_routing = routing_cfg.get("policy_domain_routing")
    if not isinstance(policy_routing, dict) or not policy_routing:
        raise RoutingConfigurationError(
            "Missing or empty 'policy_domain_routing' in department_routing configuration."
        )

    valid_owners = set(
        routing_cfg.get(
            "owning_functions",
            ["Store Ops", "Supply Chain", "Merchandising", "Digital", "HR"],
        )
    )

    for cat in matched_categories:
        owner_candidate = policy_routing.get(cat)
        if not owner_candidate or owner_candidate not in valid_owners:
            raise RoutingConfigurationError(
                f"Policy domain {cat!r} is unmapped or assigned invalid owner {owner_candidate!r} "
                "in department_routing.yaml 'policy_domain_routing'."
            )

    priority_order = routing_cfg.get("policy_domain_priority") or list(matched_categories)
    matched_set = set(matched_categories)
    primary_domain = next((c for c in priority_order if c in matched_set), matched_categories[0])
    owner = str(policy_routing[primary_domain])

    label_map = routing_cfg.get("policy_domain_issue_labels", {})
    default_labels = {
        "physical_safety": "Physical_Safety_Hazard",
        "allergens": "Food_Safety_Allergen",
        "hygiene": "Store_Hygiene_Pest",
        "staff_misconduct": "Staff_Misconduct",
    }
    routed_issue_label = str(
        label_map.get(primary_domain)
        or default_labels.get(primary_domain)
        or f"Policy_{primary_domain}"
    )
    return primary_domain, owner, routed_issue_label


def validate_routing_configuration(
    routing_cfg: dict[str, Any],
    safety_cfg: dict[str, Any] | None = None,
    taxonomy_cfg: dict[str, Any] | None = None,
) -> list[str]:
    """Return explicit configuration error messages for missing or invalid policy/issue routes."""
    errors: list[str] = []
    valid_owners = set(routing_cfg.get("owning_functions", []))
    if not valid_owners:
        errors.append("Missing or empty 'owning_functions' in department_routing.yaml.")
    policy_routing = routing_cfg.get("policy_domain_routing")
    if not isinstance(policy_routing, dict) or not policy_routing:
        errors.append("Missing or empty 'policy_domain_routing' in department_routing.yaml.")
    else:
        expected_domains = (
            list((safety_cfg or {}).get("categories", {}).keys())
            or list(policy_routing.keys())
        )
        for dom in expected_domains:
            owner = policy_routing.get(dom)
            if not owner or (valid_owners and owner not in valid_owners):
                errors.append(
                    f"Policy domain {dom!r} lacks a valid owner in department_routing.yaml 'policy_domain_routing' (got {owner!r})."
                )
        priority_list = routing_cfg.get("policy_domain_priority")
        if priority_list is not None:
            for pdom in priority_list:
                if pdom not in policy_routing:
                    errors.append(
                        f"Policy domain {pdom!r} listed in 'policy_domain_priority' is missing from 'policy_domain_routing'."
                    )

    if taxonomy_cfg is not None:
        issue_to_owner = routing_cfg.get("issue_to_owner")
        if not isinstance(issue_to_owner, dict):
            errors.append("Missing 'issue_to_owner' mapping in department_routing.yaml.")
        else:
            for item in taxonomy_cfg.get("issue_types", []):
                iss_id = str(item.get("id", "")).strip()
                if not iss_id:
                    errors.append("Taxonomy entry in taxonomy.yaml has blank/missing 'id'.")
                    continue
                owner = issue_to_owner.get(iss_id)
                if not owner or (valid_owners and owner not in valid_owners):
                    errors.append(
                        f"Taxonomy issue category {iss_id!r} lacks a valid owner in department_routing.yaml 'issue_to_owner' (got {owner!r})."
                    )
    return errors


def lookup_sla_target(
    disposition_key: str,
    routing_cfg: dict[str, Any],
) -> str:
    """Return configured response-guidance string for a disposition & severity key."""
    sla_map = routing_cfg.get("sla_by_disposition", {})
    return sla_map.get(disposition_key, "Standard weekly operational review")
