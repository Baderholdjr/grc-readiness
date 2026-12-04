"""Client site: a small website where the client's people see their readiness and answer requests.

`grc portal --out DIR` writes a deployable bundle:

  DIR/public/index.html, app.js, app.css   the site (static, no third-party code)
  DIR/public/portal.json                  everything the site shows, built from the engagement record
  DIR/worker.js                           the Cloudflare Worker: checks the login, serves the site,
                                          turns an answer into a pull request
  DIR/wrangler.toml                       deployment settings (worker name, repository, Access app)

What the site may and may not do:
  - It shows the same plain-language content as the client view (no hours, budget, risks or rule codes).
  - An answer becomes engagement/submissions/SUB-….yaml in a pull request. The analyst reviews it like any
    other change. A submission never changes a control, gap or evidence status by itself.

Several frameworks: pass more than one engagement directory (`--engagement` on the command, `extra` here);
each becomes a tab, and requests are tagged with the framework they belong to.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
from pathlib import Path

from . import client_view
from .model import ENGINE, LEGS, Engagement, to_date

SITE = ENGINE / "portal"
SUB_STATUSES = ("received", "accepted", "needs_more", "withdrawn")

WHY = {
    "Gap": "We found this during the readiness review. Closing it is part of the plan we agreed with you.",
    "Opportunity for improvement": "The internal audit suggested this. It is optional, but auditors like to see that suggestions are considered.",
    "Minor nonconformity": "The internal audit found this. External auditors check that findings like this are corrected.",
    "Major nonconformity": "The internal audit found this, and it would block {goal} until it is corrected.",
    "Policy / procedure": "Auditors expect a current, approved document that says how this is done.",
    "Impact assessment": "Each AI system needs a written assessment of how it could affect people, approved before use and kept up to date.",
    "Management review action": "Your leadership agreed this action at the management review.",
}
STATE_WORDS = {"Ready": "Done", "In progress": "Under way", "Unverified claim": "You've told us; we're checking",
               "Not started": "Not started", "Excluded": "Not applicable", "Missing": "Not started"}
LEG_STATUS = {"verified": "checked", "partial": "partly checked", "claimed": "told to us, not yet checked",
              "not_started": "not started"}
NO_ACTION = "no action needed"


def request_key(framework: str, kind: str, ref: str, asks: list[str] | None = None) -> str:
    """Stable id for a request: the same request keeps its id across builds, so answers stay attached.

    For a requirement the open asks are part of the id: when what we need changes (for example the
    document is accepted and now records are needed), it is a new request, and an earlier "Accepted"
    answer no longer hides it."""
    extra = "|" + "\n".join(asks) if asks else ""
    return hashlib.sha256(f"{framework}|{kind}|{ref}{extra}".encode()).hexdigest()[:12]


def item_key(framework: str, item: dict) -> str:
    asks = [str(a) for a in item["ask"] if a] if item["kind"] == "Requirement" else None
    return request_key(framework, item["kind"], item["ref"], asks)


def _d(v) -> dt.date | None:
    try:
        return to_date(v)
    except (TypeError, ValueError):
        return None


def submissions_by_key(model: Engagement) -> dict[str, dict]:
    """The latest well-formed submission for each request key."""
    latest: dict[str, dict] = {}
    for sid, s in model.submissions.items():
        # withdrawn answers (duplicates, sent by mistake) never hide an earlier accepted one
        if not isinstance(s, dict) or s.get("_error") or s.get("status") not in SUB_STATUSES or s.get("status") == "withdrawn":
            continue
        if s.get("change"):            # a proposed change, not an answer to a request
            continue
        req = s.get("request") if isinstance(s.get("request"), dict) else {}
        key = str(req.get("key") or "")
        at = str(s.get("submitted_at") or "")
        if key and (key not in latest or at >= latest[key]["at"]):
            latest[key] = {"id": sid, "at": at, "status": s["status"], "note": str(s.get("note") or "")}
    return latest


EDIT_KINDS = ("implementation", "owner_email", "evidence")


def edit_kinds(model: Engagement) -> list[str]:
    """The changes client staff may propose from the client site. The engine decides the most they can do
    (EDIT_KINDS); `portal.edits` in engagement.yaml can narrow it, never widen it."""
    want = (model.engagement.get("portal") or {}).get("edits")
    if want is None:
        return list(EDIT_KINDS)
    return [k for k in EDIT_KINDS if k in (want or [])]


def _repo_path(model: Engagement, p: Path) -> str | None:
    """A record file as the Worker writes it (engagement/...), or None when it isn't in the main engagement
    folder (the Worker only writes there)."""
    if model.engagement_dir.name != "engagement":
        return None
    try:
        rel = Path(p).resolve().relative_to(model.engagement_dir.resolve())
    except ValueError:
        return None
    path = "engagement/" + rel.as_posix()
    return path if re.fullmatch(r"engagement/[A-Za-z0-9._()&,+ /-]+\.yaml", path) and ".." not in path else None


def share_implementation(model: Engagement) -> bool:
    """Whether the record's implementation statements are shown to client staff. Off by default: they are often
    our working notes. Without it, a client can still propose a statement; the reviewer merges it."""
    return bool((model.engagement.get("portal") or {}).get("share_implementation"))


def _edit(model: Engagement, rid: str, kinds: list[str]) -> dict | None:
    """What a client may change on a requirement's card: its implementation statement, and evidence links."""
    if not {"implementation", "evidence"} & set(kinds):
        return None
    path = _repo_path(model, model.control_files[rid]) if rid in model.control_files else None
    if not path:
        return None
    c = model.controls.get(rid) or {}
    return {"path": path if "implementation" in kinds else None,
            "implementation": (str(c.get("implementation") or "") if share_implementation(model) else None)
            if "implementation" in kinds else None,
            "shared": share_implementation(model),
            "evidence": "evidence" in kinds and bool(_repo_path(model, model.engagement_dir / "evidence" / "index.yaml"))}


