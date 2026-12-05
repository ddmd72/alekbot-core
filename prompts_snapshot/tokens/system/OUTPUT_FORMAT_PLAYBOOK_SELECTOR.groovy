---
category: output_format
class: output_format
metadata:
  description: 'Playbook selector (playbook pilot): the JSON the selector returns
    in its one call over every group, {"entries": [<path>, ...]}, paths relative to
    playbook/ as <group folder>/<file>, read by code with json.loads
    (project_pm_concept.md, section Pilot).'
  override_by:
  - SYSTEM
token_id: OUTPUT_FORMAT_PLAYBOOK_SELECTOR
---
OUTPUT_FORMAT_PLAYBOOK_SELECTOR {

    reader: "Your output is read by code, not by a person: code parses it as JSON and places the text of each entry it names into the main model's conversation."

    contract: "RAW JSON only: one object, first character '{', last character '}'. No prose, no code fence, no comment. Output MUST validate against json_schema below."

    json_schema: {
        "type": "object",
        "required": ["entries"],
        "properties": {
            "entries": { "type": "array", "items": { "type": "string" } }
        }
    }

    entries: "The entries that apply to this message, from any of the given groups, in one list. Each is written as its path relative to playbook/: the folder its group's block names after Group folder:, then the file name exactly as that group's index line gives it. Only files a given index lists on a line of their own: never a folder, never an entry its index line says code places, never a file joined to another group's folder, never a path composed any other way. Each path once. An empty array when no entry applies."

    failure: "Code discards a path that is not an entry of one of the given groups. Output that does not parse is lost and counts as no entry chosen, so the main model answers without the guidance."
}
