<!-- human-doc
about:
  src/agents/doc_generator_agent.py
  src/agents/doc_planner_agent.py
  src/agents/html_page_generator_agent.py
  src/agents/pdf_generator_agent.py
  src/ports/docx_runner_port.py
  src/ports/puppeteer_runner_port.py
  src/ports/image_search_port.py
  src/adapters/unsplash_adapter.py
  src/adapters/sandbox_client/sandbox_docx_runner.py
  src/adapters/sandbox_client/sandbox_puppeteer_runner.py
  src/services/document_delivery_service.py
  src/domain/docx_script_prelude.py
  src/handlers/agent_worker_handler.py
  docx_generator/
  pdf_generator/
-->
# Document generation

## What it is for

This block turns a chat request into a finished document, in three forms: a Word file, a PDF, and a single-page web
page. The model writes the document's **source**: a script for the Word file, an HTML document for the PDF and the page.
Code then renders it, and the result goes back to the channel the request came from.

All three run in the background. The orchestrator delegates, the owner is not kept waiting, and the file or link arrives
later.

- **Word file.** Two agents, so each model call has one job. The planner decides what the document contains and writes a
  structured layout. The generator decides how to build it, writing a script that is run in the sandbox and repaired in a
  loop against real execution errors.
- **PDF.** One model call writes a complete styled HTML document; the sandbox renders it to PDF. The owner gets both.
- **Web page.** One model call, no renderer. The owner gets a link. If a photo search is available, picture placeholders
  the model wrote are replaced with real photographs and credited.

What it is not: it renders nothing itself, since rendering is done in the sandbox; it owns neither file storage nor links,
which belong to [file storage](../file_storage/README.md); and it writes no memory.

## How it fits

- The orchestrator, [Smart](../smart_orchestrator/README.md) or Quick, delegates with a plain request, and may attach a
  source file by [reference](../file_conversion/README.md). The source arrives as converted text only.
- Generation is [background work](../background_work/README.md): a task per request, with a deadline longer than the
  agent's own timeout.
- Scripts and pages written by a model are untrusted. Rendering happens in the
  [untrusted-content sandbox](../untrusted_content_sandbox/README.md), which has no network and a reduced environment.
- Results are stored privately and reached only by a capability link. Storage and link rules belong to
  [file storage](../file_storage/README.md); sending belongs to
  [delivery and notifications](../delivery_and_notifications/README.md).
- Other blocks use it as their last step: [deep research](../deep_research/README.md) turns its report into a page this
  way, and the [daily email review](../daily_email_review/README.md) is delivered as a page with its own storage class.

## How it works

1. **Dispatch.** The orchestrator's delegation is queued as a task; the orchestrator gets an acknowledgement at once. A
   date stamp is prepended to the delegated request.
2. **File prefetch.** The worker reads any attached source file into text first, and hands the agent either the text or a
   note saying why it could not be read.
3. **Word file.** The planner makes one call and passes the raw layout to the generator as a second background task,
   returning at once. It never parses its own output, so formatting noise is the generator's problem, by design. The
   generator puts the layout in its prompt and loops: write a script, run it in the sandbox, and if it fails, read the
   error and try again. A broken script is the model's to fix. A lost or missing sandbox is not: that fails the task
   immediately, instead of burning turns on an outage. The first successful file is uploaded to the chat.
4. **PDF.** One call writes the HTML; the sandbox renders it. A render failure fails the task, with no repair loop.
5. **Web page.** One call writes the document, after first stating a short design brief. Anything before the document's
   opening is dropped. Photo placeholders are resolved best-effort; if the photo service is down, the page still ships.
6. **Delivery.** Each result is stored privately, given a capability link, optionally shortened, and announced. An item
   that fails is skipped so the others still go. A failed generation sends the owner a failure notice.

## Principles and what must never break

- **The model writes the source; code renders it where it can steal nothing.** A script written by a model runs with
  network, process and file access blocked.
- **No retry of a whole generation.** A transient error is already absorbed per call, by the providers' own retries and
  the cross-provider failover. So an error that reaches the task has survived both, and rerunning would repeat a long,
  paid generation and delay the failure notice.
- **A systemic render failure is not repair material.** The model is only shown errors it can fix.
- **The layout reaches the generator without the date stamp.** The stamp is added to every delegated request, and left on
  it would break the layout's parsing, silently, for every Word file.
- **Without the render service, Word and PDF degrade but pages still work.** The failure is logged loudly once; the
  absence of the service is a configuration state, not a crash.
- **The delivered file is private.** Reachability is the capability link only, and pages are marked not to be indexed by
  search engines by the storage layer, not by the prompt.
- **The photo service is best-effort.** A failed lookup leaves the placeholder as written; the page always ships.
- **A silent delivery failure is possible.** Upload errors are logged and swallowed, and only an agent failure produces a
  notice. This is a known weak spot.
- **Slack direct messages need a placeholder post before a file upload,** because the stored destination is a user
  identifier that posting accepts and uploading does not.
- **Deadlines must nest.** The task's deadline stays above the agent's timeout, and the agents' own timeouts are
  configured in one place.

## Decisions behind it

- [Document delivery RFC](../../10_rfcs/DOCUMENT_DELIVERY_RFC.md) and [delivery items RFC](../../10_rfcs/DELIVERY_ITEMS_RFC.md).
- [Sandbox render service](../../04_solution_strategy/decisions/sandbox_render_service.md) and
  [worker identity and the Word sandbox](../../04_solution_strategy/decisions/worker_oidc_and_docx_sandbox.md).
- [Private file storage with token redirect](../../04_solution_strategy/decisions/private_file_storage_token_redirect.md).
- [Page generator default provider](../../04_solution_strategy/decisions/html_page_grok_default.md),
  [fallback context wiring](../../04_solution_strategy/decisions/html_page_fallback_context_wiring.md) and
  [subject-grounded design](../../04_solution_strategy/decisions/html_page_subject_grounded_design.md).

## Where to start reading

1. `src/agents/doc_planner_agent.py` and `src/agents/doc_generator_agent.py`: the two halves of a Word file.
2. `src/agents/pdf_generator_agent.py`: the PDF path.
3. `src/agents/html_page_generator_agent.py`: the page path and its photo placeholders.
4. `src/handlers/agent_worker_handler.py`: how a result is stored, linked and sent.
5. `src/adapters/sandbox_client/sandbox_docx_runner.py`: how a script is run and its errors classified.
6. `src/domain/docx_script_prelude.py`: what a model's script is not allowed to do.
