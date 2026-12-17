/* The Cabinet's Inbox tab (VOICE_NOTES_RFC §9.8): the owner's voice notes as one plain list, newest first, behind the
   facts PIN gate the Memory tab uses (one unlock serves both; the gate, `factsFetch`, `forgetFacts` are in
   cabinet-memory.js). One request (GET /api/user/inbox) gives `{boxes: [...], notes: [...]}`; the server leaves out a discarded or
   expired note, so the page filters nothing. A note shows the type's own `lines` as given, in order, as escaped text (the page never reads a field out of
   them), then its status (new, being processed, handed to the bot, failed). A failed note has one control, Retry (POST /api/user/inbox/<id>/retry; a 409 says the note moved, so the list
   is read again).
   Above the notes, one row per box (a registered type) that has something to say: its run as the server derives it
   (`run.state`: queued, running with "N of M" and a native <progress> when the type reports its progress, interrupted)
   or else its last run's result (`last_result`; `last_run_at` when there is none). One "Process now" shows while a box
   that is neither queued nor running has a new note: POST /api/user/inbox/process {type} for each such box, the button
   saying "Processing…" until the POSTs answer; then the list is read again and the server's state takes over.
   One poll timer, `_inboxPollTimer`: while a box is queued or running, the Inbox is the active section, the tab is
   unlocked and the page is visible, the list is read again every `ownerInboxReloadMs` and the page re-renders only when
   it changed. It is cleared before every set, in `navigate()` and when the PIN gate shows. A box whose
   `last_result.finished_at` moved on since the page last read it toasts its result once (the first read after entering
   the tab only takes note of it).
   Each box row ends with a link to that box's row in Settings → Inbox (`openBoxSettings`, cabinet-inbox-settings.js).
   Loaded after cabinet-memory.js; the plain scripts share one global scope.
   The indentation is the old inline script's, kept on purpose: the text tests find functions by it. */
      let ownerInboxNotes = [],
        ownerInboxBoxes = [],
        ownerInboxLoaded = false,
        ownerInboxFailed = false,
        ownerInboxBusy = false,
        ownerInboxProcessing = false,
        ownerInboxSnapshot = null,
        ownerInboxSeen = null,          // box -> the `last_result.finished_at` the page last saw (null: none read yet)
        ownerInboxReloadMs = 4000;
      let _inboxPollTimer = null;

      // The tab opens through the same gate as Memory.
      async function enterInbox() {
        ownerInboxSeen = null;
        await loadFactsPin();
        if (_activeSection !== "inbox") return;
        if (factsPin.has_pin && !factsPin.unlocked) { showFactsGate(); return; }
        hideFactsGate();
        loadOwnerInbox();
      }

      function ownerInboxLocked() {
        return factsPin.has_pin && !factsPin.unlocked;
      }

      // `poll`: a read by the run poll, which re-renders only when the list changed (the poll must not twitch the UI).
      async function loadOwnerInbox(poll) {
        ownerInboxFailed = false;
        let changed = true;
        try {
          const res = await factsFetch(`${API}/api/user/inbox`, { credentials: "include" });
          if (res.ok) {
            const data = await res.json();
            const snapshot = JSON.stringify(data);
            changed = snapshot !== ownerInboxSnapshot;
            ownerInboxSnapshot = snapshot;
            ownerInboxNotes = data.notes || [];
            ownerInboxBoxes = data.boxes || [];
            ownerInboxLoaded = true;
            ownerInboxToastResults();
          } else if (res.status !== 403) {
            ownerInboxFailed = true;
          }
        } catch {
          ownerInboxFailed = true;
        }
        if (ownerInboxLocked()) { stopInboxPoll(); return; }
        if (!poll || changed || ownerInboxFailed) renderOwnerInbox();
        scheduleInboxPoll();
      }

      // ---- the run poll -----------------------------------------------------------------------------------------

      function ownerInboxRunning(b) {
        return !!b.run && (b.run.state === "queued" || b.run.state === "running");
      }

      function stopInboxPoll() {
        if (_inboxPollTimer) clearTimeout(_inboxPollTimer);
        _inboxPollTimer = null;
      }

      function scheduleInboxPoll() {
        stopInboxPoll();
        if (_activeSection !== "inbox" || ownerInboxLocked() || document.visibilityState !== "visible") return;
        if (!ownerInboxBoxes.some(ownerInboxRunning)) return;
        _inboxPollTimer = setTimeout(() => {
          _inboxPollTimer = null;
          loadOwnerInbox(true);
        }, ownerInboxReloadMs);
      }

      // A hidden page does not poll; back in view it reads the list at once if a run was going.
      document.addEventListener("visibilitychange", () => {
        if (document.visibilityState !== "visible") { stopInboxPoll(); return; }
        if (_activeSection === "inbox" && !ownerInboxLocked() && ownerInboxBoxes.some(ownerInboxRunning)) loadOwnerInbox(true);
      });

      // A run that ended since the last read says its result once.
      function ownerInboxToastResults() {
        const seen = {};
        for (const b of ownerInboxBoxes) {
          const at = b.last_result ? b.last_result.finished_at : null;
          seen[b.box] = at;
          const before = ownerInboxSeen ? ownerInboxSeen[b.box] : undefined;
          if (ownerInboxSeen && at && (!before || Date.parse(at) > Date.parse(before))) {
            showToast(`${ownerInboxBoxName(b.box)}: ${ownerInboxResultText(b.last_result)}`, "success");
          }
        }
        ownerInboxSeen = seen;
      }

      // ---- what the page says ------------------------------------------------------------------------------------

      function ownerInboxWhen(iso) {
        return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
      }

      // A time of day in the browser's zone (the owner's local time), 24-hour.
      function ownerInboxAt(iso) {
        return new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
      }

      // A box's name in the UI language; its id when the page has no name for it.
      function ownerInboxBoxName(box) {
        const key = "inbox.box." + box;
        const name = t(key);
        return name === key ? box : name;
      }

      function ownerInboxResultText(r) {
        const parts = [t("inbox.run.handed").replace("{n}", r.handed)];
        if (r.not_read) parts.push(t("inbox.run.not_read").replace("{n}", r.not_read));
        if (r.left) parts.push(t("inbox.run.left").replace("{n}", r.left));
        return parts.join(", ");
      }

      // The status line: its word, and when it matters (the next run, or when it was handed over).
      function ownerInboxStatusText(e) {
        const word = t("inbox.status." + e.status);
        if (e.status === "handed") return `${word} · ${ownerInboxWhen(e.status_at)}`;
        if (e.status !== "new") return word;
        if (e.next_run_at) return `${word} · ${t("inbox.processed_at").replace("{time}", ownerInboxAt(e.next_run_at))}`;
        return e.schedule === "on_demand" ? `${word} · ${t("inbox.on_demand")}` : word;
      }

      // The inbox is a mailbox: each type renders its own `lines`, shown as given, in order, escaped; the page reads no field out of them.
      function ownerInboxNoteHtml(e) {
        const lines = (e.lines || []).map((line) => `<p>${escapeHtml(line)}</p>`).join("");
        const retry = e.status === "failed"
          ? `<div class="c-btns"><button type="button" class="c-btn c-sec" data-item="${escapeHtml(e.item_id)}" onclick="ownerInboxRetry(this.dataset.item)">${escapeHtml(t("inbox.retry"))}</button></div>`
          : "";
        return `<div class="c-oi-item c-oi-${escapeHtml(e.status)}" data-item="${escapeHtml(e.item_id)}">
          <div class="c-oi-lines">${lines}</div>
          <div class="c-hint c-oi-status">${escapeHtml(ownerInboxStatusText(e))}</div>
          ${retry}
        </div>`;
      }

      // A box row says something when a run is asked for, going or cut off, when a run ever finished, or when the box has a note.
      function ownerInboxBoxShown(b) {
        const state = b.run ? b.run.state : "idle";
        return state !== "idle" || !!b.last_result || !!b.last_run_at || ownerInboxNotes.some((e) => e.type_id === b.box);
      }

      function ownerInboxRunChip(label) {
        return `<span class="c-chip c-chip-run"><span class="c-dot"></span>${escapeHtml(label)}</span>`;
      }

      // A box's run: queued, running ("N of M" with a bar when its type counts), interrupted; else its last result.
      function ownerInboxBoxHtml(b) {
        const run = b.run || { state: "idle" };
        const subs = [];
        let chip = "", bar = "";
        if (run.state === "queued") {
          subs.push(`${t("inbox.run.queued")} · ${t("inbox.run.close_ok")}`);
          chip = ownerInboxRunChip(t("inbox.run.queued_chip"));
        } else if (run.state === "running") {
          const counted = Number.isInteger(run.total) && run.total > 0 && Number.isInteger(run.done);
          subs.push(counted
            ? t("inbox.run.running_count").replace("{done}", run.done).replace("{total}", run.total)
            : t("inbox.run.running"));
          const started = run.started_at ? `${t("inbox.run.started").replace("{time}", ownerInboxAt(run.started_at))} · ` : "";
          subs.push(started + t("inbox.run.close_ok"));
          if (counted) bar = `<progress class="c-progress" max="${run.total}" value="${Math.min(run.done, run.total)}"></progress>`;
          chip = ownerInboxRunChip(t("inbox.run.running_chip"));
        } else if (run.state === "interrupted") {
          subs.push(t("inbox.run.interrupted"));
          chip = `<span class="c-chip c-chip-warn">${escapeHtml(t("inbox.run.interrupted_chip"))}</span>`;
        }
        if (!ownerInboxRunning(b)) {
          if (b.last_result) {
            subs.push(t("inbox.run.last").replace("{when}", ownerInboxWhen(b.last_result.finished_at))
              .replace("{result}", ownerInboxResultText(b.last_result)));
          } else if (b.last_run_at) {
            subs.push(t("inbox.run.last_at").replace("{when}", ownerInboxWhen(b.last_run_at)));
          }
        }
        return `<div class="c-row c-oi-box" data-box="${escapeHtml(b.box)}"><div class="c-row-head">
          <span class="c-set-title">${escapeHtml(ownerInboxBoxName(b.box))}</span>
          ${subs.map((s) => `<span class="c-row-sub">${escapeHtml(s)}</span>`).join("")}${bar}
          <span class="c-set-links"><button type="button" class="c-lnk" data-box="${escapeHtml(b.box)}" onclick="openBoxSettings(this.dataset.box)">${escapeHtml(t("settings.boxes_link"))}</button></span>
        </div>${chip}</div>`;
      }

      function ownerInboxBoxesHtml() {
        const shown = ownerInboxBoxes.filter(ownerInboxBoxShown);
        return shown.length ? `<div class="c-group c-oi-boxes">${shown.map(ownerInboxBoxHtml).join("")}</div>` : "";
      }

      // The boxes with a new note that no run is asked for or going in: what "Process now" would start.
      function ownerInboxReadyTypes() {
        const going = new Set(ownerInboxBoxes.filter(ownerInboxRunning).map((b) => b.box));
        return [...new Set(ownerInboxNotes.filter((e) => e.status === "new" && !going.has(e.type_id)).map((e) => e.type_id))];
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
        const boxes = ownerInboxBoxesHtml();
        if (!ownerInboxNotes.length) {
          body.innerHTML = boxes + `<p class="c-hint">${escapeHtml(t("inbox.empty"))}</p>`;
          return;
        }
        const process = ownerInboxProcessing || ownerInboxReadyTypes().length ? ownerInboxProcessHtml() : "";
        body.innerHTML = boxes + process + `<div class="c-group">${ownerInboxNotes.map(ownerInboxNoteHtml).join("")}</div>`;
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

      // "Process now": one run per box with a new note and no run asked for or going (normally one); the button says
      // "Processing…" while the POSTs are on, then the list is read again: the server shows the run queued.
      async function ownerInboxProcessAll() {
        if (ownerInboxBusy) return;
        ownerInboxBusy = true;
        ownerInboxProcessing = true;
        renderOwnerInbox();
        for (const type of ownerInboxReadyTypes()) {
          try {
            const res = await factsFetch(`${API}/api/user/inbox/process`, {
              method: "POST",
              credentials: "include",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ type }),
            });
            if (res.ok) {
              if ((await res.json()).status !== "started") showToast(t("inbox.process_nothing"), "success");
            } else if (res.status !== 403) {
              showToast(t("inbox.process_failed"), "error");
            }
          } catch {
            showToast(t("inbox.process_failed"), "error");
          }
        }
        ownerInboxBusy = false;
        ownerInboxProcessing = false;
        if (!ownerInboxLocked()) await loadOwnerInbox();
      }
