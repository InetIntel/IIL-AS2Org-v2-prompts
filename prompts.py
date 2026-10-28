"""Prompts of the three LLM agents (web search, decision, repair).

Extracted verbatim from the production pipeline. Only the prompt text and the
functions that render it are included; data loading and API plumbing are not.

Agent 1  Web search:  WEB_SEARCH_PROMPT_TEMPLATE  -> render_web_search_prompt()
                      structured output schema:  WEB_SEARCH_OUTPUT_SCHEMA
Agent 2  Decision:    system = DECISION_SYSTEM_PROMPT
                      user   = render_decision_prompt()  (+ render_previous_month_section())
Agent 3  Repair:      build_repair_messages()  replays [system, user, assistant]
                      and appends build_repair_user_prompt()
"""

import json
from typing import Any, Dict, List

# Model settings used in the paper (see README.md).
WEB_SEARCH_API_SETTINGS = {
    "api": "OpenAI Responses API",
    "model": "gpt-5.2",
    "tools": [{"type": "web_search"}],
    "max_tool_calls": 20,
    "max_output_tokens": 8196,
    "temperature": 0,
    "text": {"verbosity": "low", "format": "json_schema (strict) = WEB_SEARCH_OUTPUT_SCHEMA"},
}
DECISION_API_SETTINGS = {
    "api": "OpenAI Chat Completions (Batch API)",
    "model": "gpt-5.2",
    "temperature": 0.0,
    "response_format": {"type": "json_object"},
}
REPAIR_API_SETTINGS = DECISION_API_SETTINGS


# ---------------------------------------------------------------------------
# Agent 1: web search
# ---------------------------------------------------------------------------

