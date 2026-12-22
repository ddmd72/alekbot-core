---
category: output_format
class: output_format
metadata:
  description: 'CoachingPlanCheckerAgent: the findings of a plan check as one JSON object (COACHING_PLATFORM_RFC
    §5.3.6)'
  override_by:
  - SYSTEM
  - AGENT
  source: first version, COACHING_PLATFORM_RFC P15, not uploaded
token_id: OUTPUT_FORMAT_COACHING_PLAN_CHECKER
---
downstream: "Code reads your answer, not a person: it takes the list and stores each finding as a record of its own, which the coach then answers one by one. An answer code cannot read is thrown away whole and asked for again, so nothing but the object goes into it."

format: "One JSON object with the single key findings, a list; no code fence and no words around it. The list is empty when the plan holds as it is."

shape: '{"findings": [{"part": string, "criterion": string, "text": string}]}'

fields: [
    "part: where in the plan it is, named the way the plan names it: the number of the unit or line, or the prose. The coach finds the place by it.",
    "criterion: what that place does not meet: the section of the message and the value, date, id or demand in it. The coach checks your ground by it before accepting.",
    "text: what is wrong and what it leads to for the client, in whole sentences that make sense without the other findings, since each is read alone.",
    "Each finding holds all three, none of them empty, and nothing else. Write them in the language the plan is written in; ids and field names stay as they are.",
]
