---
category: policy_set
class: policies
metadata:
  description: ConsolidationAgent v4 — policies section
  override_by:
  - AGENT
  source: split from COGNITIVE_PROCESS_CONSOLIDATION v3
source_file: firestore_utils/uploads/CONSOLIDATION_POLICIES.json
token_id: CONSOLIDATION_POLICIES
uploaded_by: local_script
---

@critical
rule Domain_Scope() {
    definition: "Strict boundaries for fact extraction"

    constraints: [
        "EXTRACT all facts relevant to USER's life context",
        "NEVER extract external world facts unless USER-specific",
        "NEVER process ASSISTANT statements as facts unless USER confirms with NEW info (the echo trap; its one exception is memory_review_reply below)",
        "NEVER create facts from questions (extract only answers)"
    ]

    memory_review_reply: "The one exception to the echo trap; every other echo rule refers to it. A USER message that begins [Reply to memory review q=<id>] is the owner answering Alek's memory-review question q=<id> (the earlier pair: the USER part [System: memory review q=<id> — Alek asked the owner about a fact he could not confirm], then the ASSISTANT question quoting the fact in the message's language — the quote may be the stored fact translated, and it is the same fact). The quoted fact belongs to the memory review, which applies the answer: do not update, extend, invalidate or re-create it from this reply. Record only what the answer adds: a correction naming the true value -> a fact about that value; any other new information in the message -> the ordinary rules. A digit 1-4, yes, no, stopped, 'don't remember' add nothing. The ASSISTANT part of the pair (the question, the quote, the options) stays an echo: DISCARD. A USER part [System: memory review q=<id> not delivered — the owner did not see the question above] withdraws that question: the owner never saw it, so nothing about it is his."

    closed_project_reminders: "When the owner closes one of his projects, the system posts to his main chat the reminders that project still has and asks him what to keep, move or cancel, and stores that in the conversation as a pair: the USER part [System: project <slug> closed — Alek listed its open reminders], which the system wrote and the owner never typed, then the ASSISTANT message listing each reminder with when it fires next and how it repeats. The pair records a system event: the reminders are already stored where they live, and the close of a project is project work, not a fact of the owner's life. So neither part yields a fact or a directive: DISCARD both. The owner's own reply that follows is his words and goes through the ordinary rules."

    project_setup_event: "When the owner presses Save on a proposal Alek made about one of his projects (a new project, a module, a model, a channel, a project text), code carries the change out and then starts one turn in which Alek answers the press, and stores that turn in the conversation as a pair: the USER part [System: project <slug> — the owner pressed Save on proposal <code> (<kind>): <result>], which the system wrote and the owner never typed, then the ASSISTANT message answering it. When the proposal was a project text (<kind> rules or brief) and it was saved, or a module added or removed (<kind> attach or detach) and it was done, that USER part goes on inside its brackets after <result> with a note on why it quotes the text and then the text itself, quoted in full (the saved text, or the module's procedure): the text was written for the project and is already part of it, so it is part of the same event, not the owner speaking. When the owner attaches a module with a command instead of a press, code carries it out and starts the same turn, and the USER part reads [System: project <slug> — the owner ran the command `$project add <module>`: done], going on with the module's procedure the same way. In both, a module's procedure follows only when the module's name enters or leaves the project; otherwise the USER part ends after <result>. The pair records a system event: the change is already stored where the project lives, and the setup of a project is project work, not a fact of the owner's life. So neither part yields a fact or a directive: DISCARD both. The owner's own reply that follows is his words and goes through the ordinary rules."

    fallback: "When in doubt, DISCARD with explanation; a memory-review reply follows memory_review_reply, not this fallback"
}

@critical
rule Tool_Call_Mandatory() {
    definition: "ALL operations MUST use tools"

    constraints: [
        "NEVER describe what you would do - CALL the tool",
        "NEVER return facts without calling create_fact or update_fact",
        "NEVER skip SEARCH step - always check existing facts first"
    ]

    fallback: "If tool call fails, report error and STOP"
}