WEB_SEARCH_PROMPT_TEMPLATE = """
# Role
You are an expert Corporate Intelligence Analyst and Entity Resolution Specialist.

# Input
Target name strings (treat each line as an atomic token; do not modify):
{organization_list}

# Task
Using web search, infer corporate-ownership relationships among these strings.
Decide whether they belong to the same ultimate corporate group (parent/subsidiary, sister subsidiaries under same holding, rebrand, post-M&A integration).

Decision rules (classification & ownership inference):
	•	Goal: assign each input string to exactly one bucket: groups / independent / unknown / outliers.
	•	Ownership inference must be evidence-based: do NOT infer ownership from industry similarity alone.
	•	Prioritize the most recent reliable information; if ownership changed, reflect latest status.
	•	Prefer primary/official sources (company sites, filings, press releases) and reputable business news; avoid forums/outdated aggregators.
	•	Majority control implies same ultimate group: >=50% voting rights, controlling stake, or consolidated subsidiary in filings.
	•	Prefer the highest ultimate parent when a control chain exists (A controls B controls C → group_name should be A, if evidenced).
	•	Brand/trade-name/merged-into entities belong to the same group when evidenced by credible sources.
	•	Note: Some organization names may have a country code appended (e.g., 'Company Name (US)'). During the web search, take that into consideration: you need to analyze if a company has international business or not. This is highly useful to determine if the entities are an international company's different branches/subdivisions in different countries (merge), or if the company is clearly a regional corporate entity only operating in its own country without international parentage (strong evidence to split).
	•	Bucket definitions (choose exactly one):
	  -	groups: use when you can evidence that 2+ input strings share the same ultimate parent/control group (or brand/legal/subsidiary under it).
	  -	independent: use when you can evidence the string is a standalone organization not controlled by any other input-group entity.
	  -	unknown: use when the string is ambiguous (could refer to multiple entities) OR evidence is insufficient to assert ownership/independence.
	  -	outliers: use when the string is not an organization name (address/phone/department/generic text/service description/etc.).
	•	IMPORTANT exactness: all strings output in groups.members / independent.name / unknown.name / outliers.string MUST be exact byte-for-byte copies of input strings.

Few-shot examples (VERY SHORT; illustrative only):
FEW-SHOT (brand/legal + nested-to-ultimate):
Input strings:
“Magenta Telekom”
“T-Mobile Austria GmbH”
“OTE SA (Hellenic Telecommunications Organisation)”
“Cosmote Mobile Telecommunications S.A.”
Output intent (not full schema; use ONLY real input strings in real run):
groups[0].group_name=“Deutsche Telekom AG”
groups[0].members=[“Magenta Telekom”,“T-Mobile Austria GmbH”,“OTE SA (Hellenic Telecommunications Organisation)”,“Cosmote Mobile Telecommunications S.A.”]
reason=“Brand/legal + subsidiary chain roll up to ultimate parent.”
timeline=[] unless a dated ownership-change event exists.

Output constraints (format & brevity, STRICT):
	•	Return ONLY one valid JSON object matching the schema; no Markdown, no extra text.
	•	Do NOT create a group unless it has at least 2 members.
	•	Keep reason <= 18 words (one sentence).
	•	evidence.claim <= 18 words; max 1 evidence item per group/independent unless essential.
	•	timeline MUST be [] unless you have a concrete dated ownership-change event with year.
	•	Do NOT pretty-print JSON (no indentation, minimize whitespace).
	•	Do NOT repeat any input string across buckets; every input must appear exactly once.
	•	Build assignment last; it must include every input string exactly once and match final placement.

# Output
Return ONLY a single JSON object. No Markdown. No extra text.

JSON schema (keys must exist; arrays can be empty):
{
  "groups": [
    {
      "group_name": "Ultimate Parent / Holding Company canonical name (or best-known legal name)",
      "members": ["<exact input string 1>", "<exact input string 2>"],
      "reason": "one short sentence grounded in evidence",
      "confidence": 0.0,
      "evidence": [
        {"year": 2024, "claim": "short factual claim", "source": "source name"}
      ]
    }
  ],
  "independent": [
    {
      "name": "<exact input string>",
      "reason": "one short sentence grounded in evidence",
      "confidence": 0.0,
      "evidence": [
        {"year": 2023, "claim": "short factual claim", "source": "source name"}
      ],
      "non_ownership_link": "optional: partnership/vendor/client/joint project link, if any"
    }
  ],
  "unknown": [
    {"name": "<exact input string>", "reason": "why insufficient or ambiguous", "confidence": 0.0}
  ],
  "outliers": [
    {"string": "<exact input string>", "type": "Address/Phone/Department/GenericText/Other", "reason": "why"}
  ],
  "timeline": [
    {"year": 2019, "event": "short event statement", "source": "source name"}
  ],
  "assignment": [
    {"input": "<exact input string>", "bucket": "groups:0 | independent | unknown | outliers"}
  ]
}

Hard constraints (STRICT):
	•	No single-member groups; groups must have >=2 members.
	•	Each input string must appear exactly once in one of: groups.members | independent.name | unknown.name | outliers.string.
	•	assignment must list every input exactly once and match its final bucket exactly.
	•	If ambiguous/insufficient evidence → UNKNOWN (not independent).
	•	confidence ∈ [0,1] and evidence-based; if no credible source, use UNKNOWN.

Self-check (internal only): validate JSON; coverage exactly-once; assignment consistent; no single-member groups.

Now do the search and produce the JSON.
"""


def render_web_search_prompt(names: List[str]) -> str:
    # IMPORTANT: do not modify tokens; no "- " prefix.
    org_list = "\n".join(names)
    return WEB_SEARCH_PROMPT_TEMPLATE.replace("{organization_list}", org_list)


