"""Identity-provider collectors (Okta, Microsoft Entra ID, Google Workspace) with faked APIs."""
import datetime as dt
import json
import urllib.parse

import pytest

from grc.collectors import cloud, http
from grc.collectors.base import run_check
from tests.test_collectors import FakeHTTP, patched

NOW = dt.datetime.now(dt.timezone.utc)


def iso(days):
    return (NOW - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


# ------------------------------------------------------------------------------------------ Okta
def _okta_user(uid, status="ACTIVE", last=5, created=400):
    return {"id": uid, "status": status, "lastLogin": iso(last) if last is not None else None, "created": iso(created),
            "profile": {"login": f"{uid}@example.com", "email": f"{uid}@example.com"}}


def _okta(monkeypatch, pages, factors, admins=(), admin_status=200):
    calls = []

    def with_headers(method, url, headers=None, **kw):
        calls.append(url)
        assert headers["Authorization"] == "SSWS tok"
        i = 1 if "after=p2" in url else 0
        nxt = {"link": '<https://acme.okta.com/api/v1/users?after=p2&limit=200>; rel="next"'} if i == 0 and len(pages) > 1 else {}
        return pages[i], nxt

    def plain(method, url, headers=None, **kw):
        calls.append(url)
        if "/iam/assignees/users" in url:
            if admin_status != 200:
                raise http.HTTPError(admin_status, "forbidden")
            return {"value": [{"id": a} for a in admins]}
        uid = url.split("/users/")[1].split("/")[0]
        return factors.get(uid, [])

    monkeypatch.setattr(http, "request_with_headers", with_headers)
    monkeypatch.setattr(http, "request", plain)
    monkeypatch.setenv("OKTA_BASE_URL", "https://acme.okta.com")
    monkeypatch.setenv("OKTA_API_TOKEN", "tok")
    return calls


def test_okta_users_mfa_inactivity_admins_and_paging(monkeypatch):
    pages = [[_okta_user("00u1"), _okta_user("00u2", last=200), _okta_user("00u3", last=None, created=10)],
             [_okta_user("00u4"), _okta_user("00u5", status="SUSPENDED", last=900), _okta_user("00u6", status="STAGED", last=None),
              _okta_user("00u7", last=None, created=300)]]
    factors = {"00u1": [{"factorType": "token:software:totp", "status": "ACTIVE"}],
               "00u2": [{"factorType": "push", "status": "ACTIVE"}],
               "00u3": [{"factorType": "question", "status": "ACTIVE"}, {"factorType": "email", "status": "ACTIVE"}],
               "00u4": [{"factorType": "webauthn", "status": "PENDING_ACTIVATION"}],
               "00u7": [{"factorType": "webauthn", "status": "ACTIVE"}]}
    calls = _okta(monkeypatch, pages, factors, admins=["00u4"])
    r = run_check("okta.users", {"max_inactive_days": 90})
    text = " | ".join(r.findings)
    assert r.result == "fail", r.summary
    assert "2 active account(s) without MFA, including 1 administrator(s): 00u3, 00u4" in text
    assert "2 active account(s) not used for more than 90 days: 00u2, 00u7" in text
    assert r.details["active"] == 5 and r.details["accounts"] == 7 and r.details["with_mfa"] == 3
    assert sorted(r.details["items"]) == ["00u1", "00u2", "00u3", "00u4", "00u7"]
    # suspended and staged accounts are not active, so their factors are never fetched
    assert not any("/users/00u5/" in c or "/users/00u6/" in c for c in calls)
    # no names or email addresses in the snapshot
    assert "example.com" not in json.dumps(r.details) + text


def test_okta_exclusions_weak_factors_and_unknown_admins(monkeypatch):
    pages = [[_okta_user("00u1"), _okta_user("00u9", last=500)]]
    factors = {"00u1": [{"factorType": "email", "status": "ACTIVE"}], "00u9": []}
    _okta(monkeypatch, pages, factors, admin_status=403)
    r = run_check("okta.users", {"exclude": ["00u9", "00uGone"], "weak_factors": []})
    assert r.result == "pass", r.findings
    assert r.details["excluded"] == ["00u9", "00uGone"] and r.details["excluded_not_found"] == ["00uGone"]
    assert r.details["users"][0]["admin"] is None        # admin roles unreadable -> unknown, not "no"
    r = run_check("okta.users", {"exclude": ["00u9"]})   # email is weak by default
    assert r.result == "fail" and "without MFA" in r.findings[0]


def test_okta_missing_settings_skip_and_bad_base(monkeypatch):
    monkeypatch.delenv("OKTA_BASE_URL", raising=False)
    monkeypatch.delenv("OKTA_API_TOKEN", raising=False)
    assert run_check("okta.users", {}).result == "skipped"
    monkeypatch.setenv("OKTA_BASE_URL", "http://acme.okta.com/x")
    monkeypatch.setenv("OKTA_API_TOKEN", "tok")
    r = run_check("okta.users", {})
    assert r.result == "skipped" and "OKTA_BASE_URL" in r.summary


def test_okta_paging_cannot_leave_the_tenant(monkeypatch):
    def with_headers(method, url, headers=None, **kw):
        return [_okta_user("00u1")], {"link": '<https://evil.example/api/v1/users?after=x>; rel="next"'}
    monkeypatch.setattr(http, "request_with_headers", with_headers)
    monkeypatch.setattr(http, "request", lambda *a, **k: [])
    monkeypatch.setenv("OKTA_BASE_URL", "https://acme.okta.com")
    monkeypatch.setenv("OKTA_API_TOKEN", "tok")
    r = run_check("okta.users", {})
    assert r.result == "error" and "left the configured" in r.summary


# ------------------------------------------------------------------------------- Microsoft Entra ID
ENTRA_USERS = {"value": [
    {"id": "a1", "accountEnabled": True, "userType": "Member", "createdDateTime": iso(400),
     "signInActivity": {"lastSuccessfulSignInDateTime": iso(3)}},
    {"id": "a2", "accountEnabled": True, "userType": "Member", "createdDateTime": iso(400),
     "signInActivity": {"lastSignInDateTime": iso(120)}},
    {"id": "a3", "accountEnabled": False, "userType": "Member", "createdDateTime": iso(400)},
    {"id": "g1", "accountEnabled": True, "userType": "Guest", "createdDateTime": iso(400),
     "signInActivity": {"lastSuccessfulSignInDateTime": "0001-01-01T00:00:00Z"}}],
    "@odata.nextLink": "https://graph.microsoft.com/v1.0/users?$skiptoken=p2"}
ENTRA_PAGE2 = {"value": [{"id": "a4", "accountEnabled": True, "userType": "Member", "createdDateTime": iso(20),
                          "signInActivity": {}}]}
ENTRA_REG = {"value": [{"id": "a1", "isMfaRegistered": True, "isAdmin": True},
                       {"id": "a2", "isMfaRegistered": False, "isAdmin": True},
                       {"id": "a4", "isMfaRegistered": True, "isAdmin": False}]}
SECRET = {"MS_TENANT_ID": "t", "MS_CLIENT_ID": "c", "MS_CLIENT_SECRET": "s"}


def test_entra_users_mfa_inactivity_and_guests():
    fake = FakeHTTP({"login.microsoftonline.com": {"access_token": "tok"},
                     "skiptoken=p2": ENTRA_PAGE2, "/v1.0/users?": ENTRA_USERS,
                     "userRegistrationDetails": ENTRA_REG})
    restore = patched(fake, SECRET)
    try:
        r = run_check("entra.users", {})
        text = " | ".join(r.findings)
        assert r.result == "fail"
        assert "1 active account(s) without MFA, including 1 administrator(s): a2" in text
        assert "1 active account(s) not used for more than 90 days, including 1 administrator(s): a2" in text
        assert sorted(r.details["items"]) == ["a1", "a2", "a4"]     # disabled and guest accounts left out
        r = run_check("entra.users", {"include_guests": True})
        assert "g1" in r.details["items"]
        assert "MFA status unavailable for 1 active account(s): g1" in " | ".join(r.findings)
        # year-1 "never" counts from creation, so the guest is inactive too
        assert "a2, g1" in " | ".join(r.findings)
    finally:
        restore()


def test_entra_users_without_p1_says_so_instead_of_passing():
    def users(url, params):
        if "signInActivity" in url:
            raise http.HTTPError(403, "Neither tenant is B2C or tenant doesn't have premium license")
        return {"value": [{"id": "a1", "accountEnabled": True, "userType": "Member", "createdDateTime": iso(400)}]}

    def reg(url, params):
        raise http.HTTPError(403, "premium license required")
    fake = FakeHTTP({"login.microsoftonline.com": {"access_token": "tok"}, "userRegistrationDetails": reg,
                     "/v1.0/users?": users})
    restore = patched(fake, SECRET)
    try:
        r = run_check("entra.users", {})
        text = " | ".join(r.findings)
        assert r.result == "fail"
        assert "needs Entra ID P1 or P2" in text and "MFA status unavailable" in text
        assert "last sign-in unavailable for 1" in text
    finally:
        restore()


def test_graph_token_uses_azure_sign_in_when_no_secret(monkeypatch):
    seen = []

    def cli(argv):
        seen.append(argv)
        return {"accessToken": "from-az"}
    monkeypatch.setattr(cloud, "_cli_runner", cli)
    monkeypatch.delenv("MS_CLIENT_SECRET", raising=False)
    fake = FakeHTTP({"identitySecurityDefaultsEnforcementPolicy": {"isEnabled": True}})
    restore = patched(fake, {})
    try:
        r = run_check("entra.mfa_enforced", {})
        assert r.result == "pass" and "security defaults" in r.summary
        assert seen[0][:4] == ["az", "account", "get-access-token", "--resource-type"]
        assert not any(urllib.parse.urlparse(u).hostname == "login.microsoftonline.com" for u, _ in fake.calls)
    finally:
        restore()
    monkeypatch.setattr(cloud, "_cli_runner", None)
    monkeypatch.setattr("shutil.which", lambda name: None)
    r = run_check("entra.mfa_enforced", {})
    assert r.result == "skipped" and "MS_CLIENT_SECRET is not set" in r.summary


def _policy(pid, state="enabled", mfa=True, users=("All",), apps=("All",), ex_users=(), ex_groups=()):
    return {"id": pid, "state": state,
            "conditions": {"users": {"includeUsers": list(users), "excludeUsers": list(ex_users),
                                     "excludeGroups": list(ex_groups)},
                           "applications": {"includeApplications": list(apps)}},
            "grantControls": {"builtInControls": ["mfa"] if mfa else ["block"]}}


@pytest.mark.parametrize("policies,result,words", [
    ([_policy("p1", ex_users=["bg1", "bg2"])], "pass", "1 Conditional Access policy"),
    ([_policy("p1", ex_users=["bg1", "bg2", "x"])], "fail", "leaves out 3 user(s)"),
    ([_policy("p1", ex_groups=["grp"])], "fail", "1 group(s)"),
    ([_policy("p1", state="enabledForReportingButNotEnforced")], "fail", "1 such policy(ies) in report-only"),
    ([_policy("p1", users=("u1",)), _policy("p2", apps=("app1",)), _policy("p3", mfa=False)], "fail", "no enabled"),
])
def test_entra_mfa_enforced_conditional_access(policies, result, words):
    fake = FakeHTTP({"login.microsoftonline.com": {"access_token": "tok"},
                     "identitySecurityDefaultsEnforcementPolicy": {"isEnabled": False},
                     "conditionalAccess/policies": {"value": policies}})
    restore = patched(fake, SECRET)
    try:
        r = run_check("entra.mfa_enforced", {})
        assert r.result == result and words in (r.summary + " | " + " | ".join(r.findings)), (r.summary, r.findings)
    finally:
        restore()


# ------------------------------------------------------------------------------------ Google Workspace
def _gw(uid, enrolled=True, enforced=True, last=3, created=400, **extra):
    return {"id": uid, "isEnrolledIn2Sv": enrolled, "isEnforcedIn2Sv": enforced,
            "lastLoginTime": iso(last) if last is not None else "1970-01-01T00:00:00.000Z",
            "creationTime": iso(created), "primaryEmail": f"{uid}@example.com", **extra}


def test_google_workspace_users(monkeypatch):
    from grc.collectors import docstores
    scopes = []
    monkeypatch.setattr(docstores, "_google_token", lambda s=None: scopes.append(s) or "tok")
    pages = {None: {"users": [_gw("101"), _gw("102", enrolled=False, enforced=False, isAdmin=True),
                              _gw("103", last=None, created=200)], "nextPageToken": "t2"},
             "t2": {"users": [_gw("104", enforced=False), _gw("105", suspended=True, enrolled=False),
                              _gw("106", archived=True, last=None)]}}
    fake = FakeHTTP({"admin.googleapis.com": lambda url, params: pages[params.get("pageToken")]})
    restore = patched(fake, {})
    try:
        r = run_check("google_workspace.users", {})
        text = " | ".join(r.findings)
        assert r.result == "fail"
        assert scopes[0] == ["https://www.googleapis.com/auth/admin.directory.user.readonly"]
        assert "1 active account(s) without MFA, including 1 administrator(s): 102" in text
        assert "not used for more than 90 days: 103" in text and "not enforced" not in text
        assert sorted(r.details["items"]) == ["101", "102", "103", "104"]
        assert "example.com" not in json.dumps(r.details) + text
        r = run_check("google_workspace.users", {"require_enforced": True, "max_inactive_days": None,
                                                 "exclude": ["102"]})
        assert r.findings == ["1 active account(s) where MFA is not enforced: 104"]
        assert run_check("google_workspace.users", {"customer": "x' or 1"}).result == "fail"
    finally:
        restore()


def test_no_active_accounts_is_a_finding(monkeypatch):
    from grc.collectors import docstores
    monkeypatch.setattr(docstores, "_google_token", lambda s=None: "tok")
    restore = patched(FakeHTTP({"admin.googleapis.com": {"users": []}}), {})
    try:
        r = run_check("google_workspace.users", {})
        assert r.result == "fail" and "no active accounts" in r.findings[0]
    finally:
        restore()


def test_identity_checks_run_in_sandbox(tmp_path, monkeypatch):
    import yaml

    from grc import sandbox

    class M:
        root = tmp_path
        engagement = {"sandbox": {"enabled": True}}
    (tmp_path / "sandbox").mkdir()
    (tmp_path / "sandbox" / "http.yaml").write_text(yaml.safe_dump({
        "/api/v1/users": [_okta_user("00u1")],
        "/api/v1/iam/assignees/users": {"value": []},
        "/api/v1/users/00u1/factors": [{"factorType": "push", "status": "ACTIVE"}],
        "/admin/directory/v1/users": {"users": [_gw("101")]},
        "/v1.0/policies/identitySecurityDefaultsEnforcementPolicy": {"isEnabled": True}}))
    for k in ("OKTA_BASE_URL", "OKTA_API_TOKEN", "MS_TENANT_ID", "MS_CLIENT_ID", "MS_CLIENT_SECRET"):
        monkeypatch.delenv(k, raising=False)
    sandbox.configure(M)
    try:
        assert run_check("okta.users", {}).result == "pass"
        assert run_check("google_workspace.users", {}).result == "pass"
        assert run_check("entra.mfa_enforced", {}).result == "pass"
    finally:
        M.engagement = {}
        sandbox.configure(M)
