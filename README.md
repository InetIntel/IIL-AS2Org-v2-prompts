# Prompts of the LLM agents for AS-to-organization mapping

This repository contains the complete prompts of the three LLM agents used in
our pipeline that groups Autonomous Systems (ASes) into organizations. The
prompt text is extracted verbatim from the production code; `render_examples.py`
renders every prompt on a synthetic input so they can be read without running
anything.

| # | Agent | Role | Prompt | Rendered example |
|---|---|---|---|---|
| 1 | Web search | Given the organization names of one work item, searches the web and groups names that share an ultimate parent | `WEB_SEARCH_PROMPT_TEMPLATE`, output schema `WEB_SEARCH_OUTPUT_SCHEMA` | [`examples/1_web_search_prompt.txt`](examples/1_web_search_prompt.txt), [`examples/1_web_search_output_schema.json`](examples/1_web_search_output_schema.json) |
| 2 | Decision | Given per-ASN registry evidence and the web search result, groups the ASNs into sibling sets and names each set | system: `DECISION_SYSTEM_PROMPT`; user: `render_decision_prompt()` (+ optional `render_previous_month_section()`) | [`examples/2_decision_system_prompt.txt`](examples/2_decision_system_prompt.txt), [`examples/2_decision_user_prompt.txt`](examples/2_decision_user_prompt.txt) |
| 3 | Repair | When a decision misses, duplicates or invents ASNs, replays the decision conversation and asks for a minimal correction | `build_repair_messages()`, `build_repair_user_prompt()` | [`examples/3_repair_messages.json`](examples/3_repair_messages.json), [`examples/3_repair_user_prompt.txt`](examples/3_repair_user_prompt.txt) |

All prompts and renderers are in [`prompts.py`](prompts.py).

## How the agents are called

| Agent | API | Model | Settings |
|---|---|---|---|
| Web search | Responses API with the `web_search` tool | `gpt-5.2` | `temperature=0`, `max_tool_calls=20`, `max_output_tokens=8196`, strict JSON schema output |
| Decision | Chat Completions (Batch API) | `gpt-5.2` | `temperature=0`, `response_format=json_object`; messages `[system, user]` |
| Repair | Chat Completions (Batch API) | `gpt-5.2` | same as decision; messages `[system, user, assistant (flawed decision), user (repair)]` |

The web search prompt is sent as the single input (no system prompt).

The decision user prompt has three parts: one line of evidence per ASN (WHOIS
organization, AS name, APNIC LIR flag, PeeringDB organization / aka / notes,
website, country, RIR, WHOIS description), a summary of the web search result,
and, from the second month on, the "Previous Month Grouping" section with the
stability rules P1-P6.

## Excluded SLDs

Before the agents run, work items whose ASNs share a website second-level
domain (SLD) are merged into one work item. The 33 SLDs of generic hosting,
CDN, code-hosting and social media platforms in
[`stop_slds.py`](stop_slds.py) are excluded from this merge, since unrelated
ASNs share them.

## Reproducing the examples

Python 3.8+ and no dependencies:

```
python render_examples.py
```

The example input uses ASNs from the documentation range (RFC 5398) and
fictitious organization names.
