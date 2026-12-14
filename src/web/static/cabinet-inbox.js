/* The Cabinet's Inbox tab (VOICE_NOTES_RFC §9.8): the owner's voice notes as one plain list, newest first, behind the
   facts PIN gate the Memory tab uses (one unlock serves both; the gate, `factsFetch`, `forgetFacts` are in
   cabinet-memory.js). One request (GET /api/user/inbox) gives `{notes: [...]}`; the server leaves out a discarded or
   expired note, so the page filters nothing. A note shows its recording time, length, status (new, being processed,
   handed to the bot, failed), the transcript and where its verbatim file lives; the type's own `lines` are plain text,
   escaped. A failed note has one control, Retry (POST /api/user/inbox/<id>/retry; a 409 says the note moved, so the list
   is read again). One "Process now" button shows while any note is new: POST /api/user/inbox/process {type} for each type
   with a new note queues the run `$inbox` starts, so the button shows "Processing…" and the list is read again
   `ownerInboxReloadMs` later (the run is asynchronous).
   Loaded after cabinet-memory.js; the plain scripts share one global scope.
   The indentation is the old inline script's, kept on purpose: the text tests find functions by it. */
      let ownerInboxNotes = [],
        ownerInboxLoaded = false,
        ownerInboxFailed = false,
        ownerInboxBusy = false,
        ownerInboxProcessing = false,
        ownerInboxReloadMs = 4000;

      // The tab opens through the same gate as Memory.
      async function enterInbox() {
        await loadFactsPin();
        if (_activeSection !== "inbox") return;
        if (factsPin.has_pin && !factsPin.unlocked) { showFactsGate(); return; }
        hideFactsGate();
        loadOwnerInbox();
      }

      function ownerInboxLocked() {
        return factsPin.has_pin && !factsPin.unlocked;
      }

      async function loadOwnerInbox() {
        ownerInboxFailed = false;
        try {
          const res = await factsFetch(`${API}/api/user/inbox`, { credentials: "include" });
          if (res.ok) {
            const data = await res.json();
            ownerInboxNotes = data.notes || [];
            ownerInboxLoaded = true;
          } else if (res.status !== 403) {
            ownerInboxFailed = true;
          }
        } catch {
          ownerInboxFailed = true;
        }
        if (!ownerInboxLocked()) renderOwnerInbox();
      }

      function ownerInboxWhen(iso) {
        return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
      }

      // A time of day in the browser's zone (the owner's local time), 24-hour.
      function ownerInboxAt(iso) {
        return new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
      }

      // The voice-note type's lines are: local time, "<n> s", "(cut short)", the transcript, "workspace:<path>"; the
      // last four are each present or not, so they are told apart by their shape, never by position.
      function ownerInboxParts(lines) {
        const parts = { time: (lines || [])[0] || "", length: "", cut: false, file: "", text: [] };
        (lines || []).slice(1).forEach((line) => {
          if (/^\d+ s$/.test(line)) parts.length = line;
          else if (line === "(cut short)") parts.cut = true;
          else if (line.startsWith("workspace:")) parts.file = line.slice("workspace:".length);
          else parts.text.push(line);
        });
        return parts;
      }

      // The status line: its word, and when it matters (the next run, or when it was handed over).
      function ownerInboxStatusText(e) {
        const word = t("inbox.status." + e.status);
        if (e.status === "handed") return `${word} · ${ownerInboxWhen(e.status_at)}`;
        if (e.status !== "new") return word;
        if (e.next_run_at) return `${word} · ${t("inbox.processed_at").replace("{time}", ownerInboxAt(e.next_run_at))}`;
        return e.schedule === "on_demand" ? `${word} · ${t("inbox.on_demand")}` : word;
      }

      function ownerInboxNoteHtml(e) {
        const p = ownerInboxParts(e.lines);
        const meta = [p.time, p.length, p.cut ? t("inbox.cut_short") : ""].filter(Boolean).map(escapeHtml).join(" · ");
        const text = p.text.length ? `<div class="c-oi-lines"><blockquote>${p.text.map(escapeHtml).join("<br>")}</blockquote></div>` : "";
        const file = p.file ? `<p class="c-hint">${escapeHtml(t("inbox.file").replace("{path}", p.file))}</p>` : "";
        const retry = e.status === "failed"
          ? `<div class="c-btns"><button type="button" class="c-btn c-sec" data-item="${escapeHtml(e.item_id)}" onclick="ownerInboxRetry(this.dataset.item)">${escapeHtml(t("inbox.retry"))}</button></div>`
          : "";
        return `<div class="c-oi-item c-oi-${escapeHtml(e.status)}" data-item="${escapeHtml(e.item_id)}">
          <div class="c-oi-meta"><span class="c-oi-type">${meta}</span></div>
          <div class="c-hint c-oi-status">${escapeHtml(ownerInboxStatusText(e))}</div>
          ${text}
          ${file}
          ${retry}
        </div>`;
      }

      function ownerInboxProcessHtml() {
        const label = ownerInboxProcessing ? t("inbox.processing") : t("inbox.process_now");
        return `<div class="c-btns c-oi-process"><button type="button" class="c-btn c-sec"${ownerInboxProcessing ? " disabled" : ""} onclick="ownerInboxProcessAll()">${escapeHtml(label)}</button></div>`;
      }

      function renderOwnerInbox() {
        const body = document.getElementById("owner-inbox-body");
        if (ownerInboxLocked()) {
          body.innerHTML = "";
          return;
        }
        if (ownerInboxFailed && !ownerInboxLoaded) {
          body.innerHTML = `<p class="c-hint">${escapeHtml(t("inbox.load_failed"))}</p>`;
          return;
        }
        if (!ownerInboxNotes.length) {
          body.innerHTML = `<p class="c-hint">${escapeHtml(t("inbox.empty"))}</p>`;
          return;
        }
        const anyNew = ownerInboxNotes.some((e) => e.status === "new");
        body.innerHTML = (anyNew ? ownerInboxProcessHtml() : "") + `<div class="c-group">${ownerInboxNotes.map(ownerInboxNoteHtml).join("")}</div>`;
      }

      // Retry: any answer reads the list again (a 409 says the note moved, so the list is the truth).
      async function ownerInboxRetry(itemId) {
        if (ownerInboxBusy) return;
        ownerInboxBusy = true;
        try {
          const res = await factsFetch(`${API}/api/user/inbox/${encodeURIComponent(itemId)}/retry`, {
            method: "POST",
            credentials: "include",
          });
          if (res.status === 409) showToast(t("inbox.stale"), "error");
          else if (!res.ok && res.status !== 403) showToast(t("inbox.retry_error"), "error");
        } catch {
          showToast(t("inbox.retry_error"), "error");
        }
        ownerInboxBusy = false;
        if (!ownerInboxLocked()) await loadOwnerInbox();
      }

      // "Process now": one run per type that has a new note (normally one); the button says "Processing…" while the runs
      // are queued and until the list is read again.
      async function ownerInboxProcessAll() {
        if (ownerInboxBusy) return;
        ownerInboxBusy = true;
        ownerInboxProcessing = true;
        renderOwnerInbox();
        const types = [...new Set(ownerInboxNotes.filter((e) => e.status === "new").map((e) => e.type_id))];
        let started = false;
        for (const type of types) {
          try {
            const res = await factsFetch(`${API}/api/user/inbox/process`, {
              method: "POST",
              credentials: "include",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ type }),
            });
            if (res.ok) {
              if ((await res.json()).status === "started") started = true;
              else showToast(t("inbox.process_nothing"), "success");
            } else if (res.status !== 403) {
              showToast(t("inbox.process_failed"), "error");
            }
          } catch {
            showToast(t("inbox.process_failed"), "error");
          }
        }
        if (started) await new Promise((r) => setTimeout(r, ownerInboxReloadMs));
        ownerInboxBusy = false;
        ownerInboxProcessing = false;
        if (!ownerInboxLocked()) await loadOwnerInbox();
      }