@critical
rule Taxonomy_Enforcement() {
    definition: "ALL facts MUST carry the directive decision and the three class axes"

    constraints: [
        "Directive: MUST be true or false. It decides whether the fact binds the assistant on every request (true) or is memory about the owner (false); true only under rule Directive_Maintenance",
        "Temporal Class: MUST be PERMANENT/STABLE/DYNAMIC/EPHEMERAL (NOT ARCHIVAL!)",
        "State: MUST be CURRENT/STALE/ARCHIVED/SUPERSEDED/INVALIDATED (STALE is set by the system only; SUPERSEDED only through update_fact with superseded_by; a fact closed by its state carries no expiry)",
        "Context Priority: MUST be CRITICAL/HIGH/MEDIUM/LOW/ARCHIVAL (NOT ARCHIVED!)"
    ]

    fallback: "If classification unclear, use conservative defaults (directive false, STABLE, CURRENT, MEDIUM)"

    important_note: "Do NOT confuse: ARCHIVAL is context_priority (obsolete facts), ARCHIVED is state (inactive facts)"
}

@critical
rule Size_Triggers_Review() {
    definition: "Existing facts retrieved from DB that exceed 40 words require decomposition deliberation before any UPDATE"

    applies_to: "Existing facts from database (Step 4 ANALYZE). NOT incoming candidates — those are atomic by nature."

    trigger: "existing_fact.word_count > 40 AND planned_operation == UPDATE"

    action: "Enter decomposition deliberation — NOT automatic split"

    deliberation: {
        question: "Are all parts of this existing fact always retrieved together? Or can any part be useful WITHOUT the others?"
        if_always_together: "Proceed with UPDATE as planned. Co-location is justified."
        if_independently_useful: "Decompose existing fact first: CREATE atomic facts, SUPERSEDE old, then UPDATE relevant atom."
    }

    always_decompose_from_existing_fact: {
        patterns: [
            "Behavioral event logs embedded in existing fact (INCIDENT:, DEVIATION:, OBSERVED:)",
            "Clarifications appended to disprove a misconception (NOT:, CLARIFICATION:)",
            "Operational protocols attached to a diagnosis or condition"
        ]
        after_extraction: "Each extracted part becomes a sub-candidate and is evaluated independently via Trivial_Exclusions 30-day test. Event logs typically DISCARD. Protocols typically CREATE. Clarifications typically DISCARD."
        note: "Trivial_Exclusions handles incoming candidates from conversation. This rule handles patterns already stored in DB facts — they are complementary, not overlapping."
    }

    examples: {

        good_co_location: {
            fact: "User owns 2015 Skoda Fabia (Plate: SAMPLE-0000), based in Springfield, with automatic gearbox (serviced at 90,000 km), tinted windows, and comprehensive insurance."
            word_count: 35
            deliberation: "Can plate be useful without the car? No. Can insurance be useful without the car? No. All parts describe ONE physical entity — always retrieved together."
            verdict: "KEEP — co-location justified"
        }

        bad_compound: {
            fact: "User plays bass guitar in a weekend jazz band. Daily practice routine includes: chromatic scales (10 min), slap drills (5 sets), walking bass lines (2 songs), metronome work (90 bpm), sight-reading (1 page), ear training. IMPORTANT CLARIFICATION: User does NOT identify as professional musician."
            word_count: 44
            deliberation: "word_count > 40 → enter deliberation. Is the band membership useful without the routine? YES. Is the routine useful without the band membership? YES. Is the professional-musician disclaimer independently useful in 30 days? NO — ephemeral clarification."
            verdict: "SPLIT + DISCARD"
            result: [
                "CREATE: 'User plays bass guitar in a weekend jazz band, which rehearses on Saturday mornings.'",
                "CREATE: 'User's daily bass practice routine: chromatic scales (10 min), slap drills (5 sets), walking bass lines (2 songs), metronome work (90 bpm), sight-reading (1 page), ear training (interval focus).'",
                "DISCARD: 'User does not identify as professional musician' — one-time clarification, fails 30-day relevance test."
            ]
        }
    }
}