def _owners(model: Engagement, kinds: list[str]) -> dict | None:
    if "owner_email" not in kinds:
        return None
    path = _repo_path(model, model.engagement_dir / "owners.yaml")
    if not path or not (model.engagement_dir / "owners.yaml").exists():
        return None
    import hashlib
    # only roles marked `client: true` in owners.yaml: an allow-list, so a role of ours is never offered by mistake
    roles = [o for o in model.owners if isinstance(o, dict) and o.get("role") and o.get("client") is True] \
        if isinstance(model.owners, list) else []
    return {"path": path, "roles": [{"key": hashlib.sha256(("role:" + str(o["role"])).encode()).hexdigest()[:12],
                                      "role": str(o["role"]), "email": str(o.get("email") or "")} for o in roles]}


def _requests(model: Engagement, subs: dict[str, dict], primary: bool = True) -> list[dict]:
    fw = model.engagement.get("framework", "")
    req_index = model.requirement_index
    kinds = edit_kinds(model) if primary else []
    out = []
    for i in client_view.items(model):
        asks = [str(a) for a in i["ask"] if a]
        aggregate = i["kind"] == "Requirements"            # "N without an owner": the lead resolves it with the client
        action = not aggregate and not all(NO_ACTION in a.lower() for a in asks)
        key = item_key(fw, i)
        r = req_index.get(i["ref"]) if i["kind"] == "Requirement" else None
        if r:
            why = f"{model.catalog['framework'].get('short_name')} asks for this: {str(r.get('intent') or '').rstrip('.')}."
            examples = [str(x) for x in r.get("evidence_examples") or []]
        else:
            why = WHY.get(i["kind"], "").replace("{goal}", model.term("goal"))
            examples = ["The completed document, approved by its owner"] if i["kind"] == "Policy / procedure" else []
        if aggregate:
            why = "Each requirement needs one accountable person at your organization. Your engagement lead will agree these with you."
            asks = asks[:1]
        sub = subs.get(key)
        title = i["title"]
        if title in req_index and i["kind"] != "Requirement":   # findings name their requirement by number
            title = f"{req_index[title].get('title', title)} (requirement {title})"
        if not title:
            title = asks[0][:90] + ("…" if len(asks[0]) > 90 else "") if asks else f"{i['kind']} {i['ref']}"
        out.append({
            "key": key, "framework": fw, "kind": i["kind"], "ref": i["ref"], "title": title, "owner": i["owner"],
            "due": i["due"].isoformat() if i["due"] else None, "overdue": i["overdue"], "asks": asks, "why": why,
            "examples": examples, "action": action, "answerable": not aggregate,
            "source": model.source_note(i["ref"]) if r else "",
            "submission": {"status": sub["status"], "at": sub["at"][:10], "note": sub["note"]} if sub else None,
            "edit": None,   # changes are proposed from the Progress page, under its own key
        })
    return out


def edit_key(model: Engagement, rid: str) -> str:
    """The key a requirement's changes are sent under from the Progress page."""
    return hashlib.sha256(f"edit:{model.engagement.get('framework', '')}:{rid}".encode()).hexdigest()[:12]


