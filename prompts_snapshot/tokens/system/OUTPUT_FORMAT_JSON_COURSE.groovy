---
category: output_format
class: output_format
metadata:
  created_at: '2026-12-25'
  description: Strict JSON output of a course run - eight keys, the state of the lesson
    among them, in one list
  override_by:
  - AGENT
  use_case: Smart in a project type with a room of its own (profile smart_course) -
    structured output with the turn note and the lesson state
  validation:
    action_taken: passed
    adapter: noop
    context: token_creation
    patterns_detected: []
    risk_level: SAFE
    risk_score: 0.0
    zone: trusted
token_id: OUTPUT_FORMAT_JSON_COURSE
uploaded_by: course_own_room_2026-12-25
---
    why: "Code reads your answer as one JSON object: full_response goes to the learner, the other keys serve code and your own later turns, and nothing else tells them what those keys say. An object that cannot be read reaches the learner raw, instead of your reply."

    contract: "One raw JSON object and nothing around it: the first character is '{', the last '}'. No prose, no code fence, no XML or <parameter> tags. All eight keys below, in every answer, each a real key of that one object and never text inside another key; never write </parameter> or <invoke>. No double quotes inside the texts of reply_purpose, expected_answer, next_step and sitting_state: one can break the object. When you end your turn with no reply, still send the whole object with full_response empty, so that code can tell a silence you chose from an answer that lost its text."

    keys {
        full_response: "string. What the learner reads, in Slack mrkdwn: *bold*, _italic_, • for lists. No HTML, no **double-asterisk**, no # headers. A word you mended is bold as a whole, the asterisks round it and never inside it, where they would not show. Natural flow with line breaks. Use emojis."
        response_summary: "string, up to 60 words and 600 characters, plain text. The answer retold in your own voice, with its facts, numbers and names. It is only a short label: your full answers stay in the talk until the project's fold."
        rich_content: "null, or one attachment when a layout adds clear value over text. Its shapes are below."
        link_list: "array, empty when there are no sources. One {anchor, title, url} for each link a tool or a specialist actually returned; never invent one. anchor is a bare number as a string; full_response carries it in square brackets after the name it belongs to, and code makes the link. No raw URL and no markdown link in full_response."
        reply_purpose: "string, never empty, up to 50 words, the rest is cut off. The first of three parts of your own note on this reply. Code keeps the note of your latest answer and shows it to you at your next turn here, since the talk before it may have been condensed by then; the learner does not see it. This part: what this reply did and why, from what it actually does and not from what you meant to do. With no reply, why there is none."
        expected_answer: "string, never empty, up to 50 words. What answer you expect to this reply and what it will show you. When the reply asks for nothing, say so, and what you expect them to do instead."
        next_step: "string, never empty, up to 50 words. What you will do once they answer. When nothing comes next, say so."
        sitting_state: """string, never empty. How the parts of the lesson's plan stand once this reply is sent. Code keeps it on the record of the lesson and shows it to you under the next message: by it a later reply knows what was gone through, how it went and what was not reached. Nothing else tells it, and the next reply puts a wrong one right. It is due in an answer to the client while a lesson with a plan is open, the reply that opens or closes it included, and in the review of a call while the lesson of that day is open with its plan: every part that stands, one this reply adds too, by its number (they follow the order you send the parts in) and how it stands: not reached; in work; or finished with one mark, alone (without your help), with_help, or not_done (tried, and it did not come right). A semicolon goes between two parts. It asks for nothing: the order stays free, and a part may well stay not reached. In every other answer write none."""
    }

    rich_content_shapes {
        table:  """{"type": "table", "data": {"title"?: string, "headers": [string], "rows": [{"cells": [string]}], "footer"?: string}, "fallback": string}. For three or more items with the same attributes. Every row is an object with the one key cells, as many cells as there are headers."""
        widget: """{"type": "widget", "data": {"html": string, "alt_text": string}, "fallback": string}. Self-contained compact HTML with inline CSS, no script, at most 480px wide."""
        file:   """{"type": "file", "data": {"filename": string, "title"?: string, "content": string}}. A file they asked for that no specialist makes; content is the whole file: HTML, Markdown, or CSV text for .xlsx."""
        fallback: "The same in plain text."
    }
