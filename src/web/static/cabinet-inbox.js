/* The Cabinet's Inbox tab (VOICE_NOTES_RFC §9.8): what arrived from outside the chat, behind the facts PIN gate the
   Memory tab uses (one unlock serves both; the gate, `factsFetch`, `forgetFacts` are in cabinet-memory.js). One request
   (GET /api/user/inbox) gives `{boxes: [...], notes: [...]}`; the server leaves out a discarded or expired item, so the
   page filters nothing out of what it may show. An item is drawn from its structured `card` (title, text lines, files,
   sender, a voice note's length) and its `read_note`; the page parses no text, and every value is escaped.

   The page, top to bottom:
   - One row per box that has something to say (a registered type, in the server's order; a box never used has none):
     its run as the server derives it (`run.state`: queued, running with "N of M" and a native <progress> when the
     type reports its progress, interrupted), else its new items or "all processed", its schedule (in the words of its
     Settings row, from GET /api/user/inbox/schedules, read on entering or unlocking the tab; unread: a new item's
     next run's time), and its last run's result (`last_result`; `last_run_at` when there is none). "Process now" on
     the row while the box has a new item and no run is queued or going: POST /api/user/inbox/process {type}, the
     button saying "Starting…" until the POST answers; then the list is read again and the server's state takes over.
     Under the row, the box's failed items.
   - "Records": a search over the items (client-side, NFD-folded, every word must be found in the title, the text, a
     file's name, the sender or the date: the day and the month's names in the UI language), a segmented control by
     box, and the items grouped by period in the browser's zone (today, yesterday, earlier this week, last week, earlier
     this month, then each month), the first non-empty period open, at most `OWNER_INBOX_PAGE` rows per period until
     "Show more".
   - An item is a row (title, when, the box, its files or the step it stopped at, a chip) that opens in place: a failed
     item's box with Retry (POST /api/user/inbox/<id>/retry; a 409 says it moved, so the list is read again), the read
     note when the secretary could not read all of it (no note, or an unknown one: no mark), its text, files, sender
     and status.
   - A press-only box (`press_only`: the lesson calls) goes on one item at a time, only on the owner's press: its row
     says how many are new and "only on your press", with no Process now, no last run and no Settings link. Its item
     is a call: the title the server wrote, or until then the page's own line (the box's item name, the time, the
     length); opened, the whole call (who spoke, in the UI language, and what was said; it scrolls as a voice note's
     text does) and, while it is new, "Send to project" (POST /api/user/inbox/<id>/send). The press shows that it
     started ("Sending…", the button disabled, so it cannot be pressed twice) and ends visibly: sent (a toast, the
     list read again: the row stays with its "sent" chip until its purge), or the button back with one line under it
     (busy, no project, not sent); a call that is gone says so in a toast and the list is read again.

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
        ownerInboxSnapshot = null,
        ownerInboxSeen = null,          // box -> the `last_result.finished_at` the page last saw (null: none read yet)
        ownerInboxSchedules = {},       // box -> its schedule as Settings → Inbox keeps it (read once per entry; {}: unknown)
        ownerInboxReloadMs = 4000;
      let _inboxPollTimer = null;
      const OWNER_INBOX_PAGE = 10;      // rows shown per opened period, and per "Show more"
      // What the owner chose on the page: the search, the box filter, the opened item (`top:<id>` or `list:<id>`), the
      // opened periods (null: the first non-empty one), the rows shown per period, the presses in flight.
      const ownerInboxView = { q: "", box: "all", open: null, periods: null, shown: {}, starting: {}, retrying: {},
        sending: {}, sendError: {} };
      const OWNER_INBOX_CHEV = '<svg class="c-chev" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 6 15 12 9 18"/></svg>';

      // The tab opens through the same gate as Memory.
      async function enterInbox() {
        ownerInboxSeen = null;
        await loadFactsPin();
        if (_activeSection !== "inbox") return;
        if (factsPin.has_pin && !factsPin.unlocked) { showFactsGate(); return; }
        hideFactsGate();
        openOwnerInbox();
      }

      // The tab's reads once it is open and unlocked: the list, then the boxes' schedules. Entering the tab and an
      // unlock on it (`unlockFacts`, cabinet-memory.js) both call it.
      function openOwnerInbox() {
        loadOwnerInbox();
        loadInboxSchedules();
      }

      // The boxes' schedules (GET /api/user/inbox/schedules, a settings read without the PIN), for each box row's
      // schedule in the words of its Settings row (`boxScheduleShort`, cabinet-inbox-settings.js). A failed read leaves
      // the rows with the next run's time of a new item instead.
      async function loadInboxSchedules() {
        try {
          const res = await authFetch(`${API}/api/user/inbox/schedules`, { credentials: "include" });
          if (!res.ok) return;
          const boxes = (await res.json()).boxes || [];
          ownerInboxSchedules = Object.fromEntries(boxes.map((b) => [b.box, b]));
        } catch {
          return;
        }
        if (_activeSection === "inbox" && ownerInboxLoaded && !ownerInboxLocked()) renderOwnerInbox();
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

      // ---- words and times ---------------------------------------------------------------------------------------

      function ownerInboxLocale() {
        return _currentLang || undefined;
      }

      // The page's clock; the periods count from it.
      function ownerInboxNow() {
        return new Date();
      }

      function ownerInboxWhen(iso) {
        return new Date(iso).toLocaleString(ownerInboxLocale(), { dateStyle: "medium", timeStyle: "short" });
      }

      // A time of day in the browser's zone (the owner's local time), 24-hour.
      function ownerInboxAt(iso) {
        return new Date(iso).toLocaleTimeString(ownerInboxLocale(), { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
      }

      function ownerInboxDay(iso) {
        return new Date(iso).toLocaleDateString(ownerInboxLocale(), { day: "numeric", month: "short" });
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

      function ownerInboxRunChip(label) {
        return `<span class="c-chip c-chip-run"><span class="c-dot"></span>${escapeHtml(label)}</span>`;
      }

      // A box's new items; a press-only box's items being titled count too (they show as new and can be sent).
      function ownerInboxNewCount(box) {
        const pressOnly = ownerInboxPressOnly(box);
        return ownerInboxNotes.filter((e) => e.type_id === box
          && (e.status === "new" || (pressOnly && e.status === "processing"))).length;
      }

      // The box's schedule in its Settings row's words; "" when the schedules were not read.
      function ownerInboxScheduleText(box) {
        const schedule = ownerInboxSchedules[box];
        return schedule && typeof boxScheduleShort === "function" ? boxScheduleShort(schedule) : "";
      }

      // When a new item of the box is processed: its next run's time, or "when you ask" on no clock.
      function ownerInboxWhenNew(box) {
        const e = ownerInboxNotes.find((x) => x.type_id === box && x.status === "new");
        if (!e) return "";
        if (e.next_run_at) return t("inbox.processed_at").replace("{time}", ownerInboxAt(e.next_run_at));
        return e.schedule === "on_demand" ? t("inbox.on_demand") : "";
      }

      // ---- a box's row: its run (chip, status line, bar), its new items, its last result, Process now ----------------

      // Whether the item's box goes on only on the owner's press (the server's `press_only` of its box).
      function ownerInboxPressOnly(typeId) {
        return ownerInboxBoxes.some((b) => b.box === typeId && b.press_only);
      }

      // A press-only box's row: its new items and "only on your press"; nothing to start, nothing to set.
      function ownerInboxPressOnlyBoxHtml(b) {
        const n = ownerInboxNewCount(b.box);
        const sub = `${n ? t("inbox.new_count").replace("{n}", n) : t("inbox.all_done")} · ${t("inbox.press_only")}`;
        return `<div class="c-row c-oi-box" data-box="${escapeHtml(b.box)}"><div class="c-row-head">
          <span class="c-set-title">${escapeHtml(ownerInboxBoxName(b.box))}</span>
          <span class="c-row-sub">${escapeHtml(sub)}</span>
        </div></div>`;
      }

      function ownerInboxBoxHtml(b) {
        if (b.press_only) return ownerInboxPressOnlyBoxHtml(b);
        const run = b.run || { state: "idle" };
        const n = ownerInboxNewCount(b.box);
        const subs = [];
        let right = "", bar = "";
        if (run.state === "queued") {
          subs.push(`${t("inbox.run.queued")} · ${t("inbox.run.close_ok")}`);
          right = ownerInboxRunChip(t("inbox.run.queued_chip"));
        } else if (run.state === "running") {
          const counted = Number.isInteger(run.total) && run.total > 0 && Number.isInteger(run.done);
          subs.push(counted
            ? t("inbox.run.running_count").replace("{done}", run.done).replace("{total}", run.total)
            : t("inbox.run.running"));
          const started = run.started_at ? `${t("inbox.run.started").replace("{time}", ownerInboxAt(run.started_at))} · ` : "";
          subs.push(started + t("inbox.run.close_ok"));
          if (counted) bar = `<progress class="c-progress" max="${run.total}" value="${Math.min(run.done, run.total)}"></progress>`;
          right = ownerInboxRunChip(t("inbox.run.running_chip"));
        } else {
          if (run.state === "interrupted") {
            subs.push(t("inbox.run.interrupted"));
            right = `<span class="c-chip c-chip-warn">${escapeHtml(t("inbox.run.interrupted_chip"))}</span>`;
          }
          const when = ownerInboxScheduleText(b.box) || (n ? ownerInboxWhenNew(b.box) : "");
          subs.push((n ? t("inbox.new_count").replace("{n}", n) : t("inbox.all_done")) + (when ? ` · ${when}` : ""));
          if (b.last_result) {
            subs.push(t("inbox.run.last").replace("{when}", ownerInboxWhen(b.last_result.finished_at))
              .replace("{result}", ownerInboxResultText(b.last_result)));
          } else if (b.last_run_at) {
            subs.push(t("inbox.run.last_at").replace("{when}", ownerInboxWhen(b.last_run_at)));
          }
          if (ownerInboxView.starting[b.box]) {
            right += `<button type="button" class="c-btn c-pri" disabled>${escapeHtml(t("inbox.starting"))}</button>`;
          } else if (n) {
            right += `<button type="button" class="c-btn c-pri" data-box="${escapeHtml(b.box)}" onclick="ownerInboxProcessNow(this.dataset.box)">${escapeHtml(t("inbox.process_now"))}</button>`;
          }
        }
        return `<div class="c-row c-oi-box" data-box="${escapeHtml(b.box)}"><div class="c-row-head">
          <span class="c-set-title">${escapeHtml(ownerInboxBoxName(b.box))}</span>
          ${subs.map((s) => `<span class="c-row-sub">${escapeHtml(s)}</span>`).join("")}${bar}
          <span class="c-set-links"><button type="button" class="c-lnk" data-box="${escapeHtml(b.box)}" onclick="openBoxSettings(this.dataset.box)">${escapeHtml(t("settings.boxes_link"))}</button></span>
        </div>${right}</div>`;
      }

      // A box row says something when a run is asked for, going or cut off, when a run ever finished, or when the box
      // has an item; a box never used has no row.
      function ownerInboxBoxShown(b) {
        const state = b.run ? b.run.state : "idle";
        return state !== "idle" || !!b.last_result || !!b.last_run_at || ownerInboxNotes.some((e) => e.type_id === b.box);
      }

      function ownerInboxTopHtml() {
        const shown = ownerInboxBoxes.filter(ownerInboxBoxShown);
        if (!shown.length) return "";
        const rows = shown.map((b) => ownerInboxBoxHtml(b) + ownerInboxNotes
          .filter((e) => e.type_id === b.box && e.status === "failed")
          .map((e) => ownerInboxItemHtml(e, "top", {})).join(""));
        return `<div class="c-group">${rows.join("")}</div>`;
      }

      // ---- an item: its row, and opened in place its body --------------------------------------------------------

      // A call's length in whole minutes (at least 1), in the UI language; "" without one.
      function ownerInboxMinutes(card) {
        if (!card || typeof card.duration_s !== "number") return "";
        const n = Math.max(1, Math.round(card.duration_s / 60));
        try {
          return new Intl.NumberFormat(ownerInboxLocale(), { style: "unit", unit: "minute", unitDisplay: "short" }).format(n);
        } catch {
          return String(n);
        }
      }

      // The title the server sent; for a call with none yet, the page's own line: "Lesson call · 09:32 · 6 min".
      function ownerInboxTitle(e) {
        if (e.card && e.card.title) return e.card.title;
        if (e.type_id === "lesson_call") {
          return [t("inbox.lesson_call.title"), ownerInboxAt(e.occurred_at), ownerInboxMinutes(e.card)]
            .filter(Boolean).join(" · ");
        }
        return ownerInboxBoxName(e.type_id);
      }

      function ownerInboxChip(e) {
        if (e.status === "new") return `<span class="c-chip c-chip-off">${escapeHtml(t("inbox.chip.new"))}</span>`;
        if (e.status === "processing") {
          // A press-only item is sendable while it is prepared (its title is being written): it shows as new.
          if (ownerInboxPressOnly(e.type_id)) return `<span class="c-chip c-chip-off">${escapeHtml(t("inbox.chip.new"))}</span>`;
          return ownerInboxRunChip(t("inbox.chip.processing"));
        }
        if (e.status === "failed") return `<span class="c-chip c-chip-bad">${escapeHtml(t("inbox.chip.failed"))}</span>`;
        if (e.read_note) return `<span class="c-chip c-chip-warn">${escapeHtml(t("inbox.chip.not_read"))}</span>`;
        if (ownerInboxPressOnly(e.type_id)) return `<span class="c-chip c-chip-ok">${escapeHtml(t("inbox.chip.sent"))}</span>`;
        return `<span class="c-chip c-chip-ok">${escapeHtml(t("inbox.chip.handed"))}</span>`;
      }

      // ctx: `time` shows the time of day only (a day's period), `box` names the box (no box filter).
      function ownerInboxItemHtml(e, place, ctx) {
        const key = `${place}:${e.item_id}`;
        const open = ownerInboxView.open === key;
        const files = (e.card && e.card.files) || [];
        const sub = [ctx.time ? ownerInboxAt(e.occurred_at) : `${ownerInboxDay(e.occurred_at)}, ${ownerInboxAt(e.occurred_at)}`];
        if (ctx.box) sub.push(ownerInboxBoxName(e.type_id));
        if (e.card && e.card.course) sub.push(e.card.course);
        if (e.status === "failed") sub.push(t("inbox.failed_step").replace("{step}", e.failed_step || ""));
        else if (files.length) sub.push(t("inbox.files").replace("{n}", files.length));
        else if (e.card && e.card.lines && e.card.lines.length && ownerInboxMinutes(e.card)) sub.push(ownerInboxMinutes(e.card));
        const match = ownerInboxMatchNote(e);
        if (match) sub.push(match);
        const row = `<button type="button" class="c-row${open ? " open" : ""}" aria-expanded="${open}" data-open="${escapeHtml(key)}" onclick="ownerInboxToggle(this.dataset.open)">
          <span class="c-row-head"><span class="c-set-title">${escapeHtml(ownerInboxTitle(e))}</span><span class="c-row-sub">${escapeHtml(sub.join(" · "))}</span></span>
          ${ownerInboxChip(e)}${OWNER_INBOX_CHEV}</button>`;
        return open ? row + ownerInboxBodyHtml(e) : row;
      }

      function ownerInboxReadNoteText(code) {
        const key = "inbox.read_note." + code;
        return t(key) === key ? t("inbox.read_note.other") : t(key);
      }

      function ownerInboxSize(bytes) {
        if (!Number.isInteger(bytes)) return "";
        const mb = bytes >= 1048576;
        try {
          return new Intl.NumberFormat(ownerInboxLocale(), { style: "unit", unit: mb ? "megabyte" : "kilobyte",
            maximumFractionDigits: mb ? 1 : 0 }).format(mb ? bytes / 1048576 : Math.max(1, Math.round(bytes / 1024)));
        } catch {
          return "";
        }
      }

      function ownerInboxSeconds(s) {
        try {
          return new Intl.NumberFormat(ownerInboxLocale(), { style: "unit", unit: "second", unitDisplay: "short",
            maximumFractionDigits: 1 }).format(s);
        } catch {
          return String(s);
        }
      }

      function ownerInboxSenderText(card) {
        if (card.sender_kind === "key") {
          return card.sender ? t("inbox.sent_by_key").replace("{name}", card.sender) : t("inbox.sent_by_key_gone");
        }
        if (card.sender) return t("inbox.sent_by_app").replace("{name}", card.sender);
        return t("inbox.recorded");
      }

      function ownerInboxStatusText(e) {
        const pressOnly = ownerInboxPressOnly(e.type_id);
        if (e.status === "handed") {
          return t(pressOnly ? "inbox.sent_at" : "inbox.handed_at").replace("{when}", ownerInboxWhen(e.status_at));
        }
        if (pressOnly && (e.status === "new" || e.status === "processing")) {
          return `${t("inbox.status.new")} · ${t("inbox.press_only")}`;
        }
        if (e.status === "processing") return t("inbox.preparing");
        if (e.status !== "new") return "";
        const word = t("inbox.status.new");
        if (e.next_run_at) return `${word} · ${t("inbox.processed_at").replace("{time}", ownerInboxAt(e.next_run_at))}`;
        return e.schedule === "on_demand" ? `${word} · ${t("inbox.on_demand")}` : word;
      }

      function ownerInboxBodyHtml(e) {
        const card = e.card;
        let html = '<div class="c-row-body">';
        if (e.status === "failed") {
          const retrying = ownerInboxView.retrying[e.item_id];
          const button = retrying
            ? `<button type="button" class="c-btn c-sec" disabled>${escapeHtml(t("inbox.retrying"))}</button>`
            : `<button type="button" class="c-btn c-sec" data-item="${escapeHtml(e.item_id)}" onclick="ownerInboxRetry(this.dataset.item)">${escapeHtml(t("inbox.retry"))}</button>`;
          html += `<div class="c-box c-box-danger"><span class="c-box-title">${escapeHtml(t("inbox.status.failed"))}</span>
            <p class="c-hint">${escapeHtml(t("inbox.failed_hint").replace("{step}", e.failed_step || ""))}</p>
            <div class="c-btns">${button}</div></div>`;
        }
        if (e.read_note) {
          html += `<div class="c-box"><span class="c-box-title">${escapeHtml(t("inbox.read_note.title"))}</span>
            <p class="c-hint">${escapeHtml(ownerInboxReadNoteText(e.read_note))}</p></div>`;
        }
        if (card && card.text && card.text.length) {
          html += `<div class="c-oi-lines">${card.text.map((line) => `<p>${escapeHtml(line)}</p>`).join("")}</div>`;
        }
        // A call's lines: who spoke (named in the UI language, never a language) and what was said, in order.
        if (card && card.lines && card.lines.length) {
          html += `<div class="c-oi-lines">${card.lines.map((line) => {
            const who = t(line.who === "lelik" ? "lelik.name" : "inbox.speaker.owner");
            return `<p><strong>${escapeHtml(who)}:</strong> ${escapeHtml(line.text)}</p>`;
          }).join("")}</div>`;
        }
        if (ownerInboxPressOnly(e.type_id) && (e.status === "new" || e.status === "processing")) {
          html += ownerInboxSendHtml(e);
        }
        if (card && card.files && card.files.length) {
          html += `<div class="c-stack">${card.files.map((f) => {
            const about = [String(f.kind || "").toUpperCase(), ownerInboxSize(f.size)].filter(Boolean).join(" · ");
            return `<div class="c-mini"><div class="c-mini-main"><div class="c-mini-t">${escapeHtml(f.name || t("inbox.attachment"))}</div><div class="c-mini-s">${escapeHtml(about)}</div></div></div>`;
          }).join("")}</div>`;
        }
        if (card && card.lines && card.lines.length) {
          // A call: its length and when it was, no sender line (the owner's own call with Lelik).
          html += `<p class="c-hint">${escapeHtml([ownerInboxMinutes(card), ownerInboxWhen(e.occurred_at)].filter(Boolean).join(" · "))}</p>`;
        } else if (card) {
          const voice = [];
          if (typeof card.duration_s === "number") voice.push(ownerInboxSeconds(card.duration_s));
          if (card.cut_short) voice.push(t("inbox.cut_short"));
          if (voice.length) html += `<p class="c-hint">${escapeHtml(voice.join(" · "))}</p>`;
          // The voice note's file in the workspace, where the secretary filed its words.
          if (card.file) html += `<p class="c-hint c-mono">${escapeHtml(card.file)}</p>`;
          html += `<p class="c-hint">${escapeHtml(`${ownerInboxSenderText(card)} · ${ownerInboxWhen(e.occurred_at)}`)}</p>`;
        }
        const status = ownerInboxStatusText(e);
        if (status) html += `<p class="c-hint">${escapeHtml(status)}</p>`;
        return html + "</div>";
      }

      // "Send to project" under an open new call: "Sending…" and disabled while the press is on, then back with one
      // line under it when the press did not get through.
      function ownerInboxSendHtml(e) {
        const sending = ownerInboxView.sending[e.item_id];
        const button = sending
          ? `<button type="button" class="c-btn c-pri" disabled>${escapeHtml(t("inbox.sending"))}</button>`
          : `<button type="button" class="c-btn c-pri" data-item="${escapeHtml(e.item_id)}" onclick="ownerInboxSend(this.dataset.item)">${escapeHtml(t("inbox.send"))}</button>`;
        const error = !sending && ownerInboxView.sendError[e.item_id];
        return `<div class="c-btns">${button}</div>${error ? `<p class="c-msg c-msg-err" role="alert">${escapeHtml(t(error))}</p>` : ""}`;
      }

      // ---- search: every word in the title, the text, a file's name, the sender or the date ----------------------

      function ownerInboxFold(s) {
        return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
      }

      function ownerInboxTerms() {
        return ownerInboxFold(ownerInboxView.q).split(/\s+/).filter(Boolean);
      }

      // The date as words: the day, the month's name (standalone and in a date) and its short name, in the UI language.
      function ownerInboxDateWords(iso) {
        const d = new Date(iso), lang = ownerInboxLocale();
        const words = [String(d.getDate())];
        try {
          words.push(new Intl.DateTimeFormat(lang, { month: "long" }).format(d));
          words.push(new Intl.DateTimeFormat(lang, { month: "short" }).format(d));
          const inDate = new Intl.DateTimeFormat(lang, { day: "numeric", month: "long" }).formatToParts(d)
            .find((p) => p.type === "month");
          if (inDate) words.push(inDate.value);
        } catch { /* the day alone */ }
        return words.join(" ");
      }

      function ownerInboxHay(e) {
        const card = e.card || {};
        return ownerInboxFold([ownerInboxTitle(e), ...(card.text || []), ...(card.lines || []).map((l) => l.text),
          ...(card.files || []).map((f) => f.name), card.sender, ownerInboxDateWords(e.occurred_at)].join("\n"));
      }

      function ownerInboxMatches(e) {
        const terms = ownerInboxTerms();
        if (!terms.length) return true;
        const hay = ownerInboxHay(e);
        return terms.every((w) => hay.includes(w));
      }

      // Where a search found an item when its title does not hold every word: a file's name, or the text.
      function ownerInboxMatchNote(e) {
        const card = e.card || {};
        const rest = ownerInboxTerms().filter((w) => !ownerInboxFold(card.title).includes(w));
        if (!rest.length) return "";
        const file = (card.files || []).find((f) => rest.some((w) => ownerInboxFold(f.name).includes(w)));
        if (file) return t("inbox.in_file").replace("{name}", file.name);
        const lines = [...(card.text || []), ...(card.lines || []).map((l) => l.text)];
        if (lines.some((line) => rest.some((w) => ownerInboxFold(line).includes(w)))) return t("inbox.in_text");
        return "";
      }

      // ---- periods, in the browser's zone ------------------------------------------------------------------------

      function ownerInboxFixedPeriods() {
        const today = ownerInboxNow();
        today.setHours(0, 0, 0, 0);
        const yday = new Date(today); yday.setDate(yday.getDate() - 1);
        const week = new Date(today); week.setDate(week.getDate() - ((week.getDay() + 6) % 7));     // Monday
        const lastWeek = new Date(week); lastWeek.setDate(lastWeek.getDate() - 7);
        const month = new Date(today); month.setDate(1);
        return [
          { id: "today", label: t("inbox.period.today"), from: today.getTime(), time: true },
          { id: "yesterday", label: t("inbox.period.yesterday"), from: yday.getTime(), time: true },
          { id: "week", label: t("inbox.period.week"), from: week.getTime() },
          { id: "last_week", label: t("inbox.period.last_week"), from: lastWeek.getTime() },
          { id: "month", label: t("inbox.period.month"), from: month.getTime() },
        ];
      }

      function ownerInboxMonthLabel(d) {
        const opts = d.getFullYear() === ownerInboxNow().getFullYear() ? { month: "long" } : { month: "long", year: "numeric" };
        let label;
        try { label = new Intl.DateTimeFormat(ownerInboxLocale(), opts).format(d); } catch { label = `${d.getMonth() + 1}/${d.getFullYear()}`; }
        return label.charAt(0).toUpperCase() + label.slice(1);
      }

      // The items in their periods, newest first; only the periods that hold any.
      function ownerInboxGroups(items) {
        const fixed = ownerInboxFixedPeriods();
        const groups = new Map();
        for (const e of items) {
          const at = Date.parse(e.occurred_at);
          let period = fixed.find((p) => at >= p.from);
          if (!period) {
            const d = new Date(at);
            const id = `m${d.getFullYear()}-${d.getMonth() + 1}`;
            period = groups.has(id) ? groups.get(id).period : { id, label: ownerInboxMonthLabel(d) };
          }
          if (!groups.has(period.id)) groups.set(period.id, { period, items: [] });
          groups.get(period.id).items.push(e);
        }
        const order = fixed.map((p) => p.id);
        return [...groups.values()].sort((a, b) => {
          const i = order.indexOf(a.period.id), j = order.indexOf(b.period.id);
          if (i >= 0 || j >= 0) return (i < 0 ? order.length : i) - (j < 0 ? order.length : j);
          return Date.parse(b.items[0].occurred_at) - Date.parse(a.items[0].occurred_at);
        });
      }

      // ---- the records: search, the box filter, the periods ------------------------------------------------------

      function ownerInboxFilterHtml() {
        const options = [["all", t("inbox.filter_all")], ...ownerInboxBoxes.map((b) => [b.box, ownerInboxBoxName(b.box)])];
        return `<div class="c-mem-bar"><div class="c-seg" role="group" aria-label="${escapeHtml(t("inbox.filter_label"))}">${options.map(([id, label]) => {
          const on = ownerInboxView.box === id;
          return `<button type="button"${on ? ' class="on"' : ""} aria-pressed="${on}" data-box="${escapeHtml(id)}" onclick="ownerInboxFilter(this.dataset.box)">${escapeHtml(label)}</button>`;
        }).join("")}</div></div>`;
      }

      function ownerInboxRecordsHtml() {
        const items = ownerInboxNotes
          .filter((e) => ownerInboxView.box === "all" || e.type_id === ownerInboxView.box)
          .filter(ownerInboxMatches)
          .sort((a, b) => Date.parse(b.occurred_at) - Date.parse(a.occurred_at));
        let html = ownerInboxFilterHtml();
        if (!items.length) {
          const empty = ownerInboxNotes.length ? t("inbox.nothing_found") : t("inbox.empty");
          return html + `<div class="c-group"><div class="c-row"><p class="c-hint">${escapeHtml(empty)}</p></div></div>`;
        }
        const groups = ownerInboxGroups(items);
        const open = ownerInboxView.periods || new Set([groups[0].period.id]);
        html += '<div class="c-group">';
        for (const g of groups) {
          const isOpen = open.has(g.period.id);
          const fresh = g.items.filter((e) => e.status === "new").length;
          const value = String(g.items.length) + (fresh ? ` · ${t("inbox.new_count").replace("{n}", fresh)}` : "");
          html += `<button type="button" class="c-row${isOpen ? " open" : ""}" aria-expanded="${isOpen}" data-period="${escapeHtml(g.period.id)}" onclick="ownerInboxTogglePeriod(this.dataset.period)">
            <span class="c-row-title">${escapeHtml(g.period.label)}</span><span class="c-row-value">${escapeHtml(value)}</span>${OWNER_INBOX_CHEV}</button>`;
          if (!isOpen) continue;
          const shown = ownerInboxView.shown[g.period.id] || OWNER_INBOX_PAGE;
          html += g.items.slice(0, shown)
            .map((e) => ownerInboxItemHtml(e, "list", { time: !!g.period.time, box: ownerInboxView.box === "all" })).join("");
          const rest = g.items.length - shown;
          if (rest > 0) {
            const more = t("inbox.more").replace("{n}", Math.min(OWNER_INBOX_PAGE, rest)).replace("{rest}", rest);
            html += `<div class="c-row"><div class="c-set-links"><button type="button" class="c-lnk" data-period="${escapeHtml(g.period.id)}" onclick="ownerInboxMore(this.dataset.period)">${escapeHtml(more)}</button></div></div>`;
          }
        }
        return html + "</div>";
      }

      // ---- the page ------------------------------------------------------------------------------------------------

      // The whole tab: the boxes, then the records' head (the search field) and the records. Typing in the search
      // re-renders the records alone (`renderOwnerInboxRecords`), so the field keeps its focus and caret.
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
        body.innerHTML = `${ownerInboxTopHtml()}
          <h2 class="c-glabel">${escapeHtml(t("inbox.records"))}</h2>
          <div class="c-mem-search"><input id="oi-q" type="search" class="c-input" autocomplete="off" enterkeyhint="search"
            placeholder="${escapeHtml(t("inbox.search_placeholder"))}" aria-label="${escapeHtml(t("inbox.search_label"))}"
            value="${escapeHtml(ownerInboxView.q)}" oninput="ownerInboxSearch(this.value)" /></div>
          <div id="oi-records"></div>`;
        renderOwnerInboxRecords();
      }

      function renderOwnerInboxRecords() {
        document.getElementById("oi-records").innerHTML = ownerInboxRecordsHtml();
      }

      function ownerInboxSearch(q) {
        ownerInboxView.q = q;
        ownerInboxView.periods = null;
        ownerInboxView.shown = {};
        if (ownerInboxView.open && ownerInboxView.open.startsWith("list:")) ownerInboxView.open = null;
        renderOwnerInboxRecords();
      }

      function ownerInboxFilter(box) {
        ownerInboxView.box = box;
        ownerInboxView.periods = null;
        ownerInboxView.shown = {};
        renderOwnerInbox();
      }

      function ownerInboxToggle(key) {
        ownerInboxView.open = ownerInboxView.open === key ? null : key;
        renderOwnerInbox();
      }

      function ownerInboxTogglePeriod(id) {
        if (!ownerInboxView.periods) {
          const items = ownerInboxNotes.filter((e) => ownerInboxView.box === "all" || e.type_id === ownerInboxView.box)
            .filter(ownerInboxMatches).sort((a, b) => Date.parse(b.occurred_at) - Date.parse(a.occurred_at));
          const groups = ownerInboxGroups(items);
          ownerInboxView.periods = new Set(groups.length ? [groups[0].period.id] : []);
        }
        if (ownerInboxView.periods.has(id)) ownerInboxView.periods.delete(id);
        else ownerInboxView.periods.add(id);
        renderOwnerInbox();
      }

      function ownerInboxMore(id) {
        ownerInboxView.shown[id] = (ownerInboxView.shown[id] || OWNER_INBOX_PAGE) + OWNER_INBOX_PAGE;
        renderOwnerInbox();
      }

      // ---- actions -------------------------------------------------------------------------------------------------

      // Retry, from the opened item's body: any answer reads the list again (a 409 says the item moved).
      async function ownerInboxRetry(itemId) {
        if (ownerInboxView.retrying[itemId]) return;
        ownerInboxView.retrying[itemId] = true;
        renderOwnerInbox();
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
        delete ownerInboxView.retrying[itemId];
        if (!ownerInboxLocked()) await loadOwnerInbox();
      }

      // "Send to project" on an open new call: one call per press. The answer decides what the owner sees: sent (or sent
      // before) is a toast and the list read again; busy, no project or not sent bring the button back with one line
      // under it; a call that is gone is a toast and the list read again. A 403 is the PIN gate's (factsFetch).
      const OWNER_INBOX_SEND_ERRORS = { busy: "inbox.send_busy", no_project: "inbox.send_no_project" };

      async function ownerInboxSend(itemId) {
        if (ownerInboxView.sending[itemId]) return;
        ownerInboxView.sending[itemId] = true;
        delete ownerInboxView.sendError[itemId];
        renderOwnerInbox();
        let reload = false;
        try {
          const res = await factsFetch(`${API}/api/user/inbox/${encodeURIComponent(itemId)}/send`, {
            method: "POST",
            credentials: "include",
          });
          const body = await res.json().catch(() => ({}));
          if (res.ok) {
            showToast(t(body.status === "already_sent" ? "inbox.already_sent" : "inbox.sent"), "success");
            reload = true;
          } else if (res.status === 404) {
            showToast(t("inbox.send_gone"), "error");
            reload = true;
          } else if (res.status !== 403 || !ownerInboxLocked()) {
            ownerInboxView.sendError[itemId] = OWNER_INBOX_SEND_ERRORS[body.error] || "inbox.send_failed";
          }
        } catch {
          ownerInboxView.sendError[itemId] = "inbox.send_failed";
        }
        delete ownerInboxView.sending[itemId];
        if (ownerInboxLocked()) return;
        if (reload) await loadOwnerInbox();
        else renderOwnerInbox();
      }

      // "Process now" on a box's row: one run of that box; the button says "Starting…" while the POST is on, then the
      // list is read again and the server shows the run queued.
      async function ownerInboxProcessNow(box) {
        if (ownerInboxView.starting[box]) return;
        ownerInboxView.starting[box] = true;
        renderOwnerInbox();
        try {
          const res = await factsFetch(`${API}/api/user/inbox/process`, {
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ type: box }),
          });
          if (res.ok) {
            if ((await res.json()).status !== "started") showToast(t("inbox.process_nothing"), "success");
          } else if (res.status !== 403) {
            showToast(t("inbox.process_failed"), "error");
          }
        } catch {
          showToast(t("inbox.process_failed"), "error");
        }
        delete ownerInboxView.starting[box];
        if (!ownerInboxLocked()) await loadOwnerInbox();
      }
