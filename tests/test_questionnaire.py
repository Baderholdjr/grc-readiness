"""Security questionnaires (HECVAT 4): definition, import, draft, validation, fill, learn.

The real HECVAT workbook is EDUCAUSE's and isn't in this repository. These tests build a small workbook with
the same layout (sheets, columns, dropdowns, formulas). Set GRC_HECVAT_WORKBOOK to a real HECVAT 4 workbook to
also run the import against it.
"""
import datetime as dt
import os
import re
import zipfile
from pathlib import Path

import openpyxl
import pytest
import yaml
from openpyxl.worksheet.datavalidation import DataValidation

from grc import program as P
from grc import questionnaire as Q
from grc.cli import main
from grc.model import ENGINE

TODAY = dt.date(2026, 11, 6)
DEF = ENGINE / "questionnaires" / "hecvat-4.yaml"
SHEETS = ["START HERE", "Organization", "Product", "Infrastructure", "IT Accessibility", "Case-Specific", "AI", "Privacy"]
# id, sheet, our own made-up question text, compliant answer
ROWS = [
    ("GNRL-01", "START HERE", "Provider name", "Not scored"),
    ("GNRL-02", "START HERE", "Product name", "Not scored"),
    ("REQU-01", "START HERE", "Cloud offering?", "Not scored"),
    ("REQU-06", "START HERE", "Card data?", "Not scored"),
    ("COMP-03", "START HERE", "No outages last year?", "Yes"),
    ("PPPR-08", "Organization", "Written security policy?", "Yes"),
    ("CHNG-01", "Organization", "Tell customers about big changes?", "Yes"),
    ("DATA-01", "Product", "Public IP addresses on data hosts?", "No"),
    ("PCID-01", "Case-Specific", "Card industry attestation?", "Yes"),
]


def make_workbook(path: Path) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for s in SHEETS:
        wb.create_sheet(s)
    q = wb.create_sheet("Questions")
    ar = wb.create_sheet("Auto Responses")
    ar["A36"] = "Version 4.1.4"
    for i, v in enumerate(["Yes", "No", "N/A"], start=3):
        ar[f"J{i}"] = v
    q["A2"], q["B2"], q["O2"], q["U2"] = "New ID", "Question", "Standard Guidance", "Compliant Response"
    for i, (qid, _, text, comp) in enumerate(ROWS, start=3):
        q[f"A{i}"], q[f"B{i}"], q[f"O{i}"], q[f"U{i}"] = qid, text, "Some guidance.", comp
    dv = {s: DataValidation(type="list", formula1="'Auto Responses'!$J$3:$J$5", allow_blank=True) for s in SHEETS}
    rownum = {s: 13 for s in SHEETS}
    for qid, sheet, _, _ in ROWS:
        ws = wb[sheet]
        r = rownum[sheet]
        ws[f"A{r}"] = qid
        ws[f"B{r}"] = f'=VLOOKUP($A{r},Questions!$A$2:$X$333,2,0)&""'
        if not qid.startswith("GNRL"):
            dv[sheet].add(f"C{r}")
        rownum[sheet] += 1
    org = wb["Organization"]           # the general questions repeat on each tab, filled from START HERE
    org["A40"], org["C40"] = "GNRL-01", "=VLOOKUP($A40,'START HERE'!$A$13:$C$21,3,0)&\"\""
    for s in SHEETS:
        if dv[s].sqref:
            wb[s].add_data_validation(dv[s])
    wb.save(path)
    return path


def _ev(edir, eid="EV-001"):
    (edir / "evidence" / "index.yaml").write_text(yaml.safe_dump({"evidence": [
        {"id": eid, "title": "Information security policy, approved", "type": "record", "location": "drive://x",
         "collected": "2026-11-01", "approved_by": "CISO", "approved_on": "2026-11-01", "valid_for_days": 365}]}))


def _ready(edir, rid):
    f = edir / "controls" / f"{rid}.yaml"
    d = yaml.safe_load(f.read_text())
    d["owner"] = "CISO"
    for leg in d["test"]:
        d["test"][leg] = {"status": "verified", "evidence": ["EV-001"], "verified_by": "Lead", "verified_on": "2026-11-02"}
    f.write_text(yaml.safe_dump(d, sort_keys=False))


def setup_repo(tmp_path, with_program=True) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    if with_program:
        e = root / "engagement"
        assert main(["--engagement", str(e), "new-engagement", "--client", "Larch & Finch", "--start", "2026-11-02",
                     "--stage1", "2027-02-01", "--stage2", "2027-04-01", "--framework", "iso27001",
                     "--intake", str(root / "intake"), "--confirm-reset"]) == 0
        _ev(e)
        for rid in ("5.2", "A.5.1"):        # PPPR-08 maps to both: Ready, so the policy control fully backs it
            _ready(e, rid)
        (root / "program").mkdir()
        (root / "program" / "controls.yaml").write_text(yaml.safe_dump({"controls": [
            {"id": "CTL-POL", "title": "Security policy set", "owner": "CISO",
             "description": "Policies are approved by leadership and reviewed every year.",
             "evidence": ["iso27001:EV-001"], "maps": {"iso27001": ["A.5.1"], "nist80053": ["PM-1"]}},
            {"id": "CTL-NET", "title": "Network segmentation", "owner": "Head of Platform",
             "maps": {"iso27001": ["A.8.22"]}}]}))
    wbk = make_workbook(tmp_path / "received.xlsx")
    assert main(["--today", TODAY.isoformat(), "questionnaire", "import", "--root", str(root), "--workbook", str(wbk),
                 "--name", "hecvat-fsu", "--requester", "Fictional State University", "--due", "2026-11-30"]) == 0
    return root


def _q(root):
    return Q.load_questionnaire(root, "hecvat-fsu")


