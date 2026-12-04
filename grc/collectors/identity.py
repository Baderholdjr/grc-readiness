"""Identity providers: every active account uses MFA, and accounts nobody uses are switched off.

Checks
  okta.users              Okta: MFA factors enrolled, inactive accounts
  entra.users             Microsoft Entra ID: MFA registered, inactive accounts
  entra.mfa_enforced      Microsoft Entra ID: MFA is *required* (security defaults, or a Conditional Access policy)
  google_workspace.users  Google Workspace: 2-Step Verification enrolled (and optionally enforced), inactive accounts

Sign-in
  Okta              OKTA_BASE_URL (variable) and OKTA_API_TOKEN (secret): a token of a read-only administrator.
  Microsoft Entra   the Azure OIDC sign-in the cloud checks use (azure/login, no stored secret), or MS_TENANT_ID,
                    MS_CLIENT_ID (variables) and MS_CLIENT_SECRET (secret). Graph application permissions:
                    User.Read.All, AuditLog.Read.All, UserAuthenticationMethod.Read.All, Policy.Read.All.
  Google Workspace  the GCP workload-identity sign-in the cloud checks use; the service account is given a
                    read-only admin role in the Admin console (no domain-wide delegation, no key).

Snapshots record the provider's opaque account ids, statuses and dates only: never names, email addresses or
phone numbers. The ids let the client find an account; they mean nothing to anyone else.
"""
from __future__ import annotations

import datetime as dt
import re
import urllib.parse

from . import http
from .base import FAIL, PASS, CheckResult, MissingCredentials, collector, env, parse_time, setting, utcnow

SHOW = 15          # ids listed in a finding
MAX_ROWS = 500     # per-account rows kept in a snapshot
WEAK_OKTA_FACTORS = ["question", "email"]   # not counted as MFA unless the check says otherwise


def evaluate(provider: str, users: list[dict], require_mfa: bool = True, require_enforced: bool = False,
             max_inactive_days: int | None = 90, exclude: list[str] | None = None, truncated: bool = False,
             notes: list[str] | None = None) -> CheckResult:
    """users: [{id, active, mfa (True/False/None = unknown), enforced (same), admin (same),
    last_login (datetime or None = never), created (datetime or None), activity_known (bool)}].

    Fails if an active account (not excluded) has no MFA, MFA not enforced (when required), or has not signed in
    for more than max_inactive_days (an account that never signed in counts from its creation)."""
    exclude = [str(x) for x in (exclude or [])]
    now = utcnow()
    active = [u for u in users if u.get("active")]
    checked = [u for u in active if str(u["id"]) not in exclude]
    no_mfa = [u for u in checked if u.get("mfa") is False]
    mfa_unknown = [u for u in checked if u.get("mfa") is None]
    not_enforced = [u for u in checked if u.get("enforced") is False]
    inactive, activity_unknown = [], []
    rows = []
    for u in checked:
        last, created = u.get("last_login"), u.get("created")
        since = last or created
        idle = (now - since).days if since else None
        if max_inactive_days is not None:
            if not u.get("activity_known", True):
                activity_unknown.append(u)
            elif idle is None or idle > max_inactive_days:
                inactive.append(u)
        rows.append({"id": str(u["id"]), "mfa": u.get("mfa"), "enforced": u.get("enforced"), "admin": u.get("admin"),
                     "last_sign_in": last.date().isoformat() if last else None,
                     "created": created.date().isoformat() if created else None, "idle_days": idle})

    def ids(group):
        return ", ".join(str(u["id"]) for u in group[:SHOW]) + (" ..." if len(group) > SHOW else "")

    def admins(group):
        n = sum(1 for u in group if u.get("admin"))
        return f", including {n} administrator(s)" if n else ""

    findings = []
    if not active:
        findings.append(f"no active accounts found in {provider} (check the sign-in's permissions)")
    if require_mfa and no_mfa:
        findings.append(f"{len(no_mfa)} active account(s) without MFA{admins(no_mfa)}: {ids(no_mfa)}")
    if require_mfa and mfa_unknown:
        findings.append(f"MFA status unavailable for {len(mfa_unknown)} active account(s): {ids(mfa_unknown)}")
    if require_enforced and not_enforced:
        findings.append(f"{len(not_enforced)} active account(s) where MFA is not enforced{admins(not_enforced)}: "
                        f"{ids(not_enforced)}")
    if inactive:
        findings.append(f"{len(inactive)} active account(s) not used for more than {max_inactive_days} days"
                        f"{admins(inactive)}: {ids(inactive)}")
    if activity_unknown:
        findings.append(f"last sign-in unavailable for {len(activity_unknown)} active account(s), so inactivity "
                        "could not be checked")
    findings += notes or []
    missing = [x for x in exclude if not any(str(u["id"]) == x for u in users)]
    with_mfa = sum(1 for u in checked if u.get("mfa"))
    summary = (f"{len(checked)} active account(s) checked: {with_mfa} with MFA, {len(inactive)} inactive"
               + (" [truncated]" if truncated else ""))
    details = {"provider": provider, "accounts": len(users), "active": len(active), "checked": len(checked),
               "with_mfa": with_mfa, "without_mfa": len(no_mfa), "mfa_unknown": len(mfa_unknown),
               "not_enforced": len(not_enforced), "inactive": len(inactive),
               "administrators": sum(1 for u in checked if u.get("admin")),
               "max_inactive_days": max_inactive_days, "excluded": exclude, "excluded_not_found": missing,
               "truncated": truncated, "items": [r["id"] for r in rows], "users": rows[:MAX_ROWS]}
    return CheckResult(FAIL if findings else PASS, summary, details, findings)


