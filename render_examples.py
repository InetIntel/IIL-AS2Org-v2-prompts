"""Render the prompts of all three agents on a synthetic work item.

All ASNs are from the documentation range (RFC 5398) and all organization
names are fictitious. Output goes to examples/.

    python render_examples.py
"""

import json
from pathlib import Path

from prompts import (
    DECISION_SYSTEM_PROMPT,
    WEB_SEARCH_OUTPUT_SCHEMA,
    build_repair_messages,
    render_decision_prompt,
    render_web_search_prompt,
)

OUT = Path(__file__).parent / "examples"

NAMES = [
    "Example Telecom Holding AG",
    "ExampleNet Mobile GmbH",
    "Example Telecom Cloud s.r.o.",
    "Sample Regional ISP Ltd",
]

CONTEXT = {
    "evidence": {
        "64496": {"whois_org": "Example Telecom Holding AG", "whois_as_name": "EXAMPLE-TEL",
                  "is_apnic_lir": False, "peeringdb_org": "Example Telecom", "website": "example.com",
                  "country_code": "DE", "rir": "RIPE", "whois_descr_items": ["Example Telecom backbone"]},
        "64497": {"whois_org": "ExampleNet Mobile GmbH", "whois_as_name": "EXNET-MOBILE",
                  "is_apnic_lir": False, "website": "example.net", "country_code": "AT", "rir": "RIPE"},
        "64498": {"whois_org": "Example Telecom Cloud s.r.o.", "whois_as_name": "EXAMPLE-CLOUD",
                  "is_apnic_lir": False, "country_code": "CZ", "rir": "RIPE"},
        "64499": {"whois_org": "Sample Regional ISP Ltd", "whois_as_name": "SAMPLE-ISP",
                  "is_apnic_lir": False, "peeringdb_org": "Sample ISP", "website": "example.org",
                  "country_code": "GB", "rir": "RIPE"},
    },
    "web_search_analysis": {
        "groups": [{
            "group_name": "Example Telecom Holding AG",
            "members": ["Example Telecom Holding AG", "ExampleNet Mobile GmbH", "Example Telecom Cloud s.r.o."],
            "reason": "ExampleNet Mobile and Example Telecom Cloud are wholly owned subsidiaries.",
            "confidence": 0.9,
            "evidence": [{"year": 2024, "claim": "Annual report lists both as consolidated subsidiaries.",
                          "source": "Example Telecom annual report"}],
        }],
        "independent": [{"name": "Sample Regional ISP Ltd", "reason": "Privately held regional ISP.",
                         "confidence": 0.8}],
        "unknown": [],
        "outliers": [],
    },
    # Optional stability prior; omit both keys for the first month.
    "previous_month_groups": [[64496, 64497], [64499]],
    "previous_month_whois_changes": {"64499": ["Sample ISP Ltd", "Sample Regional ISP Ltd"]},
}

# A flawed decision: AS64498 missing, AS64497 duplicated, AS64500 hallucinated.
FLAWED_DECISION = {
    "decision": {
        "final_groups": [[64496, 64497], [64497, 64499, 64500]],
        "canonical_names": {"0": "Example Telecom Holding AG", "1": "Sample Regional ISP Ltd"},
        "merge_evidence": {"0": {"64496": {"r": "A", "s": "ws+wo"}, "64497": {"r": "A", "s": "ws+wo"}},
                           "1": {"64499": {"r": "C", "s": "wo"}}},
        "reasoning": "...",
        "confidence": 0.8,
    }
}
ISSUES = {"missing": ["64498"], "duplicates": ["64497"], "hallucinated": ["64500"]}


def main():
    OUT.mkdir(exist_ok=True)
    (OUT / "1_web_search_prompt.txt").write_text(render_web_search_prompt(NAMES), encoding="utf-8")
    (OUT / "1_web_search_output_schema.json").write_text(
        json.dumps(WEB_SEARCH_OUTPUT_SCHEMA, indent=2) + "\n", encoding="utf-8")
    (OUT / "2_decision_system_prompt.txt").write_text(DECISION_SYSTEM_PROMPT, encoding="utf-8")
    (OUT / "2_decision_user_prompt.txt").write_text(render_decision_prompt(CONTEXT), encoding="utf-8")
    msgs = build_repair_messages(CONTEXT, FLAWED_DECISION, ISSUES)
    (OUT / "3_repair_messages.json").write_text(
        json.dumps(msgs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "3_repair_user_prompt.txt").write_text(msgs[-1]["content"], encoding="utf-8")
    print("wrote", ", ".join(sorted(p.name for p in OUT.iterdir())))


if __name__ == "__main__":
    main()