def _areas(model: Engagement, primary: bool = True) -> list[dict]:
    from .rules import leg_effective, requirement_state
    # the Worker writes only to the main engagement's repository: other frameworks' tabs are read only
    kinds = edit_kinds(model) if primary else []
    groups = [g for g in model.catalog.get("groups") or [] if isinstance(g, dict)]
    out = []
    for g in groups:
        reqs = []
        for r in model.requirements:
            if str(r.get("group")) != str(g.get("id")) or not model.in_category_scope(r["id"]):
                continue
            state = requirement_state(model, r["id"])
            test = (model.controls.get(r["id"]) or {}).get("test") or {}
            reqs.append({"id": r["id"], "key": edit_key(model, r["id"]), "edit": _edit(model, r["id"], kinds),
                         "title": r.get("title", ""), "source": model.source_note(r["id"]), "kind": r.get("kind", ""),
                         "kind_label": model.kind(model.effective_kind(r))["label"], "state": state,
                         "plain": STATE_WORDS.get(state, state),
                         "legs": {k: LEG_STATUS.get(leg_effective(model, test.get(k) or {}), "not started") for k in LEGS}})
        if not reqs:
            continue
        applicable = [x for x in reqs if x["state"] != "Excluded"]
        sec, note = _section(model, g, reqs)
        out.append({"id": str(g.get("id")), "title": g.get("title", ""), "section": sec, "section_note": note,
                    "total": len(applicable),
                    "ready": sum(1 for x in applicable if x["state"] == "Ready"),
                    "underway": sum(1 for x in applicable if x["state"] in ("In progress", "Unverified claim")),
                    "requirements": reqs})
    return out


def _section(model: Engagement, group: dict, reqs: list[dict]) -> tuple[str, str]:
    """Which heading an area sits under on the Progress page. ISO: the management system clauses, then the
    Annex A controls. SOC 2: one heading per category (Security first, then the optional ones chosen)."""
    first = model.requirement_index.get(reqs[0]["id"], {}) if reqs else {}
    cat = model.category_index.get(str(first.get("category") or ""))
    if cat:
        return (str(cat.get("title")), "" if cat.get("required") else
                "An optional part of SOC 2 your organization chose to include in its report.")
    if str(group.get("id", "")).startswith("A."):
        return ("Controls", "Reference controls your organization applies where relevant. Ones that don't apply are "
                            "marked as such, with a recorded reason.")
    return ("Management system requirements", "")


def _path(model: Engagement) -> dict:
    e = model.engagement
    names = {str(p.get("id")): p.get("objective") for p in model.playbook.get("phases") or [] if isinstance(p, dict)}
    phases = []
    for p in e.get("phases") or []:
        if isinstance(p, dict) and _d(p.get("start")) and _d(p.get("end")):
            phases.append({"id": str(p.get("id")), "label": str(p.get("label") or ""),
                           "name": str(p.get("objective") or names.get(str(p.get("id"))) or p.get("id")),
                           "start": _d(p["start"]).isoformat(), "end": _d(p["end"]).isoformat()})
    d = e.get("dates") or {}
    stages = [{"name": n, "date": _d(d.get(k)).isoformat()} for k, n in
              (("stage1", model.term("stage1")), ("stage2", model.term("stage2"))) if _d(d.get(k))]
    return {"phases": phases, "stages": stages,
            # phases and audit stages are drawn on the path; list only the other dated events
            "upcoming": [{"date": x.isoformat(), "text": t} for x, t in client_view.milestones(model)
                         if not t.startswith("Phase starts") and t not in client_view.stage_names(model)]}


def framework_data(model: Engagement, subs: dict[str, dict] | None = None, primary: bool = True) -> dict:
    """One framework tab. `subs`: submissions by request key; answers from every tab are stored in the
    main engagement (the Worker writes to one repository folder), so the caller passes those."""
    from .rules import metrics
    m = metrics(model)
    reqs = _requests(model, submissions_by_key(model) if subs is None else subs, primary)
    needs = [r for r in reqs if r["action"]]
    overdue = sum(1 for r in needs if r["overdue"])
    fw = model.catalog["framework"]
    return {
        "key": model.engagement.get("framework", ""), "name": fw.get("short_name", ""), "full_name": fw.get("name", ""),
        "system": fw.get("management_system", ""),
        "terms": {"goal": model.term("goal"), "stage1": model.term("stage1"), "stage2": model.term("stage2"),
                  "countdown": model.term("countdown"), "review_ref": model.term("review_ref"),
                  "corrective_ref": model.term("corrective_ref")},
        "glossary": [{"term": str(g.get("term")), "plain": str(g.get("plain")), "tech": str(g.get("tech") or "")}
                     for g in model.playbook.get("glossary") or [] if isinstance(g, dict) and g.get("term")],
        "ready": m["requirements_ready"], "applicable": m["requirements_applicable"], "checks_pct": m["legs_verified_pct"],
        "attention": bool(overdue or m.get("nc_open_major")), "overdue": overdue, "open_requests": len(needs),
        "nc_major_open": int(m.get("nc_open_major") or 0), "impact_assessments": model.uses_impact_assessments,
        "stats": [{"label": a, "value": b} for a, b in client_view.overview(model)],
        "path": _path(model), "areas": _areas(model, primary), "requests": reqs,
    }


