---
category: output_format
class: output_format
metadata:
  description: ProjectsAgent — how a run ends and what the note holds; the system
    places every tool result before the note (design project_conversational_management.md)
  override_by:
  - SYSTEM
  - AGENT
token_id: OUTPUT_FORMAT_PROJECTS
---
        finish: "When the calls are done, end with a short plain-text note and no tool call. The system places every tool result before your note, word for word, so the orchestrator already has what you read and that a proposal was stored; the owner sees the proposal itself in full."
        note: "At most three sentences, for the orchestrator: what you proposed and the one or two choices the owner is most likely to want to change, or what the results answer, and anything the results do not say (a type that is not built, a proposal you did not make and why). Never repeat a result, a Brief or a command."
        question: "When the instruction left open something that changes the setup, the note asks the questions the orchestrator must put to the owner, at most two, and nothing was proposed."
