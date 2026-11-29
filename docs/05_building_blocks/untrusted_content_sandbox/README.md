<!-- human-doc
about:
  sandbox_main.py
  src/adapters/sandbox_engine/
  src/adapters/sandbox_client/
  src/composition/sandbox_*.py
  src/domain/sandbox_*.py
  src/web/sandbox_*.py
  src/web/worker_oidc_verifier.py
  scripts/infrastructure/sandbox_spike/
-->
# The Untrusted-Content Sandbox

## What it is for

The system constantly handles bytes it did not write: a file on a user's drive, an email attachment, a recording, a
script or a page that a model wrote. Any of these can be hostile. A bug in a document parser, a video decoder, the
script runtime or the headless browser could let an attacker run code.

The sandbox makes sure that when this happens, the attacker lands in a place that has nothing worth taking. All work on
foreign bytes runs in separate services that hold no secret, hold no cloud permissions and cannot reach the network.
The main service and the drive indexer, which do hold every user's credentials and index, never touch those bytes.

This is a statement of intent backed by tests and deploy checks for the pieces the repository controls. The cloud
permissions and network settings themselves are cloud state, kept by the owner.

What it is not. It decides nothing. It returns parsed text, rendered documents or windows of media, and the caller
treats every byte of the answer as untrusted, exactly as before. It stores nothing and knows no user.

## How it fits

There are two services built from one program:

- The **light** one parses documents and decodes media. It is called by the main service and by the drive indexer.
- The **render** one runs the scripts and pages that a model wrote, to produce Word documents and PDFs. Only the main
  service calls it.

Callers prove who they are with a signed identity token from Google. Each service accepts only the callers listed for
its family, and each caller group may use only its own kinds of work.

Who uses it, and why:

- [File conversion](../file_conversion/README.md) sends documents to be parsed.
- The [drive indexer](../drive_indexing/README.md) parses files and decodes recordings through it.
- [Document generation](../document_generation/README.md) renders Word and PDF output in it.
- Before an email attachment is saved to the drive or sent on, it is checked here for macros.

The boundary exists because the dangerous code, the parsers and runtimes, is also the code least under our control and
most exposed to attackers. Putting it behind a narrow wire means its bugs cannot become ours.

## How it works

**One request, one fresh child.** The process that accepts requests never touches untrusted bytes. For each request it
starts a new child process under an unprivileged user, with strict limits on memory, processor time, file size and
number of processes, set before the real work loads. The child writes its result into its own working directory. That
directory belongs to the attacker, so the server reads the result only through carefully validated handles and copies
it out before streaming it back.

**A closed wire.** A request is the raw body plus one small header; the answer is a body plus a header that states the
outcome. Both envelopes accept only known fields. No user id, account id, file name or path ever reaches the sandbox:
only a random request id, limits and the kind of work. The service could not leak whose file it holds even if it
wanted to.

**Recycling.** After a request that handled payload bytes, the instance is retired and the platform starts a new one.
The render service always does this. The light service does it when anything looked abnormal, and keeps a clean
instance warm otherwise. A process that survived the child's death is hunted down and the instance ends.

**Recordings travel through a tunnel.** A recording is never sent as one big upload, as a link or with a credential.
The caller opens one two-way stream and plays the part of the file server for it. The sandbox asks for ranges of
bytes, the caller answers from the drive, and the drive's address and bearer token never leave the caller. The
caller closes the stream first and keeps its own count of what was asked, because a compromised sandbox is the threat.

**Failures are classified by the caller.** Misconfiguration, a busy or recycling instance, a lost instance and a real
verdict on the input are different things. Only a real verdict is held against the file.

## Principles and what must never break

- **Nothing to steal.** No secret, no role, no outbound network. Render input travels in the request, and the browser
  refuses to load anything except inline content. A change that makes an operation fetch an address breaks the
  network lockdown.
- **An outage is never the file's fault.** A sandbox that is down, busy or misconfigured ends as "unavailable", the
  file is not charged an attempt and the next round retries it. A bare server error without the sandbox's own outcome
  header means a lost instance, never a verdict.
- **No engine text leaves, except one thing.** A parser's or a browser's error output can quote the document or an
  attacker's address, so callers get fixed codes. The one exception is the error of a model-written Word script, so
  the model can repair it. Because a script can forge messages, callers never treat that text as proof of anything.
- **The working directory belongs to the attacker.** Never read it by path. Links, pipes, devices and files with
  extra names are refused.
- **Isolation is proven by tests, not trusted.** Tests check that the sandbox modules import no document or image
  library, that no server or engine code opens an outbound connection, that the entry point reaches no agent, service
  or database code, and that the image contains only an allowed list of paths. Deploy tests refuse secrets or public
  access on a sandbox step.
- **Zero permissions means zero.** To cut a caller off, remove its permission to invoke the service. Never empty the
  list of allowed callers: on the platform an empty list refuses the new version, and the old one would keep serving.
- **Memory limits are shaped for the runtimes.** The script runtime and the browser reserve address space they never
  use, so their limit counts only data memory. The instance's own memory is then the real wall, and each instance
  serves one request.
- **A new kind of work is usable only after the service that serves it is live.** The attachment check fails closed
  when it gets no answer.
- **Accepted leftovers are written down.** A grandchild process that leaves its group can outlive a kill; recycling
  bounds it to one instance. The owner accepted this and the decision records say so.

## Decisions behind it

- The wider idea: [trust and untrusted content](../../08_concepts/trust_and_untrusted_content.md).
- [The sandbox design, with the owner's rulings](../../10_rfcs/UNTRUSTED_CONTENT_SANDBOX_RFC.md).
- [The render service: skeleton, limits and the live failures behind them](../../04_solution_strategy/decisions/sandbox_render_service.md).
- [The media tunnel: why a reverse stream](../../04_solution_strategy/decisions/sandbox_media_tunnel.md).
- [Parser isolation: the leftover risk this block closed](../../04_solution_strategy/decisions/drive_parser_sandbox_resource_isolation.md).
- [The identity-token check the gate reuses](../../04_solution_strategy/decisions/worker_oidc_and_docx_sandbox.md).
- [Macro check of email attachments](../../04_solution_strategy/decisions/email_send_macro_check_in_sandbox.md).
- [One identity per runtime](../../04_solution_strategy/decisions/runtime_service_accounts.md), which is what lets each
  caller group be told apart.

## Where to start reading

- `sandbox_main.py` (the two processes and what refuses to start)
- `src/web/sandbox_app.py` (one call, from the gate to the recycle)
- `src/adapters/sandbox_engine/child_launcher.py` (what a child is and is not allowed)
- `src/domain/sandbox_contract.py` (the closed envelopes and limit ceilings)
- `src/adapters/sandbox_client/sandbox_http_client.py` (how callers classify every failure)
- `src/web/sandbox_tunnel_app.py` (the media tunnel)