# ---------------------------------------------------------------------------------------------- Okta
OKTA_ACTIVE = {"ACTIVE", "PASSWORD_EXPIRED", "LOCKED_OUT", "RECOVERY"}


def _okta() -> tuple[str, dict]:
    base = setting("OKTA_BASE_URL").rstrip("/")
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?", base):
        raise MissingCredentials("OKTA_BASE_URL must look like https://acme.okta.com")
    return base, {"Authorization": f"SSWS {env('OKTA_API_TOKEN')}", "Accept": "application/json"}


def _next_link(headers: dict) -> str | None:
    for part in (headers.get("link") or headers.get("Link") or "").split(","):
        m = re.search(r'<([^>]+)>\s*;\s*rel="next"', part)
        if m:
            return m.group(1)
    return None


@collector("okta.users")
def okta_users(require_mfa: bool = True, max_inactive_days: int | None = 90, exclude: list[str] | None = None,
               weak_factors: list[str] | None = None, max_users: int = 2000) -> CheckResult:
    """Every active Okta account has an active MFA factor (security questions and email don't count, unless
    weak_factors says otherwise) and signed in within max_inactive_days. exclude: break-glass account ids."""
    base, h = _okta()
    weak = {w.lower() for w in (WEAK_OKTA_FACTORS if weak_factors is None else weak_factors)}
    users, url, truncated = [], f"{base}/api/v1/users?limit=200", False
    while url:
        if not url.startswith(base + "/"):
            raise ValueError("Okta pagination left the configured OKTA_BASE_URL")
        page, headers = http.request_with_headers("GET", url, headers=h)
        users.extend(page or [])
        url = _next_link(headers)
        if len(users) >= max_users:
            truncated = bool(url) or len(users) > max_users
            users = users[:max_users]
            break
    admins = set()
    try:
        url = f"{base}/api/v1/iam/assignees/users?limit=100"
        while url and url.startswith(base + "/"):
            page = http.request("GET", url, headers=h) or {}
            admins.update(str(a.get("id")) for a in page.get("value") or [])
            url = ((page.get("_links") or {}).get("next") or {}).get("href")
        admin_known = True
    except http.HTTPError:
        admin_known = False
    rows = []
    for u in users:
        is_active = u.get("status") in OKTA_ACTIVE
        mfa = None
        if is_active and require_mfa:
            factors = http.request("GET", f"{base}/api/v1/users/{urllib.parse.quote(str(u.get('id')))}/factors",
                                   headers=h) or []
            mfa = any(f.get("status") == "ACTIVE" and str(f.get("factorType", "")).lower() not in weak for f in factors)
        rows.append({"id": u.get("id"), "active": is_active, "mfa": mfa,
                     "admin": (str(u.get("id")) in admins) if admin_known else None,
                     "last_login": parse_time(u.get("lastLogin")), "created": parse_time(u.get("created"))})
    return evaluate("Okta", rows, require_mfa, False, max_inactive_days, exclude, truncated)


