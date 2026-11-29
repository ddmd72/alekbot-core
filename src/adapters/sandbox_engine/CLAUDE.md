# adapters/sandbox_engine — rules and traps

The engine runs untrusted bytes in a child process; this folder holds nothing worth stealing, and its rules keep it so.

- **The child's workdir belongs to the attacker.** Read its output only through a validated descriptor: open the workdir once
  (`O_DIRECTORY | O_NOFOLLOW`), open each file relative to it (`O_NOFOLLOW | O_NONBLOCK`), `fstat` it, require a regular
  file, take sizes from that `fstat`. Never open anything inside the workdir by path (`docx_render_engine.py`, copied, not
  imported, in `html_render_engine.py`: an engine module imports no other module's privates).
- **No engine text leaves except a script's own failure.** Only `render.docx` returns the model's script error, capped
  (`ERROR_TEXT_CAP_BYTES`); every other failure is a status and a fixed detail.
- **Node and Chromium run under `RLIMIT_DATA`, never `RLIMIT_AS`** (`DOCX_MEMORY_MODE`, `BROWSER_MEMORY_MODE` = `"data"`): they
  reserve address space they never commit and do not start under `RLIMIT_AS`.
- **There is no egress, so an op that fetches a URL breaks the lockdown.** Render input travels in the request; a new operation
  must not need the network.
- **A bare 5xx without the outcome header is a lost instance, not a verdict on the input** (`sandbox_client/sandbox_http_client.py`
  retries it once, then reports `sandbox_lost`): never charge it to the file.