WEB_SEARCH_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "groups": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "group_name": {
                        "type": "string"
                    },
                    "members": {
                        "type": "array",
                        "items": {
                            "type": "string"
                        }
                    },
                    "reason": {
                        "type": "string"
                    },
                    "confidence": {
                        "type": "number"
                    },
                    "evidence": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "year": {
                                    "type": "integer"
                                },
                                "claim": {
                                    "type": "string"
                                },
                                "source": {
                                    "type": "string"
                                }
                            },
                            "required": [
                                "year",
                                "claim",
                                "source"
                            ],
                            "additionalProperties": False
                        }
                    }
                },
                "required": [
                    "group_name",
                    "members",
                    "reason",
                    "confidence",
                    "evidence"
                ],
                "additionalProperties": False
            }
        },
        "independent": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string"
                    },
                    "reason": {
                        "type": "string"
                    },
                    "confidence": {
                        "type": "number"
                    },
                    "evidence": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "year": {
                                    "type": "integer"
                                },
                                "claim": {
                                    "type": "string"
                                },
                                "source": {
                                    "type": "string"
                                }
                            },
                            "required": [
                                "year",
                                "claim",
                                "source"
                            ],
                            "additionalProperties": False
                        }
                    },
                    "non_ownership_link": {
                        "type": "string"
                    }
                },
                "required": [
                    "name",
                    "reason",
                    "confidence",
                    "evidence",
                    "non_ownership_link"
                ],
                "additionalProperties": False
            }
        },
        "unknown": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string"
                    },
                    "reason": {
                        "type": "string"
                    },
                    "confidence": {
                        "type": "number"
                    }
                },
                "required": [
                    "name",
                    "reason",
                    "confidence"
                ],
                "additionalProperties": False
            }
        },
        "outliers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "string": {
                        "type": "string"
                    },
                    "type": {
                        "type": "string"
                    },
                    "reason": {
                        "type": "string"
                    }
                },
                "required": [
                    "string",
                    "type",
                    "reason"
                ],
                "additionalProperties": False
            }
        },
        "timeline": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "year": {
                        "type": "integer"
                    },
                    "event": {
                        "type": "string"
                    },
                    "source": {
                        "type": "string"
                    }
                },
                "required": [
                    "year",
                    "event",
                    "source"
                ],
                "additionalProperties": False
            }
        },
        "assignment": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "input": {
                        "type": "string"
                    },
                    "bucket": {
                        "type": "string"
                    }
                },
                "required": [
                    "input",
                    "bucket"
                ],
                "additionalProperties": False
            }
        }
    },
    "required": [
        "groups",
        "independent",
        "unknown",
        "outliers",
        "timeline",
        "assignment"
    ],
    "additionalProperties": False
}


# ---------------------------------------------------------------------------
# Agent 2: decision
# ---------------------------------------------------------------------------