# ------------------------------------------------------------------------------------ Microsoft Entra ID
GRAPH = "https://graph.microsoft.com/v1.0"


def _graph_headers() -> dict:
    from .docstores import _graph_token
    return {"Authorization": f"Bearer {_graph_token()}", "Accept": "application/json"}


def _graph_list(url: str, h: dict, limit: int) -> tuple[list[dict], bool]:
    items = []
    while url and len(items) <= limit:
        if not url.startswith("https://graph.microsoft.com/"):
            raise ValueError("Graph pagination left graph.microsoft.com")
        page = http.request("GET", url, headers=h) or {}
        items.extend(page.get("value") or [])
        url = page.get("@odata.nextLink")
    return items[:limit], bool(url) or len(items) > limit


def _never(t: dt.datetime | None) -> dt.datetime | None:
    """Providers write 'never' as the epoch or year 1."""
    return None if t is None or t.year < 1980 else t


@collector("entra.users")
def entra_users(require_mfa: bool = True, max_inactive_days: int | None = 90, exclude: list[str] | None = None,
                include_guests: bool = False, max_users: int = 5000) -> CheckResult:
    """Every enabled Entra ID account is registered for MFA and signed in within max_inactive_days.
    Sign-in activity and the MFA registration report need Entra ID P1 or P2; without them the check says so."""
    h = _graph_headers()
    notes = []
    sel = "id,accountEnabled,userType,createdDateTime"
    try:
        users, truncated = _graph_list(f"{GRAPH}/users?$select={sel},signInActivity&$top=999", h, max_users)
        activity_known = True
    except http.HTTPError as exc:
        if exc.status not in (400, 403):
            raise
        users, truncated = _graph_list(f"{GRAPH}/users?$select={sel}&$top=999", h, max_users)
        activity_known = False
        notes.append("sign-in activity is not readable (needs Entra ID P1 or P2 and AuditLog.Read.All)")
    reg = {}
    if require_mfa:
        try:
            details, _ = _graph_list(f"{GRAPH}/reports/authenticationMethods/userRegistrationDetails", h,
                                     max_users * 2)
            reg = {str(d.get("id")): d for d in details}
        except http.HTTPError as exc:
            if exc.status not in (400, 403):
                raise
            notes.append("the MFA registration report is not readable (needs Entra ID P1 or P2 and "
                         "UserAuthenticationMethod.Read.All or AuditLog.Read.All)")
    rows = []
    for u in users:
        if not include_guests and str(u.get("userType", "Member")).lower() == "guest":
            continue
        act = u.get("signInActivity") or {}
        last = _never(parse_time(act.get("lastSuccessfulSignInDateTime") or act.get("lastSignInDateTime")))
        r = reg.get(str(u.get("id")))
        rows.append({"id": u.get("id"), "active": bool(u.get("accountEnabled")),
                     "mfa": (bool(r.get("isMfaRegistered")) if r else None) if require_mfa else None,
                     "admin": bool(r.get("isAdmin")) if r else None,
                     "last_login": last, "created": parse_time(u.get("createdDateTime")),
                     "activity_known": activity_known})
    return evaluate("Microsoft Entra ID", rows, require_mfa, False, max_inactive_days, exclude, truncated, notes)


def _ca_requires_mfa(p: dict) -> bool:
    g = p.get("grantControls") or {}
    return "mfa" in [str(c).lower() for c in g.get("builtInControls") or []] or bool(g.get("authenticationStrength"))


