/* The Cabinet's Settings → Inbox group (VOICE_NOTES_RFC §9.5, §9.10): one collapsed row per box the server serves, its
   value the box's schedule and who puts records into it. Opened, a row shows "Schedule", a four-option segmented
   control with only the chosen option's own fields, every change saved at once (shown at once, then the server's
   answer, "Saved"; a refusal puts the previous state back), and "Connections": the apps and keys bound to the box, each
   with Revoke, and for a box that takes keys "New key", whose key is shown once. The voice-note box takes nothing
   through the intake door: its line is the iPhone capture key, with a link to the row where it is removed.
   Reads: GET /api/user/inbox/schedules (the boxes in registration order, with their names), GET
   /api/user/inbox/connections (the connections and the boxes a key may be minted for) and, with the voice-note box, the
   passkey list. Writes: PUT /api/user/inbox/schedules/<box>, DELETE /api/user/inbox/connections/<id>, POST
   /api/user/inbox/connections. Only the mint is behind the facts PIN (a session without the PIN must not make a
   lasting credential): a refused mint is announced by `factsFetch`'s toast and the form offers the PIN in a dialog,
   after which the mint runs again.
   The Inbox tab shows one link per box (`renderInboxBoxes`): Settings opens with that box's row open (`openBoxSettings`).
   Loaded after cabinet-settings.js and cabinet-inbox.js; the plain scripts share one global scope. Indented as the
   other scripts: the text tests find functions by it. */
      const BOX_VOICE = "voice_note";
      const BOX_HOW = ["daily", "interval", "immediate", "on_demand"];
      const BOX_MAX_TIMES = 4;
      const BOX_DAYS_MIN = 2;
      const BOX_DAYS_MAX = 30;
      const BOX_INTERVAL_DAYS = 3;   // what "Every N days" starts from when it is chosen
      const BOX_HALF_HOURS = Array.from({ length: 48 }, (_, i) => `${String(Math.floor(i / 2)).padStart(2, "0")}:${i % 2 ? "30" : "00"}`);
      const BOX_CHEV = '<svg class="c-chev" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 6 15 12 9 18"/></svg>';
      const BOX_X = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
      let _boxes = null;              // [{box, name, schedule, run_times, interval_days, quiet_hours}]; null: not read
      let _boxesDrawn = [];           // the box rows on the page now (their row ids, box-<type>)
      let _boxConnections = null;     // {connections, key_boxes} as the server answered; null: not read or failed
      let _boxCaptureKey = undefined; // the newest iPhone capture key's created_at; null: none; undefined: not read
      let _boxPendingRow = "";        // the row the Inbox tab's link opens once the rows are drawn
      const _boxRevoking = new Set();
      // The key form (open in one box's row), the mint under way, a mint refused for the PIN, and the key just minted:
      // shown once, until Done or until its row closes; it lives in this variable only.
      const _boxKey = { form: "", label: "", error: "", minting: false, locked: false, minted: null, copied: false };

      // The rows of the group, as openSettingsRow walks them.
      function boxSettingsRows() {
        return _boxesDrawn;
      }

      function boxOf(box) {
        return (_boxes || []).find((b) => b.box === box) || null;
      }

      async function fetchBoxSchedules() {
        try {
          const res = await authFetch(`${API}/api/user/inbox/schedules`, { credentials: "include" });
          if (res.status === 501) _boxes = [];   // no inbox in this deployment: no group
          else if (!res.ok) throw new Error();
          else _boxes = (await res.json()).boxes || [];
          return true;
        } catch {
          return false;
        }
      }

      async function loadBoxConnections() {
        try {
          const res = await authFetch(`${API}/api/user/inbox/connections`, { credentials: "include" });
          if (!res.ok) throw new Error();
          const body = await res.json();
          _boxConnections = { connections: body.connections || [], key_boxes: (body.key_boxes || []).map((k) => k.box) };
        } catch {
          _boxConnections = null;
        }
      }

      async function loadBoxCaptureKey() {
        try {
          const added = ((await fetchPasskeys()).passkeys || []).filter((p) => p.kind === "capture_key")
            .map((p) => p.created_at).sort();
          _boxCaptureKey = added.length ? added[added.length - 1] : null;
        } catch {
          _boxCaptureKey = undefined;
        }
      }

      // The group's one read: the boxes, then their connections and (with the voice-note box) the capture key. A failed
      // read of the boxes keeps what the page showed and says so; then the Inbox tab's link, if one waits, opens its row.
      async function loadBoxSettings() {
        if (!(await fetchBoxSchedules())) {
          showToast(t("settings.boxes_load_failed"), "error");
          _boxPendingRow = "";
          return;
        }
        await Promise.all([loadBoxConnections(), boxOf(BOX_VOICE) ? loadBoxCaptureKey() : null]);
        renderBoxSettings();
        const pending = _boxPendingRow;
        _boxPendingRow = "";
        if (pending && _activeSection === "settings" && _boxesDrawn.includes(pending)) showSettingsRow(pending);
      }

      /* ── The rows ── */

      function boxDay(iso) {
        return new Date(iso).toLocaleDateString(_currentLang, { day: "numeric", month: "short", year: "numeric" });
      }

      // The schedule in a few words: the row's value and the Inbox tab's line.
      function boxScheduleShort(b) {
        if (b.schedule === "daily") {
          return b.run_times.length === 1 ? t("settings.boxes_value_daily").replace("{time}", b.run_times[0])
            : plural("settings.boxes_value_daily_times", b.run_times.length);
        }
        if (b.schedule === "interval") {
          return t("settings.boxes_value_interval").replace("{n}", String(b.interval_days)).replace("{time}", b.run_times[0] || "");
        }
        if (b.schedule === "immediate") return t("settings.boxes_value_immediate");
        return t("settings.boxes_value_on_demand");
      }

      function boxConnectionsOf(box) {
        return _boxConnections ? _boxConnections.connections.filter((c) => c.box === box) : [];
      }

      // The closed row's value: the schedule, then who puts records into the box (left out while that is not known).
      function boxValue(b) {
        let who = "";
        if (b.box === BOX_VOICE) who = t("settings.boxes_value_phone");
        else if (_boxConnections) {
          const n = boxConnectionsOf(b.box).length;
          who = n ? plural("settings.boxes_value_conns", n) : t("settings.boxes_value_nobody");
        }
        return who ? `${boxScheduleShort(b)} · ${who}` : boxScheduleShort(b);
      }

      function renderBoxSettings() {
        const shown = !!(_boxes && _boxes.length);
        document.getElementById("settings-boxes-label").classList.toggle("hidden", !shown);
        const group = document.getElementById("settings-boxes");
        group.classList.toggle("hidden", !shown);
        group.innerHTML = shown ? _boxes.map(boxRowHtml).join("") : "";
        _boxesDrawn = shown ? _boxes.map((b) => `box-${b.box}`) : [];
      }

      function boxRowHtml(b) {
        const id = escapeHtml(`box-${b.box}`);
        const open = _openSettingsRow === `box-${b.box}`;
        return `<div class="c-item">
          <button type="button" class="c-row${open ? " open" : ""}" id="srow-${id}" aria-expanded="${open}" aria-controls="srow-${id}-body" data-row="${id}" onclick="toggleSettingsRow(this.dataset.row)">
            <span class="c-row-title">${escapeHtml(b.name)}</span><span class="c-row-value">${escapeHtml(boxValue(b))}</span>${BOX_CHEV}
          </button>
          <div class="c-row-body${open ? "" : " hidden"}" id="srow-${id}-body">${boxBodyHtml(b)}</div>
        </div>`;
      }

      function boxBodyHtml(b) {
        const box = escapeHtml(b.box);
        const label = `settings-box-${box}-schedule`;
        const options = BOX_HOW.map((how) => {
          const on = b.schedule === how;
          return `<button type="button"${on ? ' class="on"' : ""} aria-pressed="${on}" data-box="${box}" data-how="${how}" onclick="setBoxSchedule(this.dataset.box, this.dataset.how)">${escapeHtml(t(`settings.boxes_how_${how}`))}</button>`;
        }).join("");
        return `<span class="c-field-label" id="${label}">${escapeHtml(t("settings.boxes_schedule"))}</span>
          <div class="c-seg" role="group" aria-labelledby="${label}">${options}</div>
          <div class="c-mini c-sub">${boxFields(b)}</div>
          <span class="c-field-label">${escapeHtml(t("settings.boxes_conns"))}</span>
          ${boxConnectionsHtml(b)}${boxKeyHtml(b)}
          <div class="c-set-links"><button type="button" class="c-lnk" onclick="navigate('inbox')">${escapeHtml(t("settings.boxes_to_inbox"))}</button></div>`;
      }

      // A time of day in half-hour steps; a stored time off the steps is kept as one more option. `quiet` picks the
      // quiet hours' handler, else the run time's.
      function boxTimeSelect(box, index, value, label, quiet) {
        const times = BOX_HALF_HOURS.includes(value) ? BOX_HALF_HOURS : [...BOX_HALF_HOURS, value].sort();
        const options = times.map((h) => `<option value="${escapeHtml(h)}"${h === value ? " selected" : ""}>${escapeHtml(h)}</option>`).join("");
        const handler = quiet ? 'onchange="setBoxQuiet(this.dataset.box, this.dataset.index, this.value)"'
          : 'onchange="setBoxTime(this.dataset.box, this.dataset.index, this.value)"';
        return `<select class="c-input c-input-sm" aria-label="${escapeHtml(label)}" data-box="${escapeHtml(box)}" data-index="${index}" ${handler}>${options}</select>`;
      }

      // The chosen schedule's own fields, and nothing of the others.
      function boxFields(b) {
        const box = escapeHtml(b.box);
        const hint = (key) => `<p class="c-hint">${escapeHtml(t(key))}</p>`;
        const word = (key) => `<span>${escapeHtml(t(key))}</span>`;
        if (b.schedule === "daily") {
          const many = b.run_times.length > 1;
          const lines = b.run_times.map((at, i) => `<div class="c-sched-hour">${word(i === 0 ? "settings.boxes_at" : "settings.boxes_and")}`
            + boxTimeSelect(b.box, i, at, t("settings.boxes_how_daily"), false)
            + (many ? `<button type="button" class="c-x" aria-label="${escapeHtml(t("settings.boxes_remove_time").replace("{time}", at))}" data-box="${box}" data-index="${i}" onclick="removeBoxTime(this.dataset.box, this.dataset.index)">${BOX_X}</button>` : "")
            + `</div>`).join("");
          const add = b.run_times.length < BOX_MAX_TIMES
            ? `<div><button type="button" class="c-lnk" data-box="${box}" onclick="addBoxTime(this.dataset.box)">${escapeHtml(t("settings.boxes_add_time"))}</button></div>` : "";
          return lines + add + hint("settings.boxes_timezone");
        }
        if (b.schedule === "interval") {
          return `<div class="c-sched-hour">${word("settings.boxes_every")}`
            + `<input type="number" class="c-input c-input-sm c-input-num" min="${BOX_DAYS_MIN}" max="${BOX_DAYS_MAX}" value="${escapeHtml(String(b.interval_days))}" aria-label="${escapeHtml(t("settings.boxes_how_interval"))}" data-box="${box}" onchange="setBoxDays(this.dataset.box, this.value)">`
            + word("settings.boxes_days_at") + boxTimeSelect(b.box, 0, b.run_times[0] || "", t("settings.boxes_how_interval"), false)
            + `</div>` + hint("settings.boxes_timezone");
        }
        if (b.schedule === "immediate") {
          const [from, to] = String(b.quiet_hours).split("-");
          return hint("settings.boxes_immediate_hint")
            + `<div class="c-sched-hour">${word("settings.boxes_not_between")}${boxTimeSelect(b.box, 0, from, t("settings.boxes_not_between"), true)}`
            + `${word("settings.boxes_and")}${boxTimeSelect(b.box, 1, to, t("settings.boxes_not_between"), true)}</div>`
            + hint("settings.boxes_night_waits");
        }
        const ask = escapeHtml(t("settings.boxes_ask")).replace("{cmd}", '<span class="c-mono">$inbox</span>')
          .replace("{button}", `<b>${escapeHtml(t("inbox.process_now"))}</b>`);
        return `<p class="c-hint">${ask}</p>`;
      }

      /* ── The schedule: saved at once ── */

      // Saves one schedule's whole state: shown at once, the server's answer then shown as it is; a refusal puts the
      // previous state back.
      async function saveBoxSchedule(box, next) {
        const b = boxOf(box);
        if (!b) return;
        const before = { ...b };
        Object.assign(b, next);
        renderBoxSettings();
        try {
          const res = await authFetch(`${API}/api/user/inbox/schedules/${encodeURIComponent(box)}`, {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(next),
          });
          if (!res.ok) throw new Error();
          Object.assign(b, await res.json());
          showToast(t("settings.boxes_saved"), "success");
        } catch {
          Object.assign(b, before);
          showToast(t("settings.boxes_save_failed"), "error");
        }
        renderBoxSettings();
      }

      // A new choice sends the schedule alone (its clock starts from the box's built-in; "Every N days" from 3 days),
      // so every value of the choice left behind is removed.
      async function setBoxSchedule(box, how) {
        const b = boxOf(box);
        if (!b || !BOX_HOW.includes(how) || how === b.schedule) return;
        await saveBoxSchedule(box, how === "interval" ? { schedule: how, interval_days: BOX_INTERVAL_DAYS } : { schedule: how });
      }

      // The clock of the chosen schedule: every time of "Every day", the one of "Every N days".
      async function saveBoxClock(b, times, days) {
        if (b.schedule !== "interval") await saveBoxSchedule(b.box, { schedule: "daily", run_times: times });
        else if (times.length) await saveBoxSchedule(b.box, { schedule: "interval", interval_days: days, run_times: times.slice(0, 1) });
        else await saveBoxSchedule(b.box, { schedule: "interval", interval_days: days });
      }

      async function setBoxTime(box, index, value) {
        const b = boxOf(box);
        const i = Number(index);
        if (!b) return;
        if (b.schedule === "daily" && b.run_times.some((at, k) => k !== i && at === value)) {
          showToast(t("settings.boxes_time_twice"), "error");
          renderBoxSettings();
          return;
        }
        const times = b.run_times.slice();
        times[i] = value;
        await saveBoxClock(b, times, b.interval_days);
      }

      // The added time is an hour after the last one, or the next free half hour after that.
      async function addBoxTime(box) {
        const b = boxOf(box);
        if (!b || b.schedule !== "daily" || b.run_times.length >= BOX_MAX_TIMES) return;
        const last = BOX_HALF_HOURS.indexOf(b.run_times[b.run_times.length - 1]);
        let i = (last < 0 ? 0 : last + 2) % BOX_HALF_HOURS.length;
        while (b.run_times.includes(BOX_HALF_HOURS[i])) i = (i + 1) % BOX_HALF_HOURS.length;
        await saveBoxClock(b, [...b.run_times, BOX_HALF_HOURS[i]]);
      }

      async function removeBoxTime(box, index) {
        const b = boxOf(box);
        if (!b || b.schedule !== "daily" || b.run_times.length < 2) return;
        await saveBoxClock(b, b.run_times.filter((_, k) => k !== Number(index)));
      }

      async function setBoxDays(box, value) {
        const b = boxOf(box);
        if (!b || b.schedule !== "interval") return;
        const days = Number(value);
        if (!Number.isInteger(days) || days < BOX_DAYS_MIN || days > BOX_DAYS_MAX) {
          showToast(t("settings.boxes_days_range"), "error");
          renderBoxSettings();
          return;
        }
        await saveBoxClock(b, b.run_times, days);
      }

      // The quiet hours are one setting of the whole inbox, shown and sent only with "At once", the one schedule they hold.
      async function setBoxQuiet(box, index, value) {
        const b = boxOf(box);
        if (!b || b.schedule !== "immediate") return;
        const range = String(b.quiet_hours).split("-");
        range[Number(index)] = value;
        await saveBoxSchedule(box, { schedule: "immediate", quiet_hours: range.join("-") });
      }

      /* ── Connections ── */

      function boxConnectionsHtml(b) {
        if (b.box === BOX_VOICE) return boxPhoneHtml();
        if (!_boxConnections) return `<p class="c-hint">${escapeHtml(t("settings.boxes_conns_failed"))}</p>`;
        const rows = boxConnectionsOf(b.box);
        if (!rows.length) return `<p class="c-hint">${escapeHtml(t("settings.boxes_conns_empty"))}</p>`;
        return `<p class="c-hint">${escapeHtml(t("settings.boxes_conns_hint"))}</p><div class="c-stack">${rows.map(boxConnectionHtml).join("")}</div>`;
      }

      // The voice-note box's one source, the iPhone app: its capture key (listed and removed with the passkeys).
      function boxPhoneHtml() {
        if (_boxCaptureKey === undefined) return "";
        const title = _boxCaptureKey === null ? t("settings.boxes_phone_none")
          : t("settings.boxes_phone_key").replace("{date}", boxDay(_boxCaptureKey));
        const link = _boxCaptureKey === null ? ""
          : `<button type="button" class="c-lnk" onclick="openNotesDevices()">${escapeHtml(t("settings.boxes_devices"))}</button>`;
        return `<div class="c-stack"><div class="c-mini"><div class="c-mini-main"><div class="c-mini-t">${escapeHtml(title)}</div>`
          + `<div class="c-mini-s">${escapeHtml(t("settings.boxes_phone_hint"))}</div></div>${link}</div></div>`;
      }

      function boxConnectionHtml(c) {
        const isKey = c.kind === "key";
        const meta = isKey
          ? [t("settings.boxes_key_kind"), c.granted_at ? t("settings.boxes_key_created").replace("{date}", boxDay(c.granted_at)) : "",
             c.last_active ? t("settings.boxes_key_used").replace("{date}", boxDay(c.last_active)) : t("settings.boxes_key_never")]
          : [c.granted_at ? t("settings.boxes_conn_connected").replace("{date}", boxDay(c.granted_at)) : "",
             c.last_active ? t("settings.boxes_conn_active").replace("{date}", boxDay(c.last_active)) : t("settings.boxes_conn_never")];
        const button = _boxRevoking.has(c.grant_id)
          ? `<button type="button" class="c-lnk c-lnk-danger" disabled>${escapeHtml(t("settings.boxes_revoking"))}</button>`
          : `<button type="button" class="c-lnk c-lnk-danger" data-grant="${escapeHtml(c.grant_id)}" data-kind="${isKey ? "key" : "oauth"}" onclick="revokeInboxConnection(this.dataset.grant, this.dataset.kind)">${escapeHtml(t("settings.boxes_revoke"))}</button>`;
        return `<div class="c-mini"><div class="c-mini-main"><div class="c-mini-t">${escapeHtml(isKey ? c.label : c.client_name)}</div>`
          + `<div class="c-mini-s">${escapeHtml(meta.filter(Boolean).join(" · "))}</div></div>${button}</div>`;
      }

      // Revoke: asks first; the button says it is working; any answer reads the connections again (they are the truth).
      async function revokeInboxConnection(grantId, kind) {
        if (_boxRevoking.has(grantId)) return;
        if (!confirm(kind === "key" ? t("settings.boxes_revoke_key_confirm") : t("settings.boxes_revoke_app_confirm"))) return;
        _boxRevoking.add(grantId);
        renderBoxSettings();
        let ok = false;
        try {
          const res = await authFetch(`${API}/api/user/inbox/connections/${encodeURIComponent(grantId)}`, {
            method: "DELETE",
            credentials: "include",
          });
          ok = res.ok;
        } catch {
          ok = false;
        }
        _boxRevoking.delete(grantId);
        showToast(t(ok ? "settings.boxes_revoked" : "settings.boxes_revoke_failed"), ok ? "success" : "error");
        await loadBoxConnections();
        renderBoxSettings();
      }

      // The phone line's link: the row where a capture key is listed and removed.
      function openNotesDevices() {
        showSettingsRow("passkeys");
      }

      /* ── New key: shown once ── */

      function boxKeyHtml(b) {
        if (!_boxConnections || !_boxConnections.key_boxes.includes(b.box)) return "";
        const box = escapeHtml(b.box);
        if (_boxKey.minted && _boxKey.minted.box === b.box) {
          return `<div class="c-box"><span class="c-box-title">${escapeHtml(_boxKey.minted.label)}</span>
            <p class="c-hint">${escapeHtml(t("settings.boxes_key_once"))}</p>
            <div class="c-mono" id="box-key-value">${escapeHtml(_boxKey.minted.key)}</div>
            <div class="c-btns">
              <button type="button" class="c-btn c-pri" onclick="copyInboxKey()">${escapeHtml(t(_boxKey.copied ? "settings.boxes_key_copied_btn" : "settings.boxes_key_copy"))}</button>
              <button type="button" class="c-btn c-sec" onclick="clearMintedInboxKey()">${escapeHtml(t("settings.boxes_key_done"))}</button>
            </div></div>`;
        }
        if (_boxKey.form !== b.box) {
          return `<div class="c-btns"><button type="button" class="c-btn c-sec" data-box="${box}" onclick="openBoxKeyForm(this.dataset.box)">${escapeHtml(t("settings.boxes_key_new"))}</button></div>`;
        }
        const busy = _boxKey.minting ? " disabled" : "";
        const pin = _boxKey.locked
          ? `<p class="c-hint">${escapeHtml(t("settings.boxes_key_pin"))}</p>
            <div class="c-btns"><button type="button" class="c-lnk" onclick="askBoxKeyPin()">${escapeHtml(t("settings.boxes_key_pin_enter"))}</button></div>` : "";
        return `<div class="c-box"><span class="c-box-title">${escapeHtml(t("settings.boxes_key_new"))}</span>
          <p class="c-hint">${escapeHtml(t("settings.boxes_key_hint"))}</p>
          <div class="c-field"><label for="box-key-label">${escapeHtml(t("settings.boxes_key_label"))}</label>
            <input id="box-key-label" class="c-input" maxlength="60" autocomplete="off" placeholder="${escapeHtml(t("settings.boxes_key_placeholder"))}" value="${escapeHtml(_boxKey.label)}" oninput="setBoxKeyLabel(this.value)"${busy} /></div>
          <p class="c-mem-error" role="alert">${escapeHtml(_boxKey.error)}</p>${pin}
          <div class="c-btns">
            <button type="button" class="c-btn c-pri" data-box="${box}" onclick="mintInboxKey(this.dataset.box)"${busy}>${escapeHtml(t(_boxKey.minting ? "settings.boxes_key_creating" : "settings.boxes_key_create"))}</button>
            <button type="button" class="c-btn c-sec" onclick="closeBoxKeyForm()"${busy}>${escapeHtml(t("settings.boxes_key_cancel"))}</button>
          </div></div>`;
      }

      function focusBoxKeyLabel() {
        const input = document.getElementById("box-key-label");
        if (input && input.focus) input.focus();
      }

      function openBoxKeyForm(box) {
        Object.assign(_boxKey, { form: box, label: "", error: "", locked: false });
        renderBoxSettings();
        focusBoxKeyLabel();
      }

      function closeBoxKeyForm() {
        Object.assign(_boxKey, { form: "", label: "", error: "", locked: false });
        renderBoxSettings();
      }

      function setBoxKeyLabel(value) {
        _boxKey.label = value;
      }

      // Mint: the box is the row's; the name is checked here for shape only. A session whose facts are locked is refused
      // (403 facts_locked: `factsFetch` says the action was not done); the form then offers the PIN.
      async function mintInboxKey(box) {
        if (_boxKey.minting) return;
        const label = _boxKey.label.trim();
        if (!label) {
          _boxKey.error = t("settings.boxes_key_err_label");
          renderBoxSettings();
          focusBoxKeyLabel();
          return;
        }
        Object.assign(_boxKey, { error: "", locked: false, minting: true });
        renderBoxSettings();
        let minted = null;
        try {
          const res = await factsFetch(`${API}/api/user/inbox/connections`, {
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ box, label }),
          });
          if (res.ok) minted = await res.json();
          else if (res.status === 403 && factsPin.has_pin && !factsPin.unlocked) _boxKey.locked = true;
          else if (res.status === 400 && (await res.json()).error === "label_invalid") _boxKey.error = t("settings.boxes_key_err_label");
          else _boxKey.error = t("settings.boxes_key_err_failed");
        } catch {
          _boxKey.error = t("settings.boxes_key_err_failed");
        }
        _boxKey.minting = false;
        if (minted) {
          Object.assign(_boxKey, { minted: { box, label: minted.label, key: minted.key }, copied: false, form: "", label: "" });
          await loadBoxConnections();
        }
        renderBoxSettings();
      }

      // The Memory gate's unlock (POST /api/user/facts-pin/unlock) in a dialog; a right code opens Memory on this session
      // too and the refused mint runs again.
      function askBoxKeyPin() {
        renderModal("box-key-pin", escapeHtml(t("pin.title")),
          `<p class="c-hint">${escapeHtml(t("settings.boxes_key_pin_desc"))}</p>
          <input id="box-key-pin-input" type="password" inputmode="numeric" pattern="[0-9]*" maxlength="4" autocomplete="off" class="c-input c-mem-pin"
            onkeydown="if (event.key === 'Enter') unlockForBoxKey();" aria-label="${escapeHtml(t("pin.title"))}">
          <p id="box-key-pin-error" role="alert" class="c-mem-error"></p>`,
          `<button type="button" class="c-btn c-sec" onclick="closeModal()">${escapeHtml(t("platform.cancel"))}</button>
          <button type="button" class="c-btn c-pri" onclick="unlockForBoxKey()">${escapeHtml(t("pin.unlock"))}</button>`);
      }

      async function unlockForBoxKey() {
        const input = document.getElementById("box-key-pin-input");
        const r = await pinRequest("POST", "/unlock", { pin: input.value });
        input.value = "";
        if (r.status === 423) { closeModal(); onAccountLocked(); return; }
        if (!r.ok) {
          document.getElementById("box-key-pin-error").textContent = pinErrorText(r.data);
          return;
        }
        factsPin = { ...factsPin, has_pin: true, unlocked: true, unlocked_until: (r.data && r.data.unlocked_until) || null };
        armFactsExpiry();
        closeModal();
        _boxKey.locked = false;
        if (_boxKey.form) await mintInboxKey(_boxKey.form);
      }

      async function copyInboxKey() {
        if (!_boxKey.minted) return;
        try {
          await navigator.clipboard.writeText(_boxKey.minted.key);
          _boxKey.copied = true;
          renderBoxSettings();
          showToast(t("settings.boxes_key_copied"), "success");
        } catch {
          const range = document.createRange();
          range.selectNodeContents(document.getElementById("box-key-value"));
          const selection = window.getSelection();
          selection.removeAllRanges();
          selection.addRange(range);
          showToast(t("settings.boxes_key_copy_failed"), "error");
        }
      }

      // Done: a key not copied asks first, since it is never shown again.
      function clearMintedInboxKey() {
        if (!_boxKey.minted || (!_boxKey.copied && !confirm(t("settings.boxes_key_leave")))) return;
        Object.assign(_boxKey, { minted: null, copied: false });
        renderBoxSettings();
      }

      // Leaving a box row (another row opens, or this one closes): a key on screen and not copied asks first, and a "no"
      // keeps the row open (false); the key and a half-filled form are dropped.
      function leaveBoxRow() {
        if (_boxKey.minted && !_boxKey.copied && !confirm(t("settings.boxes_key_leave"))) return false;
        Object.assign(_boxKey, { minted: null, copied: false, form: "", label: "", error: "", locked: false });
        renderBoxSettings();
        return true;
      }

      /* ── The Inbox tab: one link per box to its row here ── */

      async function enterInboxBoxes() {
        if (_boxes === null) await fetchBoxSchedules();
        if (_activeSection === "inbox") renderInboxBoxes();
      }

      // Nothing while the tab is locked, as the rest of the tab.
      function renderInboxBoxes() {
        const holder = document.getElementById("owner-inbox-boxes");
        if (ownerInboxLocked() || !_boxes || !_boxes.length) {
          holder.innerHTML = "";
          return;
        }
        const rows = _boxes.map((b) => `<div class="c-row">
            <span class="c-row-title">${escapeHtml(b.name)}<span class="c-row-sub">${escapeHtml(boxScheduleShort(b))}</span></span>
            <button type="button" class="c-lnk" data-box="${escapeHtml(b.box)}" onclick="openBoxSettings(this.dataset.box)">${escapeHtml(t("settings.boxes_link"))}</button>
          </div>`).join("");
        holder.innerHTML = `<h2 class="c-glabel">${escapeHtml(t("settings.boxes_tab_label"))}</h2><div class="c-group">${rows}</div>`;
      }

      // The deep link: Settings opens, and the box's row opens and scrolls into view once the rows are drawn.
      function openBoxSettings(box) {
        _boxPendingRow = `box-${box}`;
        navigate("settings");
      }
