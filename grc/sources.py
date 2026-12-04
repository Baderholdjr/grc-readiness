"""Where wording comes from: the grey note shown beside a requirement's or a question's text.

Licensed standards (ISO, AICPA, the Global CBPR Forum, EDUCAUSE) are shown in our own words, public law in a
plain-language summary, and government works (FedRAMP, NIST) in their official text. The note says which, and
where the item is in the source, so a reader can find the official text:

    our wording · ISO/IEC 27001:2022, Annex A 5.17

A catalog's `framework.cite` (or a questionnaire definition's `cite`) gives:

    cite:
      wording: ours            # ours | summary | official
      document: ISO/IEC 27001:2022
      refs:                    # first match wins; {1}, {2} are the pattern's groups
        - {match: '^A\\.(.+)$', as: 'Annex A {1}'}
        - {match: '^(.+)$', as: 'clause {1}'}
          # a rule may also name its own `document`, e.g. a second publication in the same catalog

The note says only where, never how closely our words follow the source: that is for the reader to judge
against the official text.
"""
from __future__ import annotations

import re

WORDING = {"ours": "our wording", "summary": "our plain-language summary", "official": "official text"}


def cite(spec: dict | None, item_id: str) -> dict | None:
    """{"wording", "label", "document", "ref", "text"} for item_id, or None when there is no spec or no rule fits."""
    if not isinstance(spec, dict) or spec.get("wording") not in WORDING:
        return None
    for rule in spec.get("refs") or [{"match": "^(.+)$", "as": "{1}"}]:
        m = re.fullmatch(str(rule.get("match", "")), str(item_id))
        if not m:
            continue
        ref = re.sub(r"\{(\d)\}", lambda g: m.group(int(g.group(1))) or "", str(rule.get("as", "{1}")))
        document = str(rule.get("document") or spec.get("document") or "").strip()
        label = WORDING[spec["wording"]]
        where = ", ".join(x for x in (document, ref.strip()) if x)
        return {"wording": spec["wording"], "label": label, "document": document, "ref": ref.strip(),
                "text": f"{label} · {where}" if where else label}
    return None


def note(spec: dict | None, item_id: str) -> str:
    """The note's text, or "" when there is none."""
    c = cite(spec, item_id)
    return c["text"] if c else ""


def wording_line(spec: dict | None, fallback_document: str = "", noun: str = "Requirement titles") -> str:
    """One sentence for a report: what kind of wording its titles are, and where the official text is."""
    if not isinstance(spec, dict) or spec.get("wording") not in WORDING:
        return ""
    doc = str(spec.get("document") or fallback_document).strip()
    if spec["wording"] == "official":
        return f"{noun} are the official text{' of ' + doc if doc else ''}."
    return f"{noun} are {WORDING[spec['wording']]}; each ID is the item in {doc or 'the source'}, where the official wording is."