@collector("entra.mfa_enforced")
def entra_mfa_enforced(max_excluded: int = 2) -> CheckResult:
    """MFA is required for everyone: security defaults are on, or an enabled Conditional Access policy requires
    MFA (or an authentication strength) for all users and all applications. Up to max_excluded users may be left
    out of that policy (break-glass accounts); excluded groups and roles fail it, because they can grow unseen."""
    h = _graph_headers()
    sd = http.request("GET", f"{GRAPH}/policies/identitySecurityDefaultsEnforcementPolicy", headers=h) or {}
    if sd.get("isEnabled"):
        return CheckResult(PASS, "security defaults are on: MFA is required for all users",
                           {"security_defaults": True, "policies": []}, [])
    try:
        policies, _ = _graph_list(f"{GRAPH}/identity/conditionalAccess/policies", h, 1000)
    except http.HTTPError as exc:
        if exc.status != 403:
            raise
        return CheckResult(FAIL, "Conditional Access policies are not readable", {"security_defaults": False},
                           ["security defaults are off and Conditional Access policies could not be read "
                            "(needs Policy.Read.All, and Entra ID P1 or P2 for Conditional Access)"])
    rows, good = [], []
    for p in policies:
        c = p.get("conditions") or {}
        users, apps = c.get("users") or {}, c.get("applications") or {}
        row = {"id": p.get("id"), "state": p.get("state"), "requires_mfa": _ca_requires_mfa(p),
               "all_users": "All" in (users.get("includeUsers") or []),
               "all_apps": "All" in (apps.get("includeApplications") or []),
               "excluded_users": len(users.get("excludeUsers") or []),
               "excluded_groups": len(users.get("excludeGroups") or []),
               "excluded_roles": len(users.get("excludeRoles") or [])}
        rows.append(row)
        if row["state"] == "enabled" and row["requires_mfa"] and row["all_users"] and row["all_apps"]:
            good.append(row)
    findings = []
    ok = [r for r in good if r["excluded_users"] <= max_excluded and not r["excluded_groups"] and not r["excluded_roles"]]
    if not good:
        report_only = [r for r in rows if r["state"] == "enabledForReportingButNotEnforced" and r["requires_mfa"]]
        findings.append("security defaults are off and no enabled Conditional Access policy requires MFA for all "
                        "users and all applications" + (f" ({len(report_only)} such policy(ies) in report-only "
                                                        "mode)" if report_only else ""))
    elif not ok:
        r = good[0]
        findings.append(f"the policy requiring MFA leaves out {r['excluded_users']} user(s), {r['excluded_groups']} "
                        f"group(s) and {r['excluded_roles']} role(s); at most {max_excluded} user(s) and no groups "
                        "or roles may be left out")
    return CheckResult(FAIL if findings else PASS,
                       f"{len(ok)} Conditional Access policy(ies) require MFA for everyone" if ok else "MFA is not required for everyone",
                       {"security_defaults": False, "max_excluded": max_excluded,
                        "items": [r["id"] for r in rows], "policies": rows}, findings)


# ------------------------------------------------------------------------------------- Google Workspace
DIRECTORY = "https://admin.googleapis.com/admin/directory/v1/users"


@collector("google_workspace.users")
def google_workspace_users(require_mfa: bool = True, require_enforced: bool = False,
                           max_inactive_days: int | None = 90, exclude: list[str] | None = None,
                           customer: str = "my_customer", max_users: int = 5000) -> CheckResult:
    """Every active Google Workspace account is enrolled in 2-Step Verification (and, with require_enforced, has it
    enforced by policy) and signed in within max_inactive_days. Suspended and archived accounts are not active."""
    if not re.fullmatch(r"my_customer|C[0-9A-Za-z]+", str(customer)):
        return CheckResult(FAIL, "invalid customer id", {"items": []}, ["customer must be my_customer or a C... id"])
    from .docstores import _google_token
    h = {"Authorization": f"Bearer {_google_token(['https://www.googleapis.com/auth/admin.directory.user.readonly'])}",
         "Accept": "application/json"}
    users, token, truncated = [], None, False
    while True:
        params = {"customer": customer, "maxResults": 500, "projection": "basic",
                  "fields": "nextPageToken,users(id,suspended,archived,isEnrolledIn2Sv,isEnforcedIn2Sv,isAdmin,"
                            "isDelegatedAdmin,lastLoginTime,creationTime)"}
        if token:
            params["pageToken"] = token
        page = http.request("GET", DIRECTORY, headers=h, params=params) or {}
        users.extend(page.get("users") or [])
        token = page.get("nextPageToken")
        if len(users) >= max_users:
            truncated = bool(token) or len(users) > max_users
            users = users[:max_users]
            break
        if not token:
            break
    rows = [{"id": u.get("id"), "active": not u.get("suspended") and not u.get("archived"),
             "mfa": bool(u.get("isEnrolledIn2Sv")), "enforced": bool(u.get("isEnforcedIn2Sv")),
             "admin": bool(u.get("isAdmin") or u.get("isDelegatedAdmin")),
             "last_login": _never(parse_time(u.get("lastLoginTime"))), "created": parse_time(u.get("creationTime"))}
            for u in users]
    return evaluate("Google Workspace", rows, require_mfa, require_enforced, max_inactive_days, exclude, truncated)
