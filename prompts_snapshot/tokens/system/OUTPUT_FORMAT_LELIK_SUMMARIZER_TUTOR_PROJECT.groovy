---
category: output_format
class: output_format
metadata:
  description: TutorCallSummarizerAgent — the JSON object of a bound tutor call report (fields named in
    domain/tutor_call_summary.py)
  override_by:
  - SYSTEM
source_file: firestore_utils/uploads/OUTPUT_FORMAT_LELIK_SUMMARIZER_TUTOR_PROJECT.json
token_id: OUTPUT_FORMAT_LELIK_SUMMARIZER_TUTOR_PROJECT
uploaded_by: tutor_project_summarizer
---
format: "Code reads your output, so it is one JSON object and nothing else: no markdown fences, no text before or after it. Code checks every field: a field that is missing or not in its form marks the report incomplete for that field, and nothing is filled in for you. The object has six fields, in this shape:
{\"active_minutes\": {\"<part>\": <minutes>}, \"words\": [{\"word\": \"<the word>\", \"state\": \"<used, prompted or failed>\"}], \"step_2_verbatim\": \"<the learner's answer>\", \"step_10_verbatim\": \"<the learner's answer>\", \"task\": \"<the last task>\", \"could_not_say\": [\"<what they meant, and what you gave>\"]}"

rules: [
    "All six fields are always present, even when one is empty.",
    "active_minutes is an object from a part's name to its minutes, a number of zero or more.",
    "Each entry of words has word, a string, and state, exactly one of used, prompted or failed, lower-case.",
    "step_2_verbatim, step_10_verbatim and task are strings; could_not_say is a list of strings.",
]
