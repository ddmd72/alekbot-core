<!-- human-doc
about: none
-->

# 08 Concepts

A concept is an idea that more than one building block relies on. Each page below tells one such idea: what it is,
why the system holds to it, and what must never break. The blocks that carry it out are in the
[building blocks](../05_building_blocks/README.md); the words used are in the [glossary](../13_glossary/README.md).

- **[The memory model](memory_model.md)**: facts as lines of versions, history over deletion, one writer per account,
  only the owner's words become memory, and the two kinds of memory.
- **[Trust and untrusted content](trust_and_untrusted_content.md)**: outside text is data, who may speak as the system,
  links as capabilities, claimed identities, fresh proof, and failing closed.
- **[Multi-tenancy](multi_tenancy.md)**: the account as the tenant, owners and members, account and person on every
  request, and the one access list checked at every door.
- **[Configuration levels](configuration_levels.md)**: person, account, system, built-in default; why levels store
  only differences.
- **[Files by reference](files_by_reference.md)**: references instead of bytes in history, uploads the model opens only
  when it chooses, and one way to open any file.
- **[The source of truth stays at the provider](local_first_index.md)**: tasks, drives and mail keep their content
  where the owner works; the system keeps a thin index it can rebuild.
- **[Providers and tiers](providers_and_tiers.md)**: agents ask for a tier, complexity picks it, failover and
  rotation, why memory work has no fallback, and cost through stable cached prefixes.
- **[Prompts as data](prompts_as_data.md)**: instructions stored as fragments shaped like code, explained before they
  rule, with personality kept apart from function.
- **[Search by meaning and agreement](multi_vector_rrf_search.md)**: several representations, ranks over scores, and
  keeping a near-duplicate rather than losing a detail.

Reference for engineers, not a concept page: [Firestore collections](DATABASE_SCHEMA.md), every collection, its
document id and the rules all collections share.
