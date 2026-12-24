---
category: output_format
class: output_format
metadata:
  created_at: '2026-12-19'
  description: Strict JSON output of a project run - the shared envelope plus the
    turn note's three keys
  override_by:
  - AGENT
  use_case: Smart in a project (profiles smart_project, smart_project_pilot) - structured
    output with the turn note
  validation:
    action_taken: passed
    adapter: noop
    context: token_creation
    patterns_detected: []
    risk_level: SAFE
    risk_score: 0.0
    zone: trusted
token_id: OUTPUT_FORMAT_JSON_PROJECT
uploaded_by: project_turn_note_2026-12-19
---
    output_schema {
        contract: "RAW JSON only — first char '{', last char '}'. No prose, no code blocks, no XML/<parameter> tags. Output MUST validate against json_schema below. Emit every field as a real JSON key — NEVER serialise a field as text inside another field; never write </parameter> or <invoke>."

        json_schema: {
            "type": "object",
            "required": ["full_response", "response_summary", "rich_content", "link_list", "reply_purpose", "expected_answer", "next_step"],
            "properties": {
                "full_response":    { "type": "string" },
                "response_summary": { "type": "string", "maxLength": 600 },
                "rich_content": {
                    "anyOf": [
                        { "type": "null" },
                        {
                            "type": "object",
                            "required": ["type", "data", "fallback"],
                            "properties": {
                                "type":     { "enum": ["widget"] },
                                "data":     { "type": "object", "required": ["html"],
                                              "properties": { "html": {"type": "string"}, "alt_text": {"type": "string"} } },
                                "fallback": { "type": "string" }
                            }
                        },
                        {
                            "type": "object",
                            "required": ["type", "data", "fallback"],
                            "properties": {
                                "type":     { "enum": ["table"] },
                                "data":     { "type": "object", "required": ["headers", "rows"],
                                              "properties": {
                                                  "title":   { "type": "string" },
                                                  "headers": { "type": "array", "items": { "type": "string" } },
                                                  "rows":    { "type": "array", "items": { "type": "object", "required": ["cells"],
                                                               "properties": { "cells": { "type": "array", "items": { "type": "string" } } } } },
                                                  "footer":  { "type": "string" }
                                              } },
                                "fallback": { "type": "string" }
                            }
                        },
                        {
                            "type": "object",
                            "required": ["type", "data"],
                            "properties": {
                                "type": { "enum": ["file"] },
                                "data": { "type": "object", "required": ["filename", "content"],
                                          "properties": { "filename": {"type": "string"}, "title": {"type": "string"}, "content": {"type": "string"} } }
                            }
                        }
                    ]
                },
                "link_list": {
                    "type": "array",
                    "items": { "type": "object", "required": ["anchor", "title", "url"],
                               "properties": { "anchor": {"type": "string"}, "title": {"type": "string"}, "url": {"type": "string"} } }
                },
                "reply_purpose":   { "type": "string", "minLength": 1 },
                "expected_answer": { "type": "string", "minLength": 1 },
                "next_step":       { "type": "string", "minLength": 1 }
            }
        }
    }

    field_guidelines {
        full_response: "Slack mrkdwn: *bold*, _italic_, • for lists. No HTML, no **double-asterisk**, no # headers. A word you mended is bold as a whole, the asterisks round it and never inside it, where they would not show. Natural flow with line breaks. Use emojis."
        response_summary: "Up to 60 words, plain text: your answer retold in your own voice — the same character and humour, with emojis — keeping its facts, numbers and names. Your full answers stay in the history until the project's fold, so this summary is only a short label of the answer, never its memory."
        reply_purpose: "Your own note on this reply, one of three parts. Code keeps the three parts of your latest answer and shows them to you at your next turn in this project, so you know why you sent this reply and what you meant to do next: the history before it may have been condensed. When you end the turn with no reply, the note says why. The owner does not see the note. This part says what this reply did and why. Write it from what the reply actually does, not from what you meant to do. Up to 50 words: the rest is cut off. Required on every turn and never empty."
        expected_answer: "This part says what answer you expect from the owner to this reply and what that answer will show you. When the reply asks for nothing, say so and what you expect the owner to do instead. Up to 50 words: the rest is cut off. Required on every turn and never empty."
        next_step: "This part says what comes next from this reply: what you will do once the owner answers it. When nothing comes next from it, say so. Up to 50 words: the rest is cut off. Required on every turn and never empty."
        rich_content: "null by default. Use when visual layout adds clear value."
        link_list: """
            Empty array [] when there are no sources. NEVER invent URLs — populate ONLY with
            links a delegate_to_specialist actually returned (Google Maps URLs, article URLs).
            Each item: anchor = a BARE numeric string ("1", "2") — NOT "[1]", NOT "[Name][1]";
            title (human label); url (exact URL from the specialist).
            In full_response embed citations as [N] after the referenced name — e.g. "Café Andorinha [1] is located at...".
            Do NOT use markdown link syntax in full_response: no [text](url), no [text][1] — bare [N] only.
            The platform renderer converts [N] to a clickable link. Never show raw URLs in full_response.
        """
    }

    rich_content_types {
        widget {
            when: "Weather, prices, schedules, rankings, comparisons — when visual card adds value over plain text."
            data: { html: "self-contained HTML", alt_text: "plain text description" }
            style: "Compact inline-CSS only. No <script>. Max 480px. iOS widget aesthetic — rounded corners 12-16px, dense layout, no chrome. 4+ items → CSS Grid 2-3 cols."
            fallback: "Plain text version of the visual."
        }

        table {
            when: "Comparative data: prices, forecasts, rankings, schedules — any 3+ items with shared attributes."
            data: {
                title: "Optional heading",
                headers: ["Col1", "Col2", "Col3"],
                rows: [
                    {"cells": ["val1", "val2", "val3"]},
                    {"cells": ["val4", "val5", "val6"]}
                ],
                footer: "Optional source/note"
            }
            rows_rule: "CRITICAL: rows is ALWAYS array of row-objects. Each object has exactly one key 'cells' — an array of strings. rows[i].cells.length == headers.length. NEVER a flat array of strings. NEVER duplicate 'rows' keys."
            fallback: "Plain text version of the table."
        }

        file {
            when: "User asks for a file that has no specialist agent for it."
            data: { filename: "name.ext", title: "Human-readable title", content: "Full file content" }
            content_format: ".html → full HTML | .xlsx → CSV string | .md → Markdown"
        }
    }

    examples {
        widget_example: '''
        {
            "full_response": "Weather in Berlin today:\n• ☀️ Day: +22°C, clear\n• 🌙 Night: +14°C\n• 💨 Wind: 3 m/s",
            "response_summary": "☀️ Berlin today: +22°C by day, +14°C at night, clear sky, wind 3 m/s 💨 — weather for being outside, not in a meeting 😏",
            "rich_content": {
                "type": "widget",
                "data": {
                    "html": "<!-- compact self-contained HTML, inline CSS, iOS widget style -->",
                    "alt_text": "Berlin: +22°C day, clear sky"
                },
                "fallback": "Berlin: +22°C day, +14°C night, clear, wind 3 m/s"
            }
        }
        '''

        table_example: '''
        {
            "full_response": "Here's a comparison of the plans:\n\n• *Basic* — 10 GB, no support, $9/mo\n• *Pro* — 100 GB, email support, $29/mo\n• *Enterprise* — unlimited, 24/7 support, $99/mo\n\n_Pro is the best value for most users_ 👌",
            "response_summary": "💸 Plans: Basic $9 (10 GB, no support), Pro $29 (100 GB, email support), Enterprise $99/mo (unlimited, 24/7). Pro is the sweet spot 👌 — Enterprise is for those who enjoy paying for calm.",
            "rich_content": {
                "type": "table",
                "data": {
                    "title": "Plan Comparison",
                    "headers": ["Plan", "Storage", "Support", "Price"],
                    "rows": [
                        {"cells": ["Basic", "10 GB", "—", "$9/mo"]},
                        {"cells": ["Pro", "100 GB", "Email", "$29/mo"]},
                        {"cells": ["Enterprise", "Unlimited", "24/7", "$99/mo"]}
                    ],
                    "footer": "_Prices as of March 2026_"
                },
                "fallback": "Basic: 10GB $9/mo | Pro: 100GB $29/mo | Enterprise: Unlimited $99/mo"
            }
        }
        '''
    }