def data(model: Engagement, extra: list[Engagement] | None = None) -> dict:
    cv = model.engagement.get("client_view") or {}
    models = [model] + list(extra or [])
    subs = submissions_by_key(model)
    for m in extra or []:            # an engagement used on its own may hold answers too
        for k, v in submissions_by_key(m).items():
            if k not in subs or v["at"] > subs[k]["at"]:
                subs[k] = v
    return {
        "schema": 1,
        "client": model.client,
        "as_of": model.today.isoformat(),
        "intro": str(cv.get("intro") or ""),
        "contact": str(cv.get("contact") or ""),
        "sandbox": bool((model.engagement.get("sandbox") or {}).get("enabled")),
        "frameworks": _merge_shared(models, [framework_data(m, subs, primary=(m is model)) for m in models]),
        "owners": _owners(model, edit_kinds(model)),
        "edits": edit_kinds(model),
    }


def _merge_shared(models: list[Engagement], fws: list[dict]) -> list[dict]:
    """A requirement request that a reviewed *equivalent* mapping ties to an open request of the first framework
    is shown once, on the first framework's tab, marked "also counts toward ..." (one answer serves both)."""
    from . import mappings
    if len(fws) < 2:
        return fws
    first, first_fw = fws[0], models[0].engagement.get("framework", "")
    by_ref = {r["ref"]: r for r in first["requests"] if r["kind"] == "Requirement" and r["action"]}
    for m, f in zip(models[1:], fws[1:]):
        eq = mappings.equivalents(m, first_fw)
        kept = []
        for r in f["requests"]:
            target = next((by_ref[o] for o in sorted(eq.get(r["ref"], ())) if o in by_ref), None) if r["kind"] == "Requirement" else None
            if target is None or r.get("submission"):     # keep a request the client already answered visible
                if target is not None:
                    target.setdefault("also", []).append(f"{f['name']} {r['ref']}")
                kept.append(r)
                continue
            target.setdefault("also", []).append(f"{f['name']} {r['ref']}")
        f["requests"] = kept
        needs = [r for r in kept if r["action"]]
        f["open_requests"], f["overdue"] = len(needs), sum(1 for r in needs if r["overdue"])
        f["attention"] = bool(f["overdue"] or f.get("nc_major_open"))
    return fws


def _toml(v: str) -> str:
    """A TOML basic string. JSON escaping is compatible, but without \\u escapes for non-ASCII
    (TOML rejects surrogate pairs) and with control characters removed."""
    v = re.sub(r"[\x00-\x1f\x7f\ud800-\udfff]", "", str(v))
    return json.dumps(v, ensure_ascii=False)


def worker_name(model: Engagement) -> str:
    cfg = model.engagement.get("portal") or {}
    name = str(cfg.get("worker_name") or "")
    if not name:
        base = re.sub(r"\(.*?\)", "", model.client).lower()
        if not re.search(r"[a-z0-9]", base):        # e.g. "(Example Client)"
            base = model.client.lower()
        name = "grc-portal-" + "-".join(re.findall(r"[a-z0-9]+", base))[:40]
    return name.strip("-")[:63]