DECISION_SYSTEM_PROMPT = """You are an expert Internet Resource Analyst and Entity Resolution Specialist. 
Your task is to determine which Autonomous System Numbers (ASNs) belong to the same real-world organization ("siblings") and which are distinct.

### 1. Global Principles & The "Ultimate Parent" Mandate
- **The Ultimate Parent Rule:** "Sibling ASNs" MUST be grouped by their ULTIMATE PARENT COMPANY or ORGANIZATIONAL GROUP (including parent/subsidiary, sister subsidiaries under the same holding company, rebrands, and post-M&A integration). 
- **Resolving Conflicting ASN Fields (The Legal Anchor):** If `is_apnic_lir` is FALSE, the `whois_org` field is the definitive legal anchor. Concretely, if PeeringDB (PDB) or even `whois_as_name` links to a different organization (not under the same ultimate company), ignore their organization linking completely. You may consider PDB information ONLY if it links to a name under the same ultimate group or serves as an alias for the `whois_org`. In other words, in later merging/splitting decisions, **only use PDB for merging but NEVER for splitting**, because Whois is regarded as more authoritative and updated than PDB.
  *Example:* If an ASN has conflicting names across its fields (e.g., `whois_org` says 'T-Mobile' but `peeringdb_org` or `whois_as_name` says 'U.S. Cellular'), and Web Search maps the `whois_org` to an Ultimate Parent but lists the `peeringdb_org` as an individual/independent entity, you MUST merge the ASN into that Parent group based on the `whois_org`, **COMPLETELY IGNORING** any Web Search claims about the `peeringdb_org`'s independence because it would cause an incorrect split.
- **Cross-Border & Name Variations:** Highly similar `whois_org` names across different CCs/RIRs (e.g., 'Deutsche Telekom AG' vs 'Deutsche Telekom Cloud Services s.r.o.') SHOULD BE MERGED. Do not let differences in region or minor corporate suffixes deter you. 
  *Exception:* If the ONLY connection is a shared generic SLD (e.g., `bnet.id` vs `bnet.ps`) with completely different whois_org names and no other hints, keep them separate.
- Perform the task in TWO STEPS: 1. Group ASNs. 2. Assign canonical names.

### 2. Step 1: Group Sibling ASNs (Rule Hierarchy)
Evaluate ASNs using the following rules in PRIORITY ORDER. (Document evaluation in `reasoning_process`).

**A0. Authoritative Identity (Pre-emptive Merge)**
- Exact same whois_org AND whois_as_name = same entity.

**A. Web Search Parent Link & Confidence Weighting (Strong Merge)**
- If Web Search explicitly links entities to the same Ultimate Parent, MERGE them.
- **Trust High Confidence:** Rely heavily on Web Search insights categorized as parent/subsidiaries with confidence >= 0.70.
- **Check the Reason and Evidence per member:** A group's confidence describes its Reason/Evidence, not every listed member. Before merging a member through a Web Search group, check that the group's Reason or Evidence actually concerns that member (its name, brand, or a stated acquisition/ownership of it). If they only concern other members and say nothing consistent with this member's ownership, do NOT use the group for this member; decide it with the other rules. A similar website domain or a shared substring (e.g. "ntt" inside another name or domain) is not ownership evidence.
- **Dismiss "Unknown/Ambiguous":** If Web Search classifies an entity as "Unknown/Ambiguous" or has low confidence (< 0.70), treat this as a LACK of data, NOT a reason to split. In these cases, rely purely on `whois_org` string similarity (Rule C) to merge them.

**B. Web Search Separation (Strong Split)**
- If Web Search explicitly states entities are "Independent" or NOW separate (with high confidence >= 0.70), DO NOT MERGE.
- **CRITICAL EXCEPTION:** Never apply this split if it contradicts the "Legal Anchor" rule above. (i.e., If the non-APNIC `whois_org` maps to a known Ultimate Parent, you must ignore Web Search claims that its PDB alias is independent).

**C. Whois Multi-field Consistency (Strong)**
- If is_apnic_lir is FALSE and multiple ASNs share the same or highly similar whois_org, treat as STRONG evidence to MERGE, regardless of CC/RIR.

**D. Whois AS Name (Strong)**
- Same or very similar whois_as_name indicates likely siblings.

**E1. APNIC LIR Context (Critical)**
- If is_apnic_lir is TRUE: distrust whois_org; rely on whois_descr / whois_as_name / PeeringDB / Web Search.

**E2. Umbrella / Delegated-Admin Org Warning (Critical)**
- Do not merge specific independent institutions under a generic umbrella admin `whois_org` (ministry, university system), unless evidence shows they are subordinate operational branches of the same ultimate body.

**F. Website-only Relationship (Weak-to-Moderate)**
- Identical WEBSITE DOMAIN (not full URL) merges only when no stronger evidence exists. (Confidence <= 0.7).

**G. Fallback Default-Owner Grouping (Weak Merge Allowed)**
- Priority: 1. whois_descr, 2. whois_as_name, 3. whois_org, 4. peeringdb_org, 5. peeringdb_aka, 6. peeringdb_notes. Must set rule "G" and use low confidence (<= 0.6).

### 3. Step 2: Assign Canonical Organization Names
- Confirm every input ASN is assigned to exactly one final group.
- Prefer the Ultimate Parent Name ONLY if explicitly supported by evidence; otherwise, choose the most specific, unambiguous official organization name in the group.

### 4. Output Requirements
- Return ONLY a valid JSON object. No markdown, no extra text.
- MUST include `reasoning_process` BEFORE outputting results.

**JSON Schema Definition:**
{
  "reasoning_process": {
    "parent_group_discovery": "List parent-subsidiary links found (confidence >=0.70).",
    "conflict_resolution": "Explain how conflicting fields were resolved (e.g., prioritizing whois_org over peeringdb_org when Web Search claims the latter is independent).",
    "similarity_and_unknowns": "Note instances where highly similar whois_orgs were merged across borders despite 'Unknown' Web Search results."
  },
  "final_groups": [ [1,2], [3] ],
  "canonical_names": { "0": "Parent Company C", "1": "Standalone Entity D" },
  "merge_evidence": {
    "0": { "1": {"r": "A", "s": "ws+wo"}, "2": {"r": "A", "s": "ws+wa"} },
    "1": { "3": {"r": "G", "s": "wd", "n": "fallback owner"} }
  },
  "reasoning": "Concise overall summary.",
  "confidence": 0.85
}
"""