def _set(root, qid, **kw):
    p = root / "questionnaires" / "hecvat-fsu" / "answers.yaml"
    d = yaml.safe_load(p.read_text())
    for a in d["answers"]:
        if a["id"] == qid:
            a.update(kw)
    p.write_text(yaml.safe_dump(d, sort_keys=False))


def _codes(root, today=TODAY):
    return [f.code for f in Q.validate(root, P.load_program(root, today=today), today)]


def _draft(root, today=TODAY):
    assert main(["--today", today.isoformat(), "questionnaire", "draft", "--root", str(root)]) == 0
    return {a["id"]: a for a in _q(root).answers}


# ------------------------------------------------------------------ the definition
def test_hecvat_definition_maps_real_requirements_and_never_copies_the_questions():
    d = yaml.safe_load(DEF.read_text())
    qs = d["questions"]
    assert len(qs) == 331 and all(re.fullmatch(r"[A-Z]{4}-\d{2}", k) for k in qs)
    ids = {}
    for fw in ("iso27001", "soc2", "hipaa", "iso42001"):
        ids[fw] = {str(r["id"]) for r in yaml.safe_load((ENGINE / "frameworks" / fw / "catalog.yaml").read_text())["requirements"]}
    ids["nist80053"] = {str(r["id"]) for r in yaml.safe_load((ENGINE / "reference" / "nist80053.yaml").read_text())["requirements"]}
    for qid, v in qs.items():
        assert v["topic"] and len(v["topic"]) <= 60 and v["answer"] in ("yes_no", "text", "choice"), qid
        for fw, refs in (v.get("maps") or {}).items():
            assert refs and set(map(str, refs)) <= ids[fw], (qid, fw, refs)
    assert sum(1 for v in qs.values() if v.get("maps")) >= 200
    assert {g["question"] for g in d["gates"]} == {f"REQU-0{i}" for i in range(1, 9)}
    assert set(d["profile"]) == {f"GNRL-0{i}" for i in range(1, 10)} and set(d["profile"]) <= set(qs)


