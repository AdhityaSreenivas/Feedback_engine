"""The six roles: scope, pages they may open, actions they may take, and the signed-in user."""

from __future__ import annotations

from dataclasses import dataclass

EXECUTIVE = "executive"
REGIONAL_MANAGER = "regional_manager"
STORE_MANAGER = "store_manager"
FUNCTION_OWNER = "function_owner"
CALL_CENTRE = "call_centre_supervisor"
ADMIN = "admin"
JUDGE = "judge"  # demo-only: every page, plus a "view as" preview of each role under that role's real rules
ROLES = (EXECUTIVE, REGIONAL_MANAGER, STORE_MANAGER, FUNCTION_OWNER, CALL_CENTRE, ADMIN)
ALL_ROLES = (*ROLES, JUDGE)

ROLE_LABEL = {
    EXECUTIVE: "Executive (VP Retail)",
    REGIONAL_MANAGER: "Regional Manager",
    STORE_MANAGER: "Store Manager",
    FUNCTION_OWNER: "Function Owner",
    CALL_CENTRE: "Call-Centre Supervisor",
    ADMIN: "Admin / Data Analyst",
    JUDGE: "Judge demo (all features)",
}
ROLE_SUMMARY = {
    EXECUTIVE: "All five regions: trends, critical issues and the rules in force.",
    REGIONAL_MANAGER: "Your region's weekly brief and its one-page PDF.",
    STORE_MANAGER: "Your store only: issues, evidence and emerging flags, with actions.",
    FUNCTION_OWNER: "Issues routed to your function, across every region.",
    CALL_CENTRE: "Call-centre tickets and their duplicate incident groups.",
    ADMIN: "Model health, label corrections, users, roles and the audit log.",
    JUDGE: "Every page and every role, with a preview of what each role sees.",
}
ROLE_ICON = {
    EXECUTIVE: "chart-line-up",
    REGIONAL_MANAGER: "map-trifold",
    STORE_MANAGER: "storefront",
    FUNCTION_OWNER: "kanban",
    CALL_CENTRE: "headset",
    ADMIN: "user-gear",
    JUDGE: "identification-badge",
}
FUNCTIONS = ("Store Ops", "Supply Chain", "Merchandising", "Digital", "HR")
CALL_CHANNEL = "call_centre_ticket"

# Persona pages (new) and existing dashboard pages, by key. Every page a role may open is listed; anything else
# shows the no-permission state, even when its address is typed in.
PERSONA_PAGES = {
    "judge_hub": ("Judge hub", "identification-badge"),
    "exec_overview": ("Executive overview", "chart-line-up"),
    "my_store": ("My store", "storefront"),
    "work_queue": ("My work queue", "kanban"),
    "reroutes": ("Reroute requests", "arrows-clockwise"),
    "cc_desk": ("Call-centre desk", "headset"),
    "duplicates": ("Duplicate groups", "git-merge"),
    "admin_console": ("Admin console", "gauge"),
    "users": ("Users and roles", "users"),
    "audit": ("Audit log", "list-checks"),
}
ROLE_PAGES = {
    EXECUTIVE: ("exec_overview", "brief", "emerging", "taxonomy", "credibility", "model"),
    REGIONAL_MANAGER: ("brief", "taxonomy"),
    STORE_MANAGER: ("my_store", "taxonomy"),
    FUNCTION_OWNER: ("work_queue", "reroutes", "taxonomy"),
    CALL_CENTRE: ("cc_desk", "duplicates", "taxonomy"),
    ADMIN: ("admin_console", "users", "audit", "reroutes", "*"),  # "*": every existing dashboard page too
    JUDGE: ("judge_hub", "exec_overview", "my_store", "work_queue", "reroutes", "cc_desk", "duplicates",
            "admin_console", "users", "audit", "*"),
}  # fmt: skip
ROLE_LANDING = {r: pages[0] for r, pages in ROLE_PAGES.items()}

ACTIONS = {
    EXECUTIVE: frozenset({"download_brief"}),
    REGIONAL_MANAGER: frozenset({"download_brief"}),
    STORE_MANAGER: frozenset({"acknowledge", "assign", "resolve"}),
    FUNCTION_OWNER: frozenset({"change_status", "request_reroute"}),
    CALL_CENTRE: frozenset({"link_duplicates", "correct_label"}),
    ADMIN: frozenset(
        {"correct_label", "decide_reroute", "manage_users", "view_audit", "change_rule", "download_brief"}
    ),
}
ACTIONS[JUDGE] = frozenset().union(*ACTIONS.values()) | {"view_as"}


@dataclass(frozen=True)
class User:
    """A signed-in person, known only by username, designation, role and scope."""

    username: str
    designation: str
    role: str
    region: str = ""
    store_id: str = ""
    function: str = ""
    is_demo: bool = False

    @property
    def scope_text(self) -> str:
        if self.role == REGIONAL_MANAGER:
            return f"Region: {self.region}"
        if self.role == STORE_MANAGER:
            return f"Store: {self.store_id}"
        if self.role == FUNCTION_OWNER:
            return f"Function: {self.function}"
        if self.role == CALL_CENTRE:
            return "Channel: call-centre tickets"
        return "All regions"


# Actions that change nothing shared ("change_rule" is the wider-P1 toggle, which lives in the visitor's own session).
READ_ACTIONS = frozenset({"download_brief", "view_audit", "view_as", "change_rule"})


def can(user: User | None, action: str) -> bool:
    """Whether ``user`` may take ``action``. With ``DEMO_READONLY`` on, demo accounts keep only the read actions."""
    if user is None or action not in ACTIONS.get(user.role, frozenset()):
        return False
    if user.is_demo and action not in READ_ACTIONS:
        from .config import demo_readonly  # local: config does not import roles, but keep roles import-light

        return not demo_readonly()
    return True


def may_open(user: User | None, page: str, existing_pages: set[str] | None = None) -> bool:
    """Whether ``user`` may open page ``page`` (persona page key or existing dashboard page key)."""
    if user is None:
        return False
    pages = ROLE_PAGES.get(user.role, ())
    if page in pages:
        return True
    return "*" in pages and page not in PERSONA_PAGES and (existing_pages is None or page in existing_pages)


def validate_scope(role: str, region: str, store_id: str, function: str) -> str | None:
    """A reason the scope is incomplete for the role, or None."""
    if role not in ALL_ROLES:
        return f"unknown role {role!r}"
    if role == REGIONAL_MANAGER and not region:
        return "a regional manager needs a region"
    if role == STORE_MANAGER and not store_id:
        return "a store manager needs a store"
    if role == FUNCTION_OWNER and function not in FUNCTIONS:
        return f"a function owner needs one of {', '.join(FUNCTIONS)}"
    return None