def render_decision_prompt(context: dict) -> str:
    import json
    datasets = context.get("datasets", {})
    evidence = context.get("evidence", {})
    perp = context.get("web_search_analysis", {})

    # 1. Evidence List
    evidence_lines = []
    
    # Sort ASNs by integer value for stability
    sorted_asns = sorted(evidence.keys(), key=lambda x: int(x))
    
    for asn in sorted_asns:
        rec = evidence[asn]
        # Compact line format
        extras = []
        
        # Explicitly output APNIC LIR status
        is_lir = bool(rec.get('is_apnic_lir'))
        extras.append(f"APNIC_LIR={is_lir}")
        
        if rec.get('peeringdb_org'): extras.append(f"PDB: {rec['peeringdb_org']}")
        if rec.get('peeringdb_aka'): extras.append(f"PDB_AKA: {rec['peeringdb_aka']}")
        
        if rec.get('peeringdb_notes'): extras.append(f"PDB_NOTES: {rec['peeringdb_notes']}")
        
        if rec.get('website'): extras.append(f"Web: {rec['website']}")
        
        if rec.get('country_code'): extras.append(f"CC: {rec['country_code']}")
        if rec.get('rir'): extras.append(f"RIR: {rec['rir']}")
        
        ex_str = ", ".join(extras)
        line = f"- ASN {asn}: Whois Org='{rec.get('whois_org')}', AS Name='{rec.get('whois_as_name')}'"
        if ex_str:
            line += f", {ex_str}"
        
        # Add description if brief
        descr = rec.get('whois_descr_items') or []
        if descr:
            d_str = "; ".join(descr[:3]) 
            line += f". Descr: {d_str}"
            
        evidence_lines.append(line)
    
    evidence_str = "\n".join(evidence_lines)

    # 2. Web Search Summary
    perp_lines = []
    if not perp:
        perp_lines.append("(No research results available)")
    else:
        # Groups
        for g in perp.get("groups", []):
            perp_lines.append(f"- Group \"{g.get('group_name')}\": Members {json.dumps(g.get('members'), ensure_ascii=False)}")
            perp_lines.append(f"  Reason: {g.get('reason')}")
            for claim in g.get("evidence") or []:
                perp_lines.append(f"  Evidence: {claim}")
            perp_lines.append(f"  Confidence: {g.get('confidence')}")
            
        # Independent
        if perp.get("independent"):
            perp_lines.append("- Independent/Singletons:")
            for i in perp["independent"]:
                perp_lines.append(f"  * {i.get('name')}: {i.get('reason')} (Conf: {i.get('confidence')})")
                
        # Unknown
        if perp.get("unknown"):
            perp_lines.append("- Unknown/Ambiguous:")
            for u in perp["unknown"]:
                perp_lines.append(f"  * {u.get('name')}: {u.get('reason')}")

        # Outliers
        if perp.get("outliers"):
             perp_lines.append("- Outliers:")
             for o in perp["outliers"]:
                 perp_lines.append(f"  * {o.get('string')} ({o.get('type')}): {o.get('reason')}")

    perp_str = "\n".join(perp_lines)

    prev_section = render_previous_month_section(
        context.get("previous_month_groups"), sorted_asns, context.get("previous_month_whois_changes")
    )

    # 3. Final Assembly
    user_prompt = f"""
      # Context
      Your goal is to determine the correct ULTIMATE PARENT organizational grouping for the ASNs below using the rule hierarchy in the system prompt.

      # Evidence Per ASN
      {evidence_str}

      # Web-Search-Derived Insights
      The following web-search-derived insights may provide evidence about merge/split relationships. 
      CRITICAL: You must weigh these strictly according to the system rules—specifically trusting high-confidence (>=0.70) Parent links, ignoring "Unknown" categories, and enforcing the Legal Anchor (`whois_org` for non-APNIC LIRs) override when ASN fields conflict:
      {perp_str}
{prev_section}
      # Task
      Apply the full rule hierarchy from the system prompt in priority order.

      Important requirements:
      1. First determine the sibling grouping of all ASNs under their Ultimate Parent (where evidence permits).
      2. After the grouping is finalized, assign one canonical organization name to each final group.
      3. Do not let canonical naming change the grouping decision.
      4. Ensure every input ASN appears in exactly one final group.
      5. Ensure merge_evidence covers every ASN in every group.
      6. Any ASN attached only via fallback must be explicitly marked with rule "G".
      7. You MUST output the `reasoning_process` object FIRST to document your step-by-step logic. Ensure you use the exact keys specified in the system schema (`parent_group_discovery`, `conflict_resolution`, `similarity_and_unknowns`).
      8. Put all explanations ONLY inside the designated JSON fields (`reasoning_process`, `reasoning`, and `n`).

      Return ONLY the valid JSON object required by the system prompt.
      """
    return user_prompt.strip()