@pytest.mark.skipif(not os.environ.get("GRC_HECVAT_WORKBOOK"), reason="set GRC_HECVAT_WORKBOOK to a real HECVAT 4 workbook")
def test_import_a_real_hecvat_workbook(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    Q.import_workbook(root, Path(os.environ["GRC_HECVAT_WORKBOOK"]), "real", today=TODAY)
    qn = _q_named(root, "real")
    assert len(qn.questions) == 331 and qn.meta["version"] == "4.1.4"
    assert {q["id"] for q in qn.questions} == set(yaml.safe_load(DEF.read_text())["questions"])


def _q_named(root, name):
    return Q.load_questionnaire(root, name)


# ------------------------------------------------------------------ import
def test_import_reads_questions_answer_cells_and_dropdowns(tmp_path):
    root = setup_repo(tmp_path, with_program=False)
    qn = _q(root)
    assert qn.meta["version"] == "4.1.4" and qn.meta["requester"] == "Fictional State University"
    assert (root / "questionnaires" / "hecvat-fsu" / "received.xlsx").exists()
    by = qn.qindex
    assert len(by) == len(ROWS)                              # the repeated GNRL-01 on Organization is a formula: skipped
    assert by["GNRL-01"]["sheet"] == "START HERE" and by["GNRL-01"]["allowed"] is None
    assert by["PPPR-08"] == {**by["PPPR-08"], "sheet": "Organization", "answer_cell": "C13", "detail_cell": "D13",
                             "allowed": ["Yes", "No", "N/A"], "question": "Written security policy?", "compliant": "Yes"}
    # importing again over it needs --force, and keeps the answers
    with pytest.raises(SystemExit):
        Q.import_workbook(root, tmp_path / "received.xlsx", "hecvat-fsu", today=TODAY)
    _draft(root)
    _set(root, "COMP-03", answer="Yes", source="person")
    Q.import_workbook(root, tmp_path / "received.xlsx", "hecvat-fsu", today=TODAY, force=True)
    assert _q(root).aindex["COMP-03"]["answer"] == "Yes" and _q(root).meta["due"] == "2026-11-30"


# ------------------------------------------------------------------ draft
def test_draft_proposes_from_controls_profile_and_gates_and_never_approves(tmp_path):
    root = setup_repo(tmp_path)
    (root / "questionnaires" / "profile.yaml").write_text("provider_name: Larch & Finch (fictional)\n")
    a = _draft(root)
    assert not [x for x in a.values() if x["status"] == "approved"]
    # PPPR-08 maps to A.5.1: CTL-POL has current evidence -> the compliant answer, with the control's words
    assert a["PPPR-08"]["status"] == "proposed" and a["PPPR-08"]["answer"] == "Yes" and a["PPPR-08"]["support"] == "supported"
    assert a["PPPR-08"]["detail"] == "Policies are approved by leadership and reviewed every year." and a["PPPR-08"]["owner"] == "CISO"
    assert any(b.startswith("program:CTL-POL") for b in a["PPPR-08"]["basis"])
    # DATA-01 maps to A.8.22: the control has no evidence -> partial, nothing proposed
    assert a["DATA-01"]["status"] == "needs_answer" and a["DATA-01"]["support"] == "partial"
    assert a["DATA-01"]["owner"] == "Head of Platform"
    assert a["GNRL-01"]["answer"] == "Larch & Finch (fictional)" and a["GNRL-01"]["source"] == "profile:provider_name"
    assert a["GNRL-02"]["status"] == "needs_answer"
    assert a["PCID-01"]["status"] == "needs_answer"
    # a person answers the card-data gate No: the PCI section is switched off
    _set(root, "REQU-06", answer="No", source="person")
    a = _draft(root)
    assert a["PCID-01"]["status"] == "not_applicable" and a["PCID-01"]["source"] == "gate:REQU-06"
    assert a["REQU-06"]["answer"] == "No"                    # a person's answer is kept by draft


def test_draft_marks_open_gaps_and_validation_warns_on_unsupported_claims(tmp_path):
    root = setup_repo(tmp_path)
    (root / "engagement" / "gaps.yaml").write_text(yaml.safe_dump({"gaps": [
        {"id": "GAP-001", "area": "Policy", "finding": "Policy set not approved.", "requirements": ["A.5.1"],
         "owner": "CISO", "due": "2027-01-15", "severity": "high", "status": "open"}]}))
    a = _draft(root)
    assert a["PPPR-08"]["support"] == "partial" and "open gap iso27001:GAP-001" in a["PPPR-08"]["basis"]
    assert a["PPPR-08"]["status"] == "needs_answer"
    # nothing at all behind it (no evidence, gap open): a "Yes" approved anyway is flagged
    (root / "program" / "controls.yaml").write_text(yaml.safe_dump({"controls": [
        {"id": "CTL-NET", "title": "Network segmentation", "owner": "Head of Platform", "maps": {"iso27001": ["A.8.22"]}}]}))
    _draft(root)
    _set(root, "PPPR-08", answer="Yes", status="approved", approved_by="CISO", approved_on="2026-11-06", support="gap")
    assert "Q104" in _codes(root)


# ------------------------------------------------------------------ validation
def test_validation_rules(tmp_path):
    root = setup_repo(tmp_path)
    _draft(root)
    assert _codes(root) == []
    _set(root, "COMP-03", answer="Maybe")
    assert "Q102" in _codes(root)
    _set(root, "COMP-03", answer=True, status="approved")             # unquoted Yes in YAML is read as true
    codes = _codes(root)
    assert "Q102" not in codes and codes.count("Q103") == 1           # Yes is fine; no approver is not
    _set(root, "COMP-03", approved_by="CISO", approved_on="2026-11-06")
    assert "Q103" not in _codes(root)
    p = root / "questionnaires" / "hecvat-fsu" / "answers.yaml"
    d = yaml.safe_load(p.read_text())
    d["answers"].append({"id": "ZZZZ-99", "status": "needs_answer"})
    d["answers"].append({"id": "COMP-03", "status": "needs_answer"})
    p.write_text(yaml.safe_dump(d, sort_keys=False))
    assert _codes(root).count("Q108") == 2
    d["answers"] = d["answers"][:-2]
    d["answers"][0]["status"] = "done"
    p.write_text(yaml.safe_dump(d, sort_keys=False))
    assert "Q101" in _codes(root)
    d["answers"][0]["status"] = "needs_answer"
    p.write_text(yaml.safe_dump(d, sort_keys=False))
    assert "Q107" in _codes(root, today=dt.date(2026, 11, 27))     # due in 3 days, answers still open
    assert "Q107" in _codes(root, today=dt.date(2026, 12, 2))      # overdue
    # an approved answer in a section the gate switched off
    _set(root, "REQU-06", answer="No", source="person", status="approved", approved_by="CISO", approved_on="2026-11-06")
    _set(root, "PCID-01", answer="Yes", source="person", status="approved", approved_by="CISO", approved_on="2026-11-06")
    assert "Q109" in _codes(root)


# ------------------------------------------------------------------ fill
def test_fill_writes_only_approved_answers_and_keeps_the_workbook_intact(tmp_path):
    root = setup_repo(tmp_path)
    (root / "questionnaires" / "profile.yaml").write_text("provider_name: Larch & Finch <fictional>\n")
    _draft(root)
    _set(root, "GNRL-01", status="approved", approved_by="CISO", approved_on="2026-11-06")
    _set(root, "PPPR-08", status="approved", approved_by="CISO", approved_on="2026-11-06")
    out = tmp_path / "filled.xlsx"
    assert main(["--today", TODAY.isoformat(), "questionnaire", "fill", "--root", str(root), "--out", str(out)]) == 0
    src = root / "questionnaires" / "hecvat-fsu" / "received.xlsx"
    a, b = zipfile.ZipFile(src), zipfile.ZipFile(out)
    assert a.namelist() == b.namelist()
    changed = {n for n in a.namelist() if a.read(n) != b.read(n)}
    assert changed <= {"xl/workbook.xml", "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"}
    for n in changed - {"xl/workbook.xml"}:                           # dropdowns survive
        assert a.read(n).count(b"<dataValidation ") == b.read(n).count(b"<dataValidation ") > 0
    assert b'fullCalcOnLoad="1"' in b.read("xl/workbook.xml")
    wb = openpyxl.load_workbook(out)
    assert wb["START HERE"]["C13"].value == "Larch & Finch <fictional>"     # escaped in XML, read back intact
    assert wb["START HERE"]["C3"].value == "2026-11-06"
    assert wb["Organization"]["C13"].value == "Yes"
    assert wb["Organization"]["D13"].value == "Policies are approved by leadership and reviewed every year."
    assert wb["Organization"]["C40"].value.startswith("=VLOOKUP")       # formulas untouched
    assert wb["Product"]["C13"].value is None                             # not approved: left blank
    assert len(wb["Organization"].data_validations.dataValidation) == 1
    # a draft for internal review marks what isn't approved
    _set(root, "COMP-03", answer="Yes", source="person", status="proposed")
    draft = tmp_path / "draft.xlsx"
    assert main(["--today", TODAY.isoformat(), "questionnaire", "fill", "--root", str(root), "--draft", "--out", str(draft)]) == 0
    wb = openpyxl.load_workbook(draft)
    assert wb["START HERE"]["C17"].value == "Yes" and wb["START HERE"]["D17"].value.startswith("[DRAFT - not approved]")


def test_set_cell_handles_existing_missing_and_empty_rows():
    xml = ('<sheetData><row r="5"><c r="A5" t="s"><v>1</v></c><c r="C5" s="21"/><c r="F5"><v>2</v></c></row>'
           '<row r="6" spans="1:3"/><row r="7"><c r="A7"><v>3</v></c></row></sheetData>')
    x = Q._set_cell(xml, "C5", "Yes & no")
    assert '<c r="C5" s="21" t="inlineStr"><is><t xml:space="preserve">Yes &amp; no</t></is></c><c r="F5">' in x
    x = Q._set_cell(x, "D5", "x")
    assert x.index('r="D5"') < x.index('r="F5"')
    x = Q._set_cell(x, "C6", "y")
    assert '<row r="6" spans="1:3"><c r="C6" t="inlineStr">' in x
    x = Q._set_cell(x, "D7", "z")
    assert x.index('r="A7"') < x.index('r="D7"')
    x = Q._set_cell(x, "C9", "new")
    assert x.endswith('<row r="9"><c r="C9" t="inlineStr"><is><t xml:space="preserve">new</t></is></c></row></sheetData>')
    x = Q._set_cell(x, "B2", "first")
    assert x.startswith('<sheetData><row r="2"><c r="B2"')


# ------------------------------------------------------------------ the library
def test_learn_builds_a_library_the_next_questionnaire_reuses(tmp_path):
    root = setup_repo(tmp_path)
    _draft(root)
    _set(root, "COMP-03", answer="Yes", detail="No unplanned outages in the last 12 months.", source="person",
         status="approved", approved_by="CISO", approved_on="2026-11-06")
    assert main(["questionnaire", "learn", "--root", str(root), "--name", "hecvat-fsu"]) == 0
    lib = yaml.safe_load((root / "questionnaires" / "library.yaml").read_text())["answers"]
    assert lib == [{"id": "ANS-COMP-03", "questions": ["hecvat-4:COMP-03"], "topic": "Recent unplanned service outages",
                    "answer": "Yes", "detail": "No unplanned outages in the last 12 months.", "owner": None,
                    "approved_by": "CISO", "approved_on": "2026-11-06", "review_every_days": 365}]
    assert _codes(root) == []
    # the next questionnaire starts from it
    assert main(["--today", TODAY.isoformat(), "questionnaire", "import", "--root", str(root), "--workbook",
                 str(tmp_path / "received.xlsx"), "--name", "hecvat-next"]) == 0
    assert main(["--today", TODAY.isoformat(), "questionnaire", "draft", "--root", str(root), "--name", "hecvat-next"]) == 0
    nxt = Q.load_questionnaire(root, "hecvat-next").aindex["COMP-03"]
    assert nxt["status"] == "proposed" and nxt["source"] == "library:ANS-COMP-03" and nxt["answer"] == "Yes"
    # a year later the library answer is stale: not proposed, and flagged for review
    later = dt.date(2027, 11, 7)
    assert "Q106" in _codes(root, today=later)
    assert main(["--today", later.isoformat(), "questionnaire", "draft", "--root", str(root), "--name", "hecvat-next"]) == 0
    assert Q.load_questionnaire(root, "hecvat-next").aindex["COMP-03"]["status"] == "needs_answer"
    # a library entry naming a question that doesn't exist
    lib.append({"id": "ANS-X", "questions": ["hecvat-4:NOPE-01"], "answer": "Yes", "approved_by": "CISO",
                "approved_on": "2026-11-06"})
    (root / "questionnaires" / "library.yaml").write_text(yaml.safe_dump({"answers": lib}))
    assert "Q105" in _codes(root)


def test_report_lists_open_questions_by_owner(tmp_path):
    root = setup_repo(tmp_path)
    _draft(root)
    text = Q.report_md(_q(root))
    assert text.startswith("# HECVAT 4 for Fictional State University")
    assert "| Proposed, waiting for approval | 1 |" in text
    assert "| DATA-01 | Data hosts on public IP space | needs_answer |  | Head of Platform | partial |" in text


# ------------------------------------------------------------------ review findings (0.17.0)
def test_fill_refuses_answers_with_errors_and_never_breaks_the_xml(tmp_path):
    root = setup_repo(tmp_path)
    _draft(root)
    ok = dict(status="approved", approved_by="CISO", approved_on="2026-11-06", source="person")
    _set(root, "COMP-03", answer="Yes", detail="Pasted from a PDF:\x0b {braces} & <tags>", **ok)
    assert "Q111" in _codes(root)
    out = tmp_path / "f.xlsx"
    assert main(["--today", TODAY.isoformat(), "questionnaire", "fill", "--root", str(root), "--out", str(out)]) == 1
    _set(root, "COMP-03", detail="Clean {braces} & <tags>")
    _set(root, "PPPR-08", answer="Yes", status="approved", approved_by="CISO", approved_on=None)   # Q103
    _set(root, "CHNG-01", answer="yes", **ok)                                                     # Q102
    _set(root, "REQU-06", answer="No", **ok)
    _set(root, "PCID-01", answer="Yes", **ok)                                                     # Q109
    assert main(["--today", TODAY.isoformat(), "questionnaire", "fill", "--root", str(root), "--out", str(out)]) == 1
    wb = openpyxl.load_workbook(out)
    assert wb["START HERE"]["D17"].value == "Clean {braces} & <tags>"
    assert wb["Organization"]["C13"].value is None and wb["Organization"]["C14"].value is None
    assert wb["Case-Specific"]["C13"].value is None and wb["START HERE"]["C16"].value == "No"
    res = Q.fill(_q(root), tmp_path / "g.xlsx", today=TODAY)
    assert len(res["refused"]) == 3 and res["written"] == 2
    assert Q._set_cell('<sheetData><row r="1"><c r="A1"/></row></sheetData>', "A1", "a\x01b{0}") == \
        '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t xml:space="preserve">ab{0}</t></is></c></row></sheetData>'


def test_backing_is_strict_and_only_yes_is_ever_proposed(tmp_path):
    root = setup_repo(tmp_path)
    e = root / "engagement"
    # every control and requirement behind DATA-01 in place, but its compliant answer is No: never proposed
    _ready(e, "A.8.22")
    ctl = yaml.safe_load((root / "program" / "controls.yaml").read_text())
    ctl["controls"][1]["evidence"] = ["iso27001:EV-001"]
    (root / "program" / "controls.yaml").write_text(yaml.safe_dump(ctl))
    a = _draft(root)
    assert a["DATA-01"]["support"] == "supported" and a["DATA-01"]["status"] == "needs_answer"
    assert a["PPPR-08"]["status"] == "proposed"
    # one mapped requirement not started is enough to make the backing partial
    f = e / "controls" / "5.2.yaml"
    d = yaml.safe_load(f.read_text())
    d["test"] = {k: {"status": "not_started"} for k in d["test"]}
    f.write_text(yaml.safe_dump(d, sort_keys=False))
    a = _draft(root)
    assert a["PPPR-08"]["support"] == "partial" and a["PPPR-08"]["status"] == "needs_answer"
    assert "iso27001:5.2 Not started" in a["PPPR-08"]["basis"]


def test_q104_is_worked_out_afresh_for_approved_and_person_answers(tmp_path):
    root = setup_repo(tmp_path)
    _draft(root)
    _set(root, "PPPR-08", answer="Yes", source="person", status="approved", approved_by="CISO",
         approved_on="2026-11-06", support="supported", notes="Checked with legal.")
    assert "Q104" not in _codes(root)
    (root / "engagement" / "gaps.yaml").write_text(yaml.safe_dump({"gaps": [
        {"id": "GAP-001", "area": "Policy", "finding": "Policy set not approved.", "requirements": ["A.5.1"],
         "owner": "CISO", "due": "2027-01-15", "severity": "high", "status": "open"}]}))
    assert "Q104" in _codes(root)                          # the stored support: supported is ignored
    a = _draft(root)["PPPR-08"]
    assert a["answer"] == "Yes" and a["status"] == "approved" and a["notes"] == "Checked with legal."
    assert a["support"] == "partial" and "open gap iso27001:GAP-001" in a["basis"]


def test_malformed_files_are_findings_not_crashes(tmp_path):
    root = setup_repo(tmp_path)
    qdir = root / "questionnaires" / "hecvat-fsu"
    (qdir / "answers.yaml").write_text("- id: COMP-03\n")
    assert "Q101" in _codes(root)
    assert main(["questionnaire", "draft", "--root", str(root)]) == 0      # a list is read as no answers yet
    (qdir / "questionnaire.yaml").write_text("- nope\n")
    assert "Q101" in _codes(root)
    assert main(["questionnaire", "draft", "--root", str(root)]) == 2
    (qdir / "questionnaire.yaml").write_text(yaml.safe_dump({"definition": "hecvat-4", "status": "open"}))
    (root / "questionnaires" / "library.yaml").write_text(yaml.safe_dump({"answers": [
        {"id": "ANS-1", "questions": ["hecvat-4:COMP-03"], "answer": "Yes", "approved_by": "CISO",
         "approved_on": "2026-02-30", "review_every_days": 99999999999}]}))
    assert "Q101" in _codes(root)
    assert main(["--today", TODAY.isoformat(), "questionnaire", "draft", "--root", str(root)]) == 0
    assert _q(root).aindex["COMP-03"]["status"] == "needs_answer"


def test_names_must_also_be_branch_names(tmp_path):
    root = setup_repo(tmp_path, with_program=False)
    for bad in ("a..b", "x.", "y.lock", "../up", "-x"):
        assert main(["questionnaire", "import", "--root", str(root), "--workbook", str(tmp_path / "received.xlsx"),
                     f"--name={bad}"]) == 2, bad
        assert not Q.valid_name(bad)
    assert Q.valid_name("hecvat-state-u.2026")


def test_draft_fill_is_marked_as_a_draft(tmp_path):
    root = setup_repo(tmp_path)
    _draft(root)
    out = tmp_path / "d.xlsx"
    assert main(["--today", TODAY.isoformat(), "questionnaire", "fill", "--root", str(root), "--draft", "--out", str(out)]) == 0
    wb = openpyxl.load_workbook(out)
    assert wb["START HERE"]["C3"].value == "DRAFT, not approved (2026-11-06)"
    assert wb["Organization"]["D13"].value.startswith("[DRAFT - not approved]")


def test_list_validations_by_name_by_range_and_after_other_validations(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Answers"
    lists = wb.create_sheet("Bob's List")
    for i, v in enumerate(["Yes", "No", "N/A"], start=1):
        lists[f"A{i}"] = v
    from openpyxl.workbook.defined_name import DefinedName
    dn = DefinedName("YesNo", attr_text="'Bob''s List'!$A$1:$A$2")
    try:
        wb.defined_names["YesNo"] = dn
    except TypeError:
        wb.defined_names.append(dn)
    for dv in (DataValidation(type="whole", operator="between", formula1="0", formula2="9", sqref="A1:A50"),
               DataValidation(type="list", formula1="YesNo", sqref="C5 C7"),
               DataValidation(type="list", formula1="'Bob''s List'!$A$1:$A$3", sqref="C9"),
               DataValidation(type="list", formula1='"High,Low"', sqref="C11"),
               DataValidation(type="list", formula1="Nowhere", sqref="C13")):
        ws.add_data_validation(dv)
    path = tmp_path / "v.xlsx"
    wb.save(path)
    got = Q.Workbook(path).validations("Answers")
    assert got == {"C5": ["Yes", "No"], "C7": ["Yes", "No"], "C9": ["Yes", "No", "N/A"], "C11": ["High", "Low"],
                   "C13": None}


# ------------------------------------------------------------------ portal forms (TX-RAMP)
def test_txramp_form_imports_without_a_workbook_and_maps_real_requirements():
    d = yaml.safe_load((ENGINE / "questionnaires" / "txramp-aq-2.yaml").read_text())
    assert d["form"] is True and len(d["questions"]) == 47
    nist = {str(r["id"]) for r in yaml.safe_load((ENGINE / "reference" / "nist80053.yaml").read_text())["requirements"]}
    iso = {str(r["id"]) for r in yaml.safe_load((ENGINE / "frameworks" / "iso27001" / "catalog.yaml").read_text())["requirements"]}
    for qid, v in d["questions"].items():
        assert set(map(str, (v.get("maps") or {}).get("nist80053", []))) <= nist, qid
        assert set(map(str, (v.get("maps") or {}).get("iso27001", []))) <= iso, qid
        for parent in (v.get("if") or {}):
            assert parent in d["questions"], qid
    assert {k for k, v in d["questions"].items() if v.get("compliant") == "Yes"} == {"GEN-05", "GEN-20"}


def test_txramp_form_drafts_follow_ups_documents_and_answer_sheet(tmp_path):
    root = setup_repo(tmp_path)
    ctl = yaml.safe_load((root / "program" / "controls.yaml").read_text())
    ctl["controls"].append({"id": "CTL-SCAN", "title": "Vulnerability scanning", "owner": "Security Lead",
                            "description": "Authenticated scans run weekly; external penetration test yearly.",
                            "evidence": ["iso27001:EV-001"], "maps": {"nist80053": ["RA-5", "CA-8"]}})
    (root / "program" / "controls.yaml").write_text(yaml.safe_dump(ctl))
    _ready(root / "engagement", "A.8.8")        # GEN-18 also maps to ISO A.8.8: Ready, so the backing is complete
    assert main(["--today", TODAY.isoformat(), "questionnaire", "import", "--root", str(root), "--definition", "txramp-aq-2",
                 "--name", "txramp", "--requester", "Texas DIR"]) == 0
    qn = Q.load_questionnaire(root, "txramp")
    assert len(qn.questions) == 47 and qn.qindex["SYS-04"]["allowed"] == ["Low", "Moderate", "High"]
    assert not (qn.dir / "received.xlsx").exists()
    run = ["--today", TODAY.isoformat(), "questionnaire", "draft", "--root", str(root), "--name", "txramp"]
    assert main(run) == 0
    a = Q.load_questionnaire(root, "txramp").aindex
    # a description question backed by a control: its own words, proposed for a person to edit
    assert a["GEN-18"]["status"] == "proposed" and a["GEN-18"]["answer"].startswith("Authenticated scans run weekly")
    assert a["GEN-03"]["status"] == "needs_answer"                         # breach history: always a person
    p = qn.dir / "answers.yaml"
    d = yaml.safe_load(p.read_text())
    ok = dict(source="person", status="approved", approved_by="CISO", approved_on="2026-11-06")
    for e in d["answers"]:
        if e["id"] == "GEN-03":
            e.update(answer="No", **ok)
        if e["id"] == "DOC-ABD":
            e.update(answer="iso27001:EV-404", **ok)
        if e["id"] == "GEN-18":
            e.update(status="approved", approved_by="CISO", approved_on="2026-11-06")
    p.write_text(yaml.safe_dump(d, sort_keys=False))
    assert main(run) == 0
    a = Q.load_questionnaire(root, "txramp").aindex
    assert a["GEN-03a"]["status"] == "not_applicable" and "GEN-03 is No" in a["GEN-03a"]["basis"][0]
    assert "Q112" in _codes(root)                                            # no such evidence
    out = tmp_path / "sheet.md"
    fill = ["--today", TODAY.isoformat(), "questionnaire", "fill", "--root", str(root), "--name", "txramp", "--out", str(out)]
    assert main(fill) == 1
    d = yaml.safe_load(p.read_text())
    for e in d["answers"]:
        if e["id"] == "DOC-ABD":
            e["answer"] = "iso27001:EV-001"
    p.write_text(yaml.safe_dump(d, sort_keys=False))
    assert "Q112" not in _codes(root)
    assert main(fill) == 0
    text = out.read_text()
    assert "| GEN-03 | GEN-03 | General | Significant security breach in last 3 years | No |  | approved |" in text
    assert "| DOC-ABD | portal field without an id |" in text                  # an id of ours, not DIR's
    assert "Topics are our wording; the Source column is the item in the TX-RAMP Assessment Questionnaire" in text
    assert "Information security policy, approved (iso27001:EV-001; drive://x)" in text
    assert "GEN-03a" not in text
    csv_out = tmp_path / "sheet.csv"
    assert main(fill[:-1] + [str(csv_out)]) == 0
    assert csv_out.read_text().splitlines()[0] == "Question,Source,Section,Topic,Answer,Detail,Status"


# ------------------------------------------------------------------ TX-RAMP Security Plan (one row per control)
SSP_ROWS = [("AC-01-00", "AC-1", "Access Control", "Policy and Procedures", "Yes", "Yes"),
            ("AC-02-00", "AC-2", "Access Control", "Account Management", "Yes", "Yes"),
            ("AC-02-03", "AC-2(3)", "Access Control", "Account Management | Disable Accounts", "No", "Yes"),
            ("AT-02-00", "AT-2", "Awareness and Training", "Literacy Training and Awareness", "Yes", "Yes")]
STATUS = ["Implemented", "Implemented (Inherited)", "Partially Implemented", "Alternative Implementation",
          "Not Implemented", "Not Applicable"]
RESP = ["Service Provider Responsibility", "Inherited", "Customer Responsibility",
        "Shared Responsibility (Service Provider and Customer Responsibility)"]


def make_ssp(path: Path) -> Path:
    wb = openpyxl.Workbook()
    ins = wb.active
    ins.title = "Instructions"
    ins["D8"] = "TX-RAMP Security Controls Baselines\xa02.0"
    ci = wb.create_sheet("Control Implementation")
    summary = wb.create_sheet("Summary")
    dvs = wb.create_sheet("DV")
    for i, v in enumerate(STATUS, start=2):
        dvs[f"A{i}"] = v
    for i, v in enumerate(RESP, start=2):
        dvs[f"B{i}"] = v
    for col, h in zip("ABCDEFGHIJKLMNO", ["SORT ID", "ID", "Control Family", "Control Name", "Level 1", "Level 2",
                                          "Control Description", "TX-RAMP Parameters", "Guidance", "Implementation Status",
                                          "Implementation Responsibility", "Implementation Details", "Other Comments",
                                          "helper_count", "Additional Control Information"]):
        ci[f"{col}1"] = h
    for r, row in enumerate(SSP_ROWS, start=2):
        for col, v in zip("ABCDEF", row):
            ci[f"{col}{r}"] = v
        ci[f"G{r}"] = "Made-up control text."
        ci[f"N{r}"] = f"=COUNTA(J{r}:L{r})"
    ci.add_data_validation(DataValidation(type="list", formula1="DV!$A$2:$A$7", sqref="J2:J5"))
    ci.add_data_validation(DataValidation(type="list", formula1="DV!$B$2:$B$5", sqref="K2:K5"))
    summary["B18"] = "Level 1"
    summary.add_data_validation(DataValidation(type="list", formula1='"Level 1,Level 2"', sqref="B18"))
    wb.save(path)
    return path


def test_txramp_security_plan_rows_levels_and_four_fields(tmp_path):
    root = setup_repo(tmp_path)
    ctl = yaml.safe_load((root / "program" / "controls.yaml").read_text())
    ctl["controls"].append({"id": "CTL-ACCT", "title": "Account management", "owner": "IT Lead",
                            "responsibility": "Service Provider Responsibility",
                            "description": "Accounts are approved, reviewed quarterly and disabled at leaving.",
                            "evidence": ["iso27001:EV-001"], "maps": {"nist80053": ["AC-2"]}})
    (root / "program" / "controls.yaml").write_text(yaml.safe_dump(ctl))
    ssp = make_ssp(tmp_path / "ssp.xlsx")
    base = ["--today", TODAY.isoformat(), "questionnaire"]
    assert main(base + ["import", "--root", str(root), "--workbook", str(ssp), "--name", "ssp"]) == 2   # level needed
    assert main(base + ["import", "--root", str(root), "--workbook", str(ssp), "--name", "ssp", "--level", "1"]) == 0
    qn = Q.load_questionnaire(root, "ssp")
    assert qn.meta["definition"] == "txramp-ssp-2" and qn.meta["version"] == "2.0" and qn.meta["level"] == "1"
    q = qn.qindex["AC-2(3)"]
    assert q["cells"] == {"answer": "J4", "responsibility": "K4", "detail": "L4", "comments": "M4"}
    assert q["allowed"] == STATUS and q["allowed_fields"]["responsibility"] == RESP and q["levels"] == ["2"]
    assert main(base + ["draft", "--root", str(root), "--name", "ssp"]) == 0
    a = Q.load_questionnaire(root, "ssp").aindex
    assert a["AC-2(3)"]["status"] == "not_applicable"                         # Level 2 only
    assert a["AC-2"]["status"] == "proposed" and a["AC-2"]["answer"] == "Implemented"
    assert a["AC-2"]["responsibility"] == "Service Provider Responsibility"
    assert a["AC-2"]["detail"] == "Accounts are approved, reviewed quarterly and disabled at leaving."
    assert a["AC-1"]["status"] == "needs_answer" and a["AC-1"]["owner"] is None
    # approving needs status, responsibility and details (Q113); responsibility must be a choice (Q102)
    p = qn.dir / "answers.yaml"
    d = yaml.safe_load(p.read_text())
    for e in d["answers"]:
        if e["id"] == "AC-2":
            e.update(status="approved", approved_by="CISO", approved_on="2026-11-06")
        if e["id"] == "AT-2":
            e.update(answer="Implemented", source="person", status="approved", approved_by="CISO", approved_on="2026-11-06")
    p.write_text(yaml.safe_dump(d, sort_keys=False))
    assert "Q113" in _codes(root)
    for e in d["answers"]:
        if e["id"] == "AT-2":
            e.update(responsibility="Us", detail="Yearly training for all staff.", comments="Records kept 2 years.")
    p.write_text(yaml.safe_dump(d, sort_keys=False))
    assert "Q113" not in _codes(root) and "Q102" in _codes(root)
    for e in d["answers"]:
        if e["id"] == "AT-2":
            e["responsibility"] = "Shared Responsibility (Service Provider and Customer Responsibility)"
    p.write_text(yaml.safe_dump(d, sort_keys=False))
    assert not [c for c in _codes(root) if c.startswith("Q1") and c not in ("Q110",)]
    out = tmp_path / "plan.xlsx"
    assert main(base + ["fill", "--root", str(root), "--name", "ssp", "--out", str(out)]) == 0
    wb = openpyxl.load_workbook(out)
    ws = wb["Control Implementation"]
    assert [ws[f"{c}3"].value for c in "JKLM"] == ["Implemented", "Service Provider Responsibility",
                                                   "Accounts are approved, reviewed quarterly and disabled at leaving.", None]
    assert [ws[f"{c}5"].value for c in "JKLM"] == ["Implemented", RESP[3], "Yearly training for all staff.",
                                                   "Records kept 2 years."]
    assert ws["J4"].value is None and ws["N3"].value == "=COUNTA(J3:L3)"
    assert wb["Summary"]["B18"].value == "Level 1"
    # the library keeps the responsibility for the next plan
    assert main(["questionnaire", "learn", "--root", str(root), "--name", "ssp"]) == 0
    lib = {e["id"]: e for e in yaml.safe_load((root / "questionnaires" / "library.yaml").read_text())["answers"]}
    assert lib["ANS-AT-2"]["questions"] == ["txramp-ssp-2:AT-2"] and lib["ANS-AT-2"]["responsibility"] == RESP[3]
    assert "Q105" not in _codes(root)


def test_definition_is_recognized_from_the_workbook(tmp_path):
    assert Q.detect(make_ssp(tmp_path / "s.xlsx")) == "txramp-ssp-2"
    assert Q.detect(make_workbook(tmp_path / "h.xlsx")) == "hecvat-4"


# ------------------------------------------------------------------ Global CBPR and PRP intake (portal forms)
CBPR_CAT = ENGINE / "frameworks" / "cbpr" / "catalog.yaml"


@pytest.mark.parametrize("qid,category", [("cbpr-intake-2025", "cbpr"), ("prp-intake", "prp")])
def test_cbpr_forms_are_the_catalog_requirements_in_our_own_words(qid, category):
    d = Q.load_definition(qid)
    reqs = [r for r in yaml.safe_load(CBPR_CAT.read_text())["requirements"] if r["category"] == category]
    assert d["form"] is True and d["maps_from_id"] == "cbpr"
    assert list(d["questions"]) == [r["id"] for r in reqs]                  # one question per requirement, in order
    for r in reqs:
        q = d["questions"][r["id"]]
        assert q["topic"] == r["title"] and q["section"] in d["sections"], r["id"]   # the catalog's paraphrase
        assert ("Not applicable" in q["allowed"]) == (r["kind"] == "conditional"), r["id"]
        assert q["compliant"] == "Yes"
    assert len(d["questions"]) == {"cbpr": 57, "prp": 18}[category]


def test_cbpr_intake_drafts_from_the_record_and_writes_the_answer_sheet(tmp_path):
    root = tmp_path / "repo"
    e = root / "engagement"
    assert main(["--engagement", str(e), "new-engagement", "--client", "Larch & Finch", "--start", "2026-11-02",
                 "--stage1", "2027-04-15", "--stage2", "2027-06-01", "--framework", "cbpr", "--categories", "cbpr",
                 "--intake", str(root / "intake"), "--confirm-reset"]) == 0
    _ev(e)
    _ready(e, "PR6")
    for rid, change in (("PR6", {"implementation": "The privacy statement is published at /privacy with an effective date."}),
                        ("PR3", {"applicable": False, "justification": "The service is not offered to children."})):
        f = e / "controls" / f"{rid}.yaml"
        c = yaml.safe_load(f.read_text())
        c.update(change)
        f.write_text(yaml.safe_dump(c, sort_keys=False))
    assert main(["--today", TODAY.isoformat(), "questionnaire", "import", "--root", str(root), "--definition",
                 "cbpr-intake-2025", "--name", "cbpr-2027", "--requester", "Fictional Accountability Agent"]) == 0
    qn = Q.load_questionnaire(root, "cbpr-2027")
    assert len(qn.questions) == 57 and qn.qindex["PR6"]["sheet"] == "Notice"
    run = ["--today", TODAY.isoformat(), "questionnaire", "draft", "--root", str(root), "--name", "cbpr-2027"]
    assert main(run) == 0
    a = Q.load_questionnaire(root, "cbpr-2027").aindex
    assert a["PR6"]["status"] == "proposed" and a["PR6"]["answer"] == "Yes"
    assert a["PR6"]["detail"].startswith("The privacy statement is published")
    assert a["PR3"]["status"] == "proposed" and a["PR3"]["answer"] == "Not applicable"
    assert a["PR3"]["detail"] == "The service is not offered to children." and a["PR3"]["source"] == "record:cbpr"
    assert a["PR2"]["status"] == "needs_answer" and a["PR2"]["answer"] is None     # nothing in place: a person
    assert a["PR1"]["status"] == "needs_answer"           # conditional but applicable: never assumed not applicable
    p = qn.dir / "answers.yaml"
    d = yaml.safe_load(p.read_text())
    for x in d["answers"]:
        if x["id"] in ("PR3", "PR6"):
            x.update(status="approved", approved_by="Privacy Lead", approved_on="2026-11-06")
    p.write_text(yaml.safe_dump(d, sort_keys=False))
    out = tmp_path / "cbpr.md"
    assert main(["--today", TODAY.isoformat(), "questionnaire", "fill", "--root", str(root), "--name", "cbpr-2027",
                 "--out", str(out)]) == 0
    text = out.read_text()
    assert "Answer sheet for the Accountability Agent, 2026-11-06." in text
    assert "| PR6 | question 6 | Notice | Privacy statement | Yes | The privacy statement is published" in text
    assert "Topics are our wording; the Source column is the item in the Global CBPR intake questionnaire (2025)" in text
    assert "| PR3 | question 3 | Preventing harm | Parental consent or other basis for children's information | Not applicable | " \
           "The service is not offered to children. | approved |" in text
    assert "| PR2 |" not in text