def wrangler_toml(model: Engagement, repo: str) -> str:
    cfg = model.engagement.get("portal") or {}
    team = str(cfg.get("access_team") or "")
    domains = ",".join(str(x).lower() for x in cfg.get("allowed_email_domains") or [])
    return "\n".join([
        "# Generated by `grc portal`. Change the settings in engagement.yaml (portal:), not here.",
        f"name = {_toml(worker_name(model))}",
        'main = "worker.js"',
        'compatibility_date = "2025-06-01"',
        "workers_dev = true",
        "",
        "[observability]",
        "enabled = true               # Worker logs in the Cloudflare dashboard (no answer text is logged)",
        "",
        "[assets]",
        'directory = "public"',
        'binding = "ASSETS"',
        "run_worker_first = true      # every request, pages included, passes the login check",
        "",
        "[vars]",
        f"GITHUB_REPO = {_toml(repo)}",
        f"BASE_BRANCH = {_toml(cfg.get('base_branch') or 'main')}",
        f"ACCESS_TEAM = {_toml(team)}",
        f"ACCESS_AUD = {_toml(cfg.get('access_aud') or '')}",
        f"ALLOWED_EMAIL_DOMAINS = {_toml(domains)}",
        "# Secret, set by the deploy workflow from PORTAL_GITHUB_TOKEN: GITHUB_TOKEN",
        "",
    ])


def build(model: Engagement, out: Path, repo: str = "", extra: list[Engagement] | None = None) -> list[str]:
    out = Path(out)
    pub = out / "public"
    if pub.exists():
        shutil.rmtree(pub)
    pub.mkdir(parents=True)
    for name in ("index.html", "app.js", "app.css"):
        shutil.copyfile(SITE / "site" / name, pub / name)
    shutil.copyfile(SITE / "worker.js", out / "worker.js")
    shutil.copyfile(SITE / "access.js", out / "access.js")
    shutil.copyfile(SITE / "yamledit.js", out / "yamledit.js")
    shutil.copyfile(SITE / "recordcheck.js", out / "recordcheck.js")
    shutil.copyfile(ENGINE / "workspace" / "vendor" / "js-yaml.mjs", out / "js-yaml.mjs")
    d = data(model, extra)
    (pub / "portal.json").write_text(json.dumps(d, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    (out / "wrangler.toml").write_text(wrangler_toml(model, repo), encoding="utf-8")
    log = [f"client site written to {out}/ (worker {worker_name(model)})"]
    for f in d["frameworks"]:
        log.append(f"  {f['name']}: {f['ready']} of {f['applicable']} requirements ready; "
                   f"{f['open_requests']} request(s) need the client, {f['overdue']} overdue")
    cfg = model.engagement.get("portal") or {}
    if not (cfg.get("access_team") and cfg.get("access_aud")):
        log.append("  note: portal.access_team / portal.access_aud are not set - the deployed site will refuse every "
                   "request until they are (see docs/CLIENT-SITE.md)")
    if not repo:
        log.append("  note: no repository given (--repo or $GITHUB_REPOSITORY) - answers cannot be sent")
    return log


# ------------------------------------------------------------------ analyst report
def report(model: Engagement, out: Path) -> list[tuple[str, str, str]]:
    """submissions.md: answers from the client site, newest first, waiting ones on top."""
    if not model.submissions:
        return []
    from .client_view import md
    rows = []
    for sid, s in model.submissions.items():
        if not isinstance(s, dict) or s.get("_error"):
            rows.append(("0", sid, "unreadable", "", "", "", ""))
            continue
        req = s.get("request") if isinstance(s.get("request"), dict) else {}
        rows.append(("0" if s.get("status") == "received" else "1", sid, str(s.get("status")), str(s.get("submitted_at") or "")[:10],
                     f"{req.get('kind', '')} {req.get('ref', '')}", str(s.get("submitted_by") or ""),
                     ", ".join(str(e) for e in s.get("evidence") or [])))
    rows.sort(key=lambda r: r[3], reverse=True)   # newest first ...
    rows.sort(key=lambda r: r[0])                 # ... with the ones waiting for review on top (stable sort)
    waiting = sum(1 for r in rows if r[2] == "received")
    L = ["# Client submissions\n\n",
         f"Answers sent from the client site. {waiting} waiting for review. To review one, edit its file in "
         "`engagement/submissions/`: set `status` (accepted, needs_more with a `note` the client will see, or withdrawn) and "
         "`reviewed_by`, and file any evidence in `evidence/index.yaml` (list it under `evidence:`). A submission never changes "
         "a control's status by itself.\n\n",
         "| Submission | Status | Sent | Request | From | Evidence filed |\n|---|---|---|---|---|---|\n"]
    L += [f"| {md(r[1])} | {md(r[2])} | {md(r[3])} | {md(r[4])} | {md(r[5])} | {md(r[6])} |\n" for r in rows]
    (out / "submissions.md").write_text("".join(L), encoding="utf-8")
    return [("Client submissions", "submissions.md", f"{len(rows)} answer(s) from the client site, {waiting} waiting for review")]