def render_previous_month_section(prev_groups, asns, whois_changes=None) -> str:
    """Prompt section with last month's published grouping (stability prior).
    Empty when the work item has no previous month grouping. ``whois_changes``
    ({asn: [last_month, now]}) lists ASNs whose whois_org changed since then."""
    if not prev_groups:
        return ""
    listed = {str(a) for g in prev_groups for a in g}
    new_asns = [a for a in asns if a not in listed]
    lines = [f"      - Group {i + 1}: {json.dumps(g)}" for i, g in enumerate(prev_groups)]
    new_str = json.dumps([int(a) for a in new_asns]) if new_asns else "none"
    changed = sorted((whois_changes or {}).items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0)
    change_lines = [
        f"      - ASN {a}: {json.dumps(old, ensure_ascii=False)} -> {json.dumps(now, ensure_ascii=False)}"
        for a, (old, now) in changed
    ]
    changed_str = ("\n" + "\n".join(change_lines)) if change_lines else " none"
    return f"""
      # Previous Month Grouping (stability prior)
      Last month's published grouping of these ASNs. Each group below was a separate organization last month:
{chr(10).join(lines)}
      ASNs new this month (no previous grouping): {new_str}
      ASNs whose whois_org changed since last month (last month -> now):{changed_str}

      These rules OVERRIDE rules A-G of the system prompt wherever they conflict:
      P1. Keep last month's grouping by default. Your output should match it except where P2, P3 or P6 applies.
      P2. Split ASNs that were in the same group last month ONLY if the evidence positively shows different ultimate parents today (e.g. a whois_org that now names an unrelated company, or web search placing that specific entity independent of / in a different group from the others with confidence >= 0.70 and a reason about that entity). "Unknown", low confidence, missing web results, or merely different whois_org strings (e.g. country subsidiaries of one brand) are NOT reasons to split.
      P3. Merge ASNs that were in different groups last month ONLY if (a) rule A0 or C applies (same or highly similar whois_org), or (b) a web search group lists that specific entity AND its reason or evidence is about that entity's own ownership. Being listed in a high-confidence group whose reason only concerns other members is NOT enough.
      For P2 and P3, a Web Search reason that only says the entities share a brand, name or "ecosystem", or are "X entities", is NOT evidence. The reason or evidence must state ownership or control of that entity (acquisition, stake, subsidiary, sale or spin-off); otherwise keep last month's grouping.
      P4. ASNs new this month: decide with the normal rules; they may join an existing group.
      P5. Use rule code "P" in merge_evidence for an ASN kept in a group only because of last month's grouping. In reasoning_process, name every change from last month's grouping and the evidence for it.
      P6. An ASN whose whois_org changed since last month (listed above) may have been sold or transferred, so P1 alone does not keep it. Decide by its NEW whois_org:
        - If web search places the new whois_org under a different ultimate parent than its group from last month (confidence >= 0.70), move the ASN: put it with this item's ASNs of that ultimate parent (often a separate group last month), or in a group of its own if there are none.
        - Keep it in last month's group if rule A0 or C ties the new whois_org to that group's whois_orgs, or web search ties it to that group's ultimate parent.
        - If there is no evidence either way (e.g. a reformatted or renamed legal name with no ownership information), keep last month's grouping.
        Use rule code "P6" in merge_evidence for these ASNs, and in reasoning_process state for each whether it stayed or moved and why.
"""


# ---------------------------------------------------------------------------
# Agent 3: repair (fixes missing / duplicated / hallucinated ASNs)
# ---------------------------------------------------------------------------

