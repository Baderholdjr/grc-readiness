"""The grey note beside wording: whose words they are, and where the official text is (grc/sources.py)."""
import shutil
from pathlib import Path

import pytest
import yaml

from grc import portal, questionnaire as Q, sources
from grc.cli import main
from grc.model import ENGINE, load

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "engagement"

# Licensed standards are never shown in their own words; public law is summarized; government works are quoted.
EXPECTED = {"iso27001": "ours", "iso42001": "ours", "soc2": "ours", "cbpr": "ours",
            "gdpr": "summary", "hipaa": "summary", "fedramp20x": "official", "txramp": "official"}


@pytest.mark.parametrize("fw", sorted(EXPECTED))
def test_every_requirement_of_every_catalog_has_a_note(fw):
    cat = yaml.safe_load((ENGINE / "frameworks" / fw / "catalog.yaml").read_text())
    spec = cat["framework"]["cite"]
    assert spec["wording"] == EXPECTED[fw]
    for r in cat["requirements"]:
        c = sources.cite(spec, r["id"])
        assert c and c["ref"] and c["text"].startswith(sources.WORDING[EXPECTED[fw]] + " · "), (fw, r["id"])


@pytest.mark.parametrize("fw,rid,text", [
    ("iso27001", "A.5.17", "our wording · ISO/IEC 27001:2022, Annex A 5.17"),
    ("iso27001", "9.2.1", "our wording · ISO/IEC 27001:2022, clause 9.2.1"),
    ("iso42001", "A.6.1.2", "our wording · ISO/IEC 42001:2023, Annex A 6.1.2"),
    ("soc2", "CC6.1", "our wording · AICPA Trust Services Criteria (2017), CC6.1"),
    ("cbpr", "PR6", "our wording · Global CBPR Program Requirements (2025), requirement 6"),
    ("cbpr", "PRP4", "our wording · Global PRP Program Requirements, requirement 4"),
    ("gdpr", "Art5(1)(a)", "our plain-language summary · GDPR (Regulation (EU) 2016/679), Article 5(1)(a)"),
    ("hipaa", "164.308(a)(1)(ii)(A)", "our plain-language summary · 45 CFR § 164.308(a)(1)(ii)(A)"),
    ("fedramp20x", "KSI-IAM-APM", "official text · FedRAMP Consolidated Rules 2026, KSI-IAM-APM"),
    ("txramp", "AC-2(3)", "official text · NIST SP 800-53 Rev. 5, AC-2(3)"),
])
def test_notes_name_the_official_item(fw, rid, text):
    spec = yaml.safe_load((ENGINE / "frameworks" / fw / "catalog.yaml").read_text())["framework"]["cite"]
    assert sources.note(spec, rid) == text


@pytest.mark.parametrize("qid", ["cbpr-intake-2025", "prp-intake", "txramp-aq-2", "hecvat-4"])
def test_every_question_of_every_form_has_a_note(qid):
    d = Q.load_definition(qid)
    assert d["cite"]["wording"] == "ours"           # topics are always our labels
    for q in d["questions"]:
        assert sources.cite(d["cite"], q), (qid, q)


def test_notes_say_where_never_how_closely():
    """The note is a fact (whose words, which item); a judgement of how closely they follow the source is not."""
    for f in (ENGINE / "frameworks").glob("*/catalog.yaml"):
        spec = yaml.safe_load(f.read_text())["framework"]["cite"]
        for rule in spec.get("refs") or []:
            assert not any(w in str(rule).lower() for w in ("match closely", "exact", "verbatim", "simplified"))
    assert set(sources.WORDING.values()) == {"our wording", "our plain-language summary", "official text"}


def test_no_spec_or_no_matching_rule_means_no_note():
    assert sources.cite(None, "A.5.1") is None and sources.note({}, "A.5.1") == ""
    assert sources.cite({"wording": "mine", "document": "X"}, "1") is None
    assert sources.cite({"wording": "ours", "document": "X", "refs": [{"match": "^Z(.+)$", "as": "{1}"}]}, "A1") is None
    assert sources.note({"wording": "ours", "document": "X"}, "7") == "our wording · X, 7"   # default rule: the id
    assert sources.wording_line(None) == ""
    assert sources.wording_line({"wording": "official", "document": "NIST SP 800-53 Rev. 5"}) == \
        "Requirement titles are the official text of NIST SP 800-53 Rev. 5."


def test_client_site_carries_the_note(tmp_path):
    edir = tmp_path / "engagement"
    shutil.copytree(FIXTURE, edir)
    d = portal.data(load(edir))
    reqs = [q for f in d["frameworks"] for a in f["areas"] for q in a["requirements"]]
    assert reqs and all(q["source"].startswith("our wording · ISO/IEC 42001:2023, ") for q in reqs)
    clause = next(q for q in reqs if q["id"] == "4.1")
    assert clause["source"] == "our wording · ISO/IEC 42001:2023, clause 4.1"
    for r in (r for f in d["frameworks"] for r in f["requests"]):
        assert r["source"].startswith("our wording · ") if r["kind"] == "Requirement" else r["source"] == ""
    js = (ENGINE / "portal" / "site" / "app.js").read_text()
    assert "sourceNote(r.source)" in js and "sourceNote(q.source)" in js and 'sourceNote(q.source, "span")' in js


@pytest.mark.parametrize("fw,cats,rid,label", [
    ("iso27001", None, "A.5.17", "our wording · ISO/IEC 27001:2022, Annex A 5.17"),
    ("txramp", "core", "AC-1", "official text · NIST SP 800-53 Rev. 5, AC-1"),
])
def test_new_control_files_say_whose_words_their_intent_is(tmp_path, fw, cats, rid, label):
    e = tmp_path / "engagement"
    args = ["--engagement", str(e), "new-engagement", "--client", "Larch & Finch", "--start", "2026-11-02",
            "--stage1", "2027-02-01", "--stage2", "2027-04-01", "--framework", fw, "--intake", str(tmp_path / "intake"),
            "--confirm-reset"] + (["--categories", cats] if cats else [])
    assert main(args) == 0
    second = (e / "controls" / f"{rid}.yaml").read_text().splitlines()[1]
    assert second.startswith(f"# Intent ({label}): ")
    assert "paraphrased" not in second
