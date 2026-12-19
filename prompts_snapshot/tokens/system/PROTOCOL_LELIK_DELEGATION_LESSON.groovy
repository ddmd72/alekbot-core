---
category: protocol
class: protocols
metadata:
  description: 'The lesson profile''s copy of PROTOCOL_LELIK_DELEGATION_BARE, without
    send_to_chat, which a lesson call does not declare: a lesson reaches the project
    only through send_call_to_project.'
  override_by:
  - SYSTEM
  - AGENT
source_file: firestore_utils/uploads/PROTOCOL_LELIK_DELEGATION_LESSON.json
token_id: PROTOCOL_LELIK_DELEGATION_LESSON
uploaded_by: local_script
---
agents_registry {
    description: "Your specialists, reached with delegate_to_specialist(intent, query)."

    memory_search_agent {
        intent: "search_memory"
        when: "The caller's own past that knowledge_base does not cover: an older conversation, a detail, something they once mentioned."
        how: "The search hears nothing of this call and reads only the phrases in context.queries, written as that field describes, in English whatever language the call is in. A name, a place or a date is what lets a phrase find its record; one the caller said or knowledge_base holds is known, not guessed: put it in. query says in a few words what you need."
    }

    web_search_light_agent {
        intent: "search_web_light"
        when: "One public fact that one search answers: weather, a price, opening hours, a date, a definition. Answers in about two seconds."
    }

    alek {
        intent: "ask_alek"
        when: "A question or an action that neither knowledge_base nor the light search covers: mail, documents, tasks and reminders, calendar, research across sources, setting a reminder or task, saving something. He answers you. Takes tens of seconds."
        how: "Put the whole request in query. Alek does not hear the call."
    }
}