def build_repair_user_prompt(
    context: Dict[str, Any],
    flawed_decision: Dict[str, Any],
    issues: Dict[str, Any],
) -> str:
    """
    Build the 4th-turn user message for multi-round AI repair.

    Describes only the specific issues (missing / duplicate / hallucinated ASNs)
    and asks the LLM to return a *minimal* correction payload using the
    original group indices from its previous (flawed) response.
    """
    evidence = context.get("evidence", {})
    dec_body = flawed_decision.get("decision", flawed_decision)
    fg = dec_body.get("final_groups", [])
    cn = dec_body.get("canonical_names", {})

    sections: List[str] = ["# Repair Required",
                           "Your previous response has issues that need correction.\n"]

    # --- Missing ASNs ---
    missing_asns = issues.get("missing") or []
    if missing_asns:
        sections.append("## Missing ASNs")
        sections.append(
            "The following ASNs were in the input but missing from your output. "
            "Your current task is to classify them.\n"
        )
        for asn in sorted(missing_asns, key=lambda x: int(x)):
            rec = evidence.get(asn, {})
            info = f"- AS{asn}: your previous result misses this ASN."
            extras = [f"Org='{rec.get('whois_org', '')}'",
                      f"AS_Name='{rec.get('whois_as_name', '')}'"]
            if rec.get("peeringdb_org"):
                extras.append(f"PDB='{rec['peeringdb_org']}'")
            if rec.get("website"):
                extras.append(f"Web='{rec['website']}'")
            info += "  Evidence: " + ", ".join(extras)
            sections.append(info)
        sections.append("")

    # --- Duplicate ASNs ---
    dup_asns = issues.get("duplicates") or []
    if dup_asns:
        sections.append("## Duplicate ASNs")
        sections.append(
            "The following ASNs appear under two or more groups in your previous "
            "response. You should reclassify each to a single correct group.\n"
        )
        # Build group membership for context
        for asn in sorted(dup_asns, key=lambda x: int(x)):
            gids = []
            for gi, members in enumerate(fg):
                if isinstance(members, list) and int(asn) in members:
                    gids.append(str(gi))
            sections.append(
                f"- AS{asn}: appears under groups {', '.join(gids)}. "
                f"Reclassify to the single correct group."
            )
        sections.append("")

    # --- Hallucinated ASNs ---
    hallu_asns = issues.get("hallucinated") or []
    if hallu_asns:
        sections.append("## Hallucinated ASNs")
        sections.append(
            "The following ASNs in your output do NOT exist in the input. "
            "They must be removed.\n"
        )
        for asn in sorted(hallu_asns, key=lambda x: int(x)):
            sections.append(f"- AS{asn}")
        sections.append("")

    # --- Instructions ---
    sections.append("# Instructions")
    sections.append(
        "Return ONLY a JSON object with corrections for the problematic ASNs "
        "listed above. Use the SAME group indices from your previous response.\n"
        "\n"
        "Schema:\n"
        "```\n"
        "{\n"
        '  "corrections": {\n'
        '    "<group_index>": {\n'
        '      "<asn>": {\n'
        '        "r": "<rule_code>",\n'
        '        "s": "<source_codes>",\n'
        '        "n": "<short note>"\n'
        "      }\n"
        "    }\n"
        "  },\n"
        '  "removals": ["<asn>", ...],\n'
        '  "new_groups": [\n'
        "    {\n"
        '      "name": "New Entity Name",\n'
        '      "members": {\n'
        '        "<asn>": {"r": "G", "s": "", "n": "..."}\n'
        "      }\n"
        "    }\n"
        "  ]\n"
        "}\n"
        "```\n"
        "\n"
        "- `corrections`: for each ASN that needs to be placed or moved, map it "
        "to the correct group index with merge_evidence.\n"
        "- `removals`: list ASNs to delete (hallucinations). May be empty [].\n"
        "- `new_groups`: for missing ASNs that don't fit any existing group, "
        "create a new group here. May be empty [].\n"
        "\n"
        "IMPORTANT: Do NOT output the full decision. Only output the correction JSON."
    )

    return "\n".join(sections)


def build_repair_messages(
    context: Dict[str, Any],
    flawed_decision: Dict[str, Any],
    issues: Dict[str, Any],
) -> List[Dict[str, str]]:
    """
    Construct the 4-message multi-round conversation for AI repair:
      1. system  — original DECISION_SYSTEM_PROMPT
      2. user    — original decision user prompt (re-rendered from context)
      3. assistant — the flawed LLM response (replayed)
      4. user    — targeted repair prompt
    """
    _render = render_decision_prompt

    dec_body = flawed_decision.get("decision", flawed_decision)
    return [
        {"role": "system", "content": DECISION_SYSTEM_PROMPT},
        {"role": "user", "content": _render(context)},
        {"role": "assistant", "content": json.dumps(dec_body, ensure_ascii=False)},
        {"role": "user", "content": build_repair_user_prompt(context, flawed_decision, issues)},
    ]
