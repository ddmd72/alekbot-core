---
category: output_format
class: output_format
metadata:
  description: LelikSummarizerAgent, the end-of-call note of a plain call — {keep,
    title, summary} JSON output contract; keep=false leaves no note
  override_by:
  - SYSTEM
token_id: OUTPUT_FORMAT_LELIK_SUMMARIZER_COMPANION
uploaded_by: lelik_call_summary_keep
---
format: "Code reads your output, so it is one JSON object and nothing else: no markdown fences, no text before or after it. It has three fields. keep is your decision, true or false: when it is false, code posts nothing to the chat and writes nothing to the history, so the call leaves no trace in either; when it is true, the note is posted to the chat and kept in the history. summary is the note itself, exactly as the rules above describe it; code passes it on unchanged to where the note goes. title is a short name for the call, saying in a few words what it was about; code names the call by it in its own records when the call leaves no note, and may show it next to the call's date and time, so it never repeats them.
{\"keep\": <true or false>, \"title\": \"<a few words naming what the call was about>\", \"summary\": \"<the note, or an empty string when keep is false>\"}"

rules: [
    "All three fields are always present. keep is the JSON value true or false, never a string.",
    "When keep is true, summary is never empty. When keep is false, summary is an empty string.",
    "title: at most eight words, in the same language as summary would be, naming the subject of the call; no date or time, no emoji, no quotation marks, no full stop at the end.",
]