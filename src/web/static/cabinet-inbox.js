/* The Cabinet's Inbox tab (VOICE_NOTES_RFC §9.8): every item waiting for the owner's decision, of every registered type,
   behind the facts PIN gate the Memory tab uses (one unlock serves both; the gate, `factsFetch`, `forgetFacts` are in
   cabinet-memory.js). One request (GET /api/user/inbox) gives the items not processed yet (one group per type, with the
   type's next scheduled run), the open items and the items decided in the last 30 days (never a discarded one: the
   server leaves it out); the type filter is the page's.
   A waiting group has one "Process now" button: POST /api/user/inbox/process {type} queues the run `$inbox` starts, so the
   button shows "Processing…" and the list is read again `ownerInboxReloadMs` later (the run is asynchronous).
   Each open item shows its type's own lines (plain text, escaped) and its controls in the server's order (Accept, Discard, Retry on a failed item); a decision is POST /api/user/inbox/<id>/decide with the
   revision the page showed, so a press on an item that moved meanwhile is answered 409 and the list is read again.
   Loaded after cabinet-memory.js; the plain scripts share one global scope.
   The indentation is the old inline script's, kept on purpose: the text tests find functions by it. */
      let ownerInboxData = { waiting: [], open: [], decided: [] },
        ownerInboxType = "all",
        ownerInboxLoaded = false,
        ownerInboxFailed = false,
        ownerInboxBusy = false,
        ownerInboxProcessing = null,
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
            ownerInboxData = { waiting: data.waiting || [], open: data.open || [], decided: data.decided || [] };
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

      // A label by key; a name the page has no word for (a type or an option added later) shows as it is.
      function ownerInboxWord(prefix, name) {
        const key = prefix + name;
        return t(key) === key ? name : t(key);
      }

      function ownerInboxTypes() {
        return [...new Set(ownerInboxData.waiting.concat(ownerInboxData.open, ownerInboxData.decided).map((e) => e.type_id))];
      }

      function ownerInboxFilterHtml() {
        const types = ownerInboxTypes();
        if (types.length < 2) return "";
        const options = [["all", t("inbox.all_types")]]
          .concat(types.map((id) => [id, ownerInboxWord("inbox.type.", id)]))
          .map(([id, label]) => `<option value="${escapeHtml(id)}"${id === ownerInboxType ? " selected" : ""}>${escapeHtml(label)}</option>`)
          .join("");
        return `<div class="c-oi-filter"><select id="owner-inbox-filter" class="c-input" aria-label="${escapeHtml(t("inbox.filter"))}" onchange="ownerInboxFilter(this.value)">${options}</select></div>`;
      }

      function ownerInboxLinesHtml(lines) {
        return (lines || [])
          .map((line, i) => (i === 0 ? `<blockquote>${escapeHtml(line)}</blockquote>` : `<p>${escapeHtml(line)}</p>`))
          .join("");
      }

      function ownerInboxButtonsHtml(e) {
        return (e.controls || [])
          .map((option, i) => `<button type="button" class="c-btn ${i === 0 ? "c-pri" : "c-sec"}" data-item="${escapeHtml(e.item_id)}" data-revision="${escapeHtml(String(e.revision))}" data-option="${escapeHtml(option)}" onclick="ownerInboxDecide(this.dataset.item, Number(this.dataset.revision), this.dataset.option)">${escapeHtml(ownerInboxWord("inbox.option.", option))}</button>`)
          .join("");
      }

      function ownerInboxOpenHtml(e) {
        const state = e.state === "proposed" ? "" : ` · ${escapeHtml(ownerInboxWord("inbox.state.", e.state))}`;
        const failed = e.state === "failed" ? `<p class="c-hint">${escapeHtml(t("inbox.state.failed"))}</p>` : "";
        return `<div class="c-oi-item" data-item="${escapeHtml(e.item_id)}">
          <div class="c-oi-meta"><span class="c-oi-type">${escapeHtml(ownerInboxWord("inbox.type.", e.type_id))}</span> · ${escapeHtml(ownerInboxWhen(e.occurred_at))}${state}</div>
          <div class="c-oi-lines">${ownerInboxLinesHtml(e.lines)}</div>
          ${failed}
          <div class="c-btns">${ownerInboxButtonsHtml(e)}</div>
        </div>`;
      }

      // One type's items not processed yet: a row per item (type, arrival, the type's next run) and one button for the type.
      function ownerInboxWaitingHtml(g) {
        const type = escapeHtml(ownerInboxWord("inbox.type.", g.type_id));
        const when = g.next_run_at ? ` · ${escapeHtml(t("inbox.processed_at").replace("{time}", ownerInboxAt(g.next_run_at)))}` : "";
        const rows = (g.items || [])
          .map((i) => `<div class="c-oi-meta"><span class="c-oi-type">${type}</span> · ${escapeHtml(ownerInboxWhen(i.occurred_at))}${when}</div>`)
          .join("");
        const busy = ownerInboxProcessing === g.type_id;
        const label = busy ? t("inbox.processing") : t("inbox.process_now");
        return `<div class="c-oi-item c-oi-waiting" data-type="${escapeHtml(g.type_id)}">
          ${rows}
          <div class="c-btns"><button type="button" class="c-btn c-sec" data-type="${escapeHtml(g.type_id)}"${busy ? " disabled" : ""} onclick="ownerInboxProcess(this.dataset.type)">${escapeHtml(label)}</button></div>
        </div>`;
      }

      function ownerInboxDecidedHtml(e) {
        const by = e.decision_surface ? ` · ${escapeHtml(ownerInboxWord("inbox.by.", e.decision_surface))}` : "";
        return `<div class="c-oi-item c-oi-decided">
          <div class="c-oi-meta"><span class="c-oi-type">${escapeHtml(ownerInboxWord("inbox.type.", e.type_id))}</span> · ${escapeHtml(ownerInboxWhen(e.occurred_at))}</div>
          <div class="c-oi-lines">${ownerInboxLinesHtml(e.lines)}</div>
          <div class="c-hint">${escapeHtml(ownerInboxWord("inbox.outcome.", e.state))}${by} · ${escapeHtml(ownerInboxWhen(e.state_at))}</div>
        </div>`;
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
        const shown = (e) => ownerInboxType === "all" || e.type_id === ownerInboxType;
        const waiting = ownerInboxData.waiting.filter(shown);
        const open = ownerInboxData.open.filter(shown);
        const decided = ownerInboxData.decided.filter(shown);
        const openHtml = open.length
          ? `<div class="c-group">${open.map(ownerInboxOpenHtml).join("")}</div>`
          : `<p class="c-hint">${escapeHtml(t("inbox.empty"))}</p>`;
        const waitingHtml = waiting.length
          ? `<h2 class="c-step c-oi-heading">${escapeHtml(t("inbox.waiting"))}</h2><div class="c-group">${waiting.map(ownerInboxWaitingHtml).join("")}</div>`
          : "";
        const decidedHtml = decided.length
          ? `<h2 class="c-step c-oi-heading">${escapeHtml(t("inbox.decided"))}</h2><div class="c-group">${decided.map(ownerInboxDecidedHtml).join("")}</div>`
          : "";
        body.innerHTML = ownerInboxFilterHtml() + waitingHtml + openHtml + decidedHtml;
      }

      function ownerInboxFilter(type) {
        ownerInboxType = type;
        renderOwnerInbox();
      }

      // One press: Discard asks first; any answer reads the list again (a 409 says the item moved, so the list is the truth).
      async function ownerInboxDecide(itemId, revision, option) {
        if (ownerInboxBusy) return;
        if (option === "discard" && !confirm(t("inbox.discard_confirm"))) return;
        ownerInboxBusy = true;
        try {
          const res = await factsFetch(`${API}/api/user/inbox/${encodeURIComponent(itemId)}/decide`, {
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ revision, option }),
          });
          if (res.status === 409) showToast(t("inbox.stale"), "error");
          else if (!res.ok && res.status !== 403) showToast(t("inbox.error"), "error");
        } catch {
          showToast(t("inbox.error"), "error");
        }
        ownerInboxBusy = false;
        if (!ownerInboxLocked()) await loadOwnerInbox();
      }

      // "Process now" on a type: the button says "Processing…" while the run is queued and until the list is read again.
      async function ownerInboxProcess(typeId) {
        if (ownerInboxBusy) return;
        ownerInboxBusy = true;
        ownerInboxProcessing = typeId;
        renderOwnerInbox();
        let started = false;
        try {
          const res = await factsFetch(`${API}/api/user/inbox/process`, {
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ type: typeId }),
          });
          if (res.ok) {
            started = (await res.json()).status === "started";
            if (!started) showToast(t("inbox.process_nothing"), "success");
          } else if (res.status !== 403) {
            showToast(t("inbox.process_failed"), "error");
          }
        } catch {
          showToast(t("inbox.process_failed"), "error");
        }
        if (started) await new Promise((r) => setTimeout(r, ownerInboxReloadMs));
        ownerInboxBusy = false;
        ownerInboxProcessing = null;
        if (!ownerInboxLocked()) await loadOwnerInbox();
      }
