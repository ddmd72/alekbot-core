/* The Cabinet's Settings section (CABINET_REDESIGN_RFC §5.1, §5.3, §6): groups of collapsed rows, each row a title
   and its current value; a click opens its body, one at a time. Switches and selects save at once; only a typed
   value (the city) has a Save button. Loaded after cabinet-sections.js; the plain scripts share one global scope.
   The connect helpers (GET /api/connectors) sit here, before the Gmail row that first uses them; the drive card of
   Drives uses them too. The indentation is the other scripts': the text tests find functions by it. */
      /* ── Settings → Security → Memory PIN (CABINET_REDESIGN_RFC §5.3; CABINET_DEVICE_SESSIONS_RFC §7.7) ── */
      // The row shows one state at a time: off, on or resetting at rest, and the steps of set (2), change (3), remove
      // and forgot. The codes of a flow wait in their fields until the one request at the end of it, which clears every
      // field whatever the answer; closing the row or cancelling clears them too. No code is kept anywhere else, and
      // every text is set as text. The requests and their bodies are the API's (facts_pin_app.py), unchanged.
      const PIN_STEPS = ["off", "set1", "set2", "on", "ch1", "ch2", "ch3", "remove", "forgot", "pending"];
      // The steps that hold typed codes: a status refresh (a language switch, a re-entry) never moves the row off one.
      const PIN_INPUT_STEPS = ["set1", "set2", "ch1", "ch2", "ch3", "remove"];
      // Where a refused request sends the flow back to: the step whose entries the server refused.
      const PIN_ERROR_STEPS = {
        set: { mismatch: "set1", not_four_digits: "set1", trivial: "set1", duress_same_as_pin: "set2" },
        change: { wrong_code: "ch1", mismatch: "ch2", not_four_digits: "ch2", trivial: "ch2", duress_same_as_pin: "ch3" },
        remove: {},
      };
      let _pinStep = "";

      // The state at rest, from the server's status.
      function pinRest() {
        if (factsPin.reset_due_at) return "pending";
        return factsPin.has_pin ? "on" : "off";
      }

      // Shows one step of the row; a step that asks for a code puts the cursor in its first field.
      function pinShow(step, keepMessage) {
        _pinStep = step;
        for (const name of PIN_STEPS) document.getElementById(`pin-step-${name}`).classList.toggle("hidden", name !== step);
        if (!keepMessage) {
          pinMessage("", false);
          document.getElementById("pin-logout-offer").classList.add("hidden");
        }
        const first = PIN_INPUT_STEPS.includes(step) && document.querySelector(`#pin-step-${step} input`);
        if (first && _openSettingsRow === "pin") first.focus();
      }

      function pinCancel() {
        clearPinFields();
        pinShow(pinRest());
      }

      function renderPinSettings() {
        const rest = pinRest();
        const chip = { off: ["off", "pin.chip_off"], on: ["ok", "pin.chip_on"], pending: ["warn", "pin.chip_resetting"] }[rest];
        setSettingsChip("pin-chip", chip[0], t(chip[1]));
        renderPinReset();
        if (!PIN_INPUT_STEPS.includes(_pinStep)) pinShow(rest, true);
      }

      async function loadFactsPinSettings() {
        await loadFactsPin();
        renderPinSettings();
      }

      // Shape only, so a step never moves on with entries that cannot be sent: four digits, typed the same twice. The
      // server stays the judge of every code (a trivial one, the duress code, the attempts).
      function pinPairError(first, second) {
        const a = pinValue(first), b = pinValue(second);
        if (!/^\d{4}$/.test(a) || !/^\d{4}$/.test(b)) return "pin.err_not_four_digits";
        return a === b ? "" : "pin.err_mismatch";
      }

      function pinStepError(key, fields) {
        for (const id of fields) document.getElementById(id).value = "";
        pinMessage(t(key), true);
        document.getElementById(fields[0]).focus();
      }

      // "Next" of the set and change flows.
      function pinNext() {
        let error = "", fields = [], next = "";
        if (_pinStep === "set1") [error, fields, next] = [pinPairError("pin-new", "pin-new2"), ["pin-new", "pin-new2"], "set2"];
        else if (_pinStep === "ch1") {
          error = /^\d{4}$/.test(pinValue("pin-current-change")) ? "" : "pin.err_not_four_digits";
          [fields, next] = [["pin-current-change"], "ch2"];
        } else if (_pinStep === "ch2") [error, fields, next] = [pinPairError("pin-new-c", "pin-new2-c"), ["pin-new-c", "pin-new2-c"], "ch3"];
        else return;
        if (error) { pinStepError(error, fields); return; }
        pinShow(next);
      }

      // The duress pair of the last step: shape, then different from the new PIN (the server checks it again).
      function pinDuressError(duress, duress2, pin) {
        const error = pinPairError(duress, duress2);
        if (error) return error;
        return pinValue(duress) === pinValue(pin) ? "pin.err_duress_same_as_pin" : "";
      }

      function pinFlowFailed(r, flow) {
        if (r.status === 423) { onAccountLocked(); return; }
        const step = PIN_ERROR_STEPS[flow][r.data && r.data.error];
        if (step) pinShow(step);
        pinMessage(pinErrorText(r.data), true);
      }

      async function afterPinChange(r, flow, doneKey, offerLogout) {
        clearPinFields();
        if (!r.ok) { pinFlowFailed(r, flow); return; }
        _pinStep = "";
        await loadFactsPinSettings();
        pinMessage(t(doneKey), false);
        document.getElementById("pin-logout-offer").classList.toggle("hidden", !offerLogout);
      }

      async function submitPinSet() {
        const error = pinDuressError("pin-duress", "pin-duress2", "pin-new");
        if (error) { pinStepError(error, ["pin-duress", "pin-duress2"]); return; }
        const r = await pinRequest("POST", "/set", {
          pin: pinValue("pin-new"), pin_confirm: pinValue("pin-new2"),
          duress: pinValue("pin-duress"), duress_confirm: pinValue("pin-duress2"),
        });
        await afterPinChange(r, "set", "pin.done_set", false);
      }

      async function submitPinChange() {
        const error = pinDuressError("pin-duress-c", "pin-duress2-c", "pin-new-c");
        if (error) { pinStepError(error, ["pin-duress-c", "pin-duress2-c"]); return; }
        const r = await pinRequest("POST", "/change", {
          current: pinValue("pin-current-change"),
          pin: pinValue("pin-new-c"), pin_confirm: pinValue("pin-new2-c"),
          duress: pinValue("pin-duress-c"), duress_confirm: pinValue("pin-duress2-c"),
        });
        await afterPinChange(r, "change", "pin.done_changed", true);
      }

      async function submitPinRemove() {
        if (!/^\d{4}$/.test(pinValue("pin-current-remove"))) {
          pinStepError("pin.err_not_four_digits", ["pin-current-remove"]);
          return;
        }
        const r = await pinRequest("POST", "/remove", { current: pinValue("pin-current-remove") });
        await afterPinChange(r, "remove", "pin.done_removed", false);
      }

      /* ── Settings ────────────────────────────────────── */
      // Settings' static texts, merged into the shell's map so one applyTranslations call covers them.
      Object.assign(I18N_SELECTORS, {
        "#settings-title": "settings.title",
        "#settings-account-label": "settings.account",
        "#settings-account-hint": "settings.account_hint",
        "#settings-logout": "settings.logout",
        "#settings-profile-label": "settings.profile",
        "#settings-tz-title": "settings.tz.title",
        "#settings-tz-desc": "settings.tz.desc",
        "#settings-tz-label": "settings.tz.title",
        "#settings-city-title": "settings.city.title",
        "#settings-city-desc": "settings.city.desc",
        "#settings-city-label": "settings.city.title",
        "#settings-city-save": "btn.save",
        "#settings-lang-title": "settings.uilang.title",
        "#settings-uilang-desc": "settings.uilang.desc",
        "#settings-uilang-label": "settings.uilang.title",
        "#lang-ui-default": "settings.uilang.system",
        "#settings-reply-title": "settings.reply.title",
        "#settings-reply-desc": "settings.reply.desc",
        "#lang-mirror-btn": "settings.reply.mirror",
        "#settings-voice-title": "settings.voice.title",
        "#settings-voice-desc": "settings.voice.desc",
        "#settings-connections-label": "settings.connections",
        "#settings-platforms-title": "settings.platforms_title",
        "#settings-inbox-title": "settings.inbox_title",
        "#settings-inbox-interval": "settings.inbox_interval",
        "#inbox-days-1": "settings.inbox_d1",
        "#inbox-days-2": "settings.inbox_d2",
        "#inbox-days-3": "settings.inbox_d3",
        "#inbox-days-7": "settings.inbox_d7",
        "#settings-drives-title": "nav.drives",
        "#settings-workers-title": "workers.title",
        "#workers-desc": "workers.desc",
        "#workers-help-link": "workers.help_link",
        "#workers-label-label": "workers.label",
        "#workers-description-label": "workers.description",
        "#workers-add": "workers.add",
        "#settings-security-label": "settings.security",
        "#pin-title": "pin.title",
        "#pin-desc": "pin.desc",
        "#pin-start-set": "pin.set",
        "#pin-set1-count": "pin.step_1_of_2",
        "#pin-set1-title": "pin.new",
        "#pin-label-new": "pin.new",
        "#pin-label-new2": "pin.new_again",
        "#pin-set1-hint": "pin.new_hint",
        "#pin-set1-next": "pin.next",
        "#pin-set1-cancel": "pin.cancel",
        "#pin-set2-count": "pin.step_2_of_2",
        "#pin-set2-title": "pin.duress",
        "#pin-duress-why-title": "pin.duress_why_title",
        "#pin-duress-why": "pin.duress_why",
        "#pin-label-duress": "pin.duress",
        "#pin-label-duress2": "pin.duress_again",
        "#pin-set2-hint": "pin.duress_hint",
        "#pin-set-btn": "pin.set",
        "#pin-set2-back": "pin.back",
        "#pin-on-desc": "pin.on_desc",
        "#pin-start-change": "pin.change",
        "#pin-start-remove": "pin.remove_short",
        "#pin-forgot": "pin.forgot",
        "#pin-ch1-count": "pin.change_step_1",
        "#pin-change-title": "pin.current",
        "#pin-label-current-change": "pin.current",
        "#pin-ch1-hint": "pin.current_hint",
        "#pin-ch1-next": "pin.next",
        "#pin-ch1-cancel": "pin.cancel",
        "#pin-ch2-count": "pin.change_step_2",
        "#pin-ch2-title": "pin.new",
        "#pin-label-new-c": "pin.new",
        "#pin-label-new2-c": "pin.new_again",
        "#pin-ch2-next": "pin.next",
        "#pin-ch2-back": "pin.back",
        "#pin-ch3-count": "pin.change_step_3",
        "#pin-ch3-title": "pin.duress",
        "#pin-ch3-hint": "pin.duress_again_hint",
        "#pin-label-duress-c": "pin.duress",
        "#pin-label-duress2-c": "pin.duress_again",
        "#pin-change-btn": "pin.change",
        "#pin-ch3-back": "pin.back",
        "#pin-remove-title": "pin.remove_title",
        "#pin-remove-hint": "pin.remove_hint",
        "#pin-label-current-remove": "pin.current",
        "#pin-remove-btn": "pin.remove",
        "#pin-remove-cancel": "pin.cancel",
        "#pin-forgot-title": "pin.forgot",
        "#pin-forgot-desc": "pin.forgot_desc",
        "#pin-reset-request": "pin.request_reset",
        "#pin-forgot-cancel": "pin.cancel",
        "#pin-reset-cancel": "pin.reset_cancel",
        "#pin-logout-text": "pin.logout_offer",
        "#pin-logout-btn": "devices.logout_others",
        "#devices-title": "devices.title",
        "#devices-subtitle": "devices.subtitle",
        "#devices-geo-attribution": "devices.geo_attribution",
        "#devices-logout-others": "devices.logout_others",
        "#devices-logout-all": "devices.logout_all",
        "#passkeys-title": "passkeys.title",
        "#passkeys-subtitle": "passkeys.subtitle",
        "#passkeys-add": "passkeys.add",
        "#passkeys-resume-hint": "passkeys.resume_hint",
        "#devices-lost-title": "devices.lost_title",
        "#devices-lost-intro": "devices.lost_intro",
        "#devices-lost-1": "devices.lost_1",
        "#devices-lost-2": "devices.lost_2",
        "#devices-lost-3": "devices.lost_3",
        "#settings-voice-label": "settings.voice_group",
        "#settings-modes-title": "settings.modes_title",
        "#settings-modes-value": "settings.modes_value",
        "#settings-more-label": "settings.more",
        "#settings-call-location-title": "settings.call_location.title",
        "#settings-call-location-desc": "settings.call_location.desc",
        "#settings-interp-title": "settings.interp.title",
        "#settings-interp-desc": "settings.interp.desc",
        "#settings-interp-mine-label": "settings.interp.mine",
        "#settings-interp-target-label": "settings.interp.target",
        "#settings-notes-title": "settings.notes.title",
        "#settings-notes-desc": "settings.notes.desc",
        "#settings-notes-how-label": "settings.notes.how",
        "#notes-how-daily": "settings.notes.how_daily",
        "#notes-how-interval": "settings.notes.how_interval",
        "#notes-how-immediate": "settings.notes.how_immediate",
        "#notes-how-ondemand": "settings.notes.how_on_demand",
        "#settings-dr-title": "settings.dr.title",
        "#settings-dr-desc": "settings.dr.desc",
        "#data-title": "consent.data_title",
        "#data-privacy-link": "consent.privacy_policy",
        "#data-terms-link": "consent.terms_link",
        "#data-delete-hint": "consent.delete_hint",
        "#data-export-btn": "data.export_btn",
        "#data-export-hint": "data.export_hint",
        "#data-import-btn": "data.import_btn",
        "#data-import-hint": "data.import_hint",
        "#team-title": "team.title",
        "#team-subtitle": "team.subtitle",
        "#team-generate-btn": "team.generate_invite",
        "#team-email-label": "team.email_label",
      });
      Object.assign(I18N_PLACEHOLDERS, { "#location-input": "settings.city.placeholder", "#team-email-input": "team.email_placeholder",
        "#workers-label-input": "workers.label_placeholder", "#workers-description-input": "workers.description_placeholder" });

      // Every row that opens a body: the button is #srow-<id>, the body #srow-<id>-body.
      const SETTINGS_ROWS = ["account", "tz", "city", "uilang", "reply", "voice", "interp", "notes", "platforms", "mail", "todo", "inbox", "workers",
        "pin", "devices", "passkeys", "lost", "data", "team"];
      let _openSettingsRow = "";

      // A click on the open row closes it; opening one closes the other. Leaving the PIN row drops a half-done flow
      // and the codes typed into it.
      function toggleSettingsRow(id) {
        openSettingsRow(_openSettingsRow === id ? "" : id);
      }

      function openSettingsRow(id) {
        const leftPin = _openSettingsRow === "pin" && id !== "pin";
        const leftWorkers = _openSettingsRow === "workers" && id !== "workers";
        _openSettingsRow = id;
        if (leftPin) pinCancel();
        if (leftWorkers) { clearMintedWorkerKey(); clearWorkerWakeForm(); }
        for (const row of SETTINGS_ROWS) {
          const open = row === id;
          const button = document.getElementById(`srow-${row}`);
          button.classList.toggle("open", open);
          button.setAttribute("aria-expanded", open ? "true" : "false");
          document.getElementById(`srow-${row}-body`).classList.toggle("hidden", !open);
        }
        if (id === "pin") pinShow(_pinStep || pinRest(), true);
      }

      // A row's status chip: works (ok), off, needs attention (warn).
      function setSettingsChip(id, kind, text) {
        document.getElementById(id).className = `c-chip c-chip-${kind}`;
        document.getElementById(`${id}-text`).textContent = text;
      }

      function setSettingsValue(id, text) {
        document.getElementById(id).textContent = text;
      }

      // "{n} keys" in the plural form the interface language asks for (one, few, many, other).
      function plural(base, n) {
        let form = "other";
        try { form = new Intl.PluralRules(_currentLang).select(n); } catch { /* "other" */ }
        const key = `${base}_${form}`;
        return (t(key) === key ? t(`${base}_other`) : t(key)).replace("{n}", String(n));
      }

      // The address the page was opened with, read before navigate() rewrites it to ?tab=…: a connect return opens
      // its connection's row, the old aliases a row of their group (CABINET_REDESIGN_RFC §4). Once per page load.
      const SETTINGS_ENTRY = new URLSearchParams(window.location.search);
      const CONNECTION_ROWS = { mail: "mail", tasks: "todo" };
      let _settingsEntryRead = false;

      async function settingsEntryRow() {
        if (SETTINGS_ENTRY.get("connected") || SETTINGS_ENTRY.get("connect_error")) {
          const kind = SETTINGS_ENTRY.get("connected") || SETTINGS_ENTRY.get("kind");
          const connector = (await loadConnectors()).find((c) => c.kind === kind);
          if (connector && connector.integration === "drive") return { row: "", group: "" };
          const row = connector && Object.prototype.hasOwnProperty.call(CONNECTION_ROWS, connector.integration)
            ? CONNECTION_ROWS[connector.integration] : "";
          return { row, group: "connections" };
        }
        const tab = SETTINGS_ENTRY.get("tab");
        // ?tab=devices is where the Google sign-in of a passkey change returns, to resume it (googleProofUrl).
        if (tab === "devices") return { row: "passkeys", group: "security" };
        if (tab === "team" && isOwner()) return { row: "team", group: "more" };
        return { row: "", group: "" };
      }

      async function openSettingsEntry() {
        if (_settingsEntryRead) return;
        _settingsEntryRead = true;
        const { row, group } = await settingsEntryRow();
        if (_activeSection !== "settings" || (!row && !group)) return;
        if (row) openSettingsRow(row);
        const target = document.getElementById(row ? `srow-${row}` : `settings-${group}-label`);
        if (target && target.scrollIntoView) target.scrollIntoView({ block: "start" });
      }

      // What the rows show before their first read is blank, never a default that may not be the stored value.
      let _settingsLoaded = false;
      let _settingsLocation = "";
      const _settingsCounts = { devices: null, passkeys: null };

      // The current value of each Profile row and the counts of Security, in the interface language.
      function renderSettingsValues() {
        const tz = document.getElementById("timezone-input");
        setSettingsValue("settings-tz-value", _settingsLoaded && tz.selectedIndex >= 0 ? tz.options[tz.selectedIndex].textContent : "");
        setSettingsValue("settings-city-value", _settingsLoaded ? _settingsLocation || t("settings.city.none") : "");
        const ui = document.getElementById("lang-ui-select");
        setSettingsValue("settings-uilang-value", _langUiSelected && ui.selectedIndex >= 0
          ? ui.options[ui.selectedIndex].textContent : t("settings.uilang.system"));
        const always = _langUiSelected ? t(`settings.reply.always_${_langUiSelected}`) : t("settings.reply.always_default");
        document.getElementById("lang-fixed-btn").textContent = always;
        setSettingsValue("settings-reply-value", _langMirrorSelected ? t("settings.reply.mirror") : always);
        const voices = Array.from(document.querySelectorAll('.voice-lang[aria-pressed="true"]')).map((b) => b.textContent);
        setSettingsValue("settings-voice-value", !_settingsLoaded ? "" : voices.length ? voices.join(", ") : t("settings.voice.auto"));
        for (const [row, base] of [["devices", "devices.count"], ["passkeys", "passkeys.count"]]) {
          const n = _settingsCounts[row];
          setSettingsValue(`settings-${row}-value`, n === null ? "" : plural(base, n));
        }
      }

      async function loadSettings() {
        openSettingsRow("");
        // The Administration group: shown only when the owner-only probe answers (cabinet-admin.js), in parallel
        closeAdminView();
        loadAdminEntry();
        try {
          const res = await authFetch(`${API}/api/user/timezone`, { credentials: "include" });
          if (!res.ok) throw new Error();
          const data = await res.json();
          const sel = document.getElementById("timezone-input");
          sel.value = data.timezone || "UTC";
          if (!sel.value) sel.value = "UTC"; // fallback if stored value not in list
        } catch {
          showToast(t("toast.settings_load_failed"), "error");
        }
        try {
          const locRes = await authFetch(`${API}/api/user/location`, { credentials: "include" });
          if (locRes.ok) {
            const locData = await locRes.json();
            _settingsLocation = locData.location || "";
            document.getElementById("location-input").value = _settingsLocation;
          }
        } catch { /* silent */ }
        loadInbox();   // its own read, in parallel with the rest: a failed one leaves the row's value blank
        loadNotes();   // the same: the voice notes row reads its schedule and the capture key on its own
        await loadLanguage();
        await loadVoiceLanguages();
        await loadDeepResearch();
        await loadCallLocation();
        await loadInterpreterLanguages();
        _settingsLoaded = true;
        renderSettingsValues();
        await openSettingsEntry();
      }

      async function loadDeepResearch() {
        try {
          const res = await authFetch(`${API}/api/user/deep-research`, { credentials: "include" });
          if (!res.ok) return;
          const data = await res.json();
          document.getElementById("dr-second-pass").checked = data.second_pass || false;
        } catch { /* silent */ }
      }

      async function loadCallLocation() {
        try {
          const res = await authFetch(`${API}/api/user/call-location`, { credentials: "include" });
          if (!res.ok) return;
          const data = await res.json();
          document.getElementById("call-location-at-start").checked = data.send_location_at_start === true;
        } catch { /* silent */ }
      }

      // The location switch saves at once like the others; a refused save puts it back.
      async function saveCallLocation() {
        const input = document.getElementById("call-location-at-start");
        const enabled = input.checked;
        try {
          const res = await authFetch(`${API}/api/user/call-location`, {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ send_location_at_start: enabled }),
          });
          if (!res.ok) throw new Error();
          showToast(t(enabled ? "toast.call_location_on" : "toast.call_location_off"), "success");
        } catch {
          input.checked = !enabled;
          showToast(t("toast.call_location_failed"), "error");
        }
      }

      // The interpreter's default pair: two selects, each with a first option for "unset" (null). Language names come
      // from the browser in the interface language; a code it cannot name shows as the code.
      let _interpLanguages = [];

      function interpLanguageName(code) {
        try { return new Intl.DisplayNames([_currentLang], { type: "language" }).of(code) || code; } catch { return code; }
      }

      function fillInterpSelect(id, firstKey, codes, value) {
        const select = document.getElementById(id);
        select.textContent = "";
        const first = document.createElement("option");
        first.value = "";
        first.textContent = t(firstKey);
        select.appendChild(first);
        for (const code of codes) {
          const option = document.createElement("option");
          option.value = code;
          option.textContent = interpLanguageName(code);
          select.appendChild(option);
        }
        select.value = value || "";
      }

      function renderInterpreterLanguages(mine, target) {
        fillInterpSelect("interp-mine", "settings.interp.mine_unset", _interpLanguages, mine);
        fillInterpSelect("interp-target", "settings.interp.target_unset", _interpLanguages, target);
        const mineText = mine ? interpLanguageName(mine) : t("settings.interp.mine_unset");
        const targetText = target ? interpLanguageName(target) : t("settings.interp.target_unset");
        setSettingsValue("settings-interp-value", `${mineText} → ${targetText}`);
      }

      async function loadInterpreterLanguages() {
        try {
          const res = await authFetch(`${API}/api/user/interpreter-languages`, { credentials: "include" });
          if (!res.ok) return;
          const data = await res.json();
          _interpLanguages = data.languages || [];
          renderInterpreterLanguages(data.my_language, data.target_language);
        } catch { /* silent */ }
      }

      // Both selects save together at once; a refused save reads the stored pair back.
      async function saveInterpreterLanguages() {
        const mine = document.getElementById("interp-mine").value || null;
        const target = document.getElementById("interp-target").value || null;
        try {
          const res = await authFetch(`${API}/api/user/interpreter-languages`, {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ my_language: mine, target_language: target }),
          });
          if (!res.ok) throw new Error();
          renderInterpreterLanguages(mine, target);
          showToast(t("toast.interp_saved"), "success");
        } catch {
          showToast(t("toast.interp_failed"), "error");
          await loadInterpreterLanguages();
        }
      }

      // A switch saves at once; a refused save puts it back.
      async function saveDeepResearch() {
        const input = document.getElementById("dr-second-pass");
        const secondPass = input.checked;
        try {
          const res = await authFetch(`${API}/api/user/deep-research`, {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ second_pass: secondPass }),
          });
          if (!res.ok) throw new Error();
          showToast(t(secondPass ? "toast.dr_two_pass" : "toast.dr_single_pass"), "success");
        } catch {
          input.checked = !secondPass;
          showToast(t("toast.dr_save_failed"), "error");
        }
      }

      // The select saves at once.
      async function saveTimezone() {
        const tz = document.getElementById("timezone-input").value.trim();
        if (!tz) { showToast(t("toast.tz_enter"), "error"); return; }
        try {
          const res = await authFetch(`${API}/api/user/timezone`, {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ timezone: tz }),
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            showToast(err.error || t("toast.tz_invalid"), "error");
            return;
          }
          renderSettingsValues();
          showToast(t("toast.tz_saved"), "success");
        } catch {
          showToast(t("toast.tz_failed"), "error");
        }
      }

      // The one typed value of Settings: saved by its button (or Enter).
      async function saveLocation() {
        const loc = document.getElementById("location-input").value.trim();
        try {
          const res = await authFetch(`${API}/api/user/location`, {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ location: loc }),
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            showToast(err.error || t("toast.location_save_failed"), "error");
            return;
          }
          _settingsLocation = loc;
          renderSettingsValues();
          showToast(t("toast.location_saved"), "success");
        } catch {
          showToast(t("toast.location_save_failed"), "error");
        }
      }

      /* ── Language settings ───────────────────────────── */
      // Interface language and reply language are one stored pair (preferred_language + agent_mirror): either row
      // changes its half and sends both, through one POST /api/user/language.
      let _langUiSelected = "";
      let _langMirrorSelected = true;

      function setLangUI(lang) {
        _langUiSelected = lang;
        const sel = document.getElementById("lang-ui-select");
        if (sel) sel.value = lang;
        applyTranslations(lang);
        renderSettingsValues();
      }

      function setLangMirror(mirror) {
        _langMirrorSelected = mirror;
        for (const [id, on] of [["lang-mirror-btn", mirror], ["lang-fixed-btn", !mirror]]) {
          const button = document.getElementById(id);
          button.classList.toggle("on", on);
          button.setAttribute("aria-pressed", on ? "true" : "false");
        }
        renderSettingsValues();
      }

      /* ── Memory from assistants (Connections row) ────── */
      // How often the sorting of what outside assistants submit may run, and the apps allowed to submit
      // (MCP_MEMORY_SUBMISSIONS_RFC §8.2). The frequency saves at once; a revoke asks first. A read that failed leaves
      // the state null: the row's value is blank and the body shows no apps, Settings is not affected.
      let _inboxDays = null;
      let _inboxApps = null;
      const INBOX_CHOICES = [1, 2, 3, 7];

      async function loadInbox() {
        try {
          const [s, a] = await Promise.all([
            authFetch(`${API}/api/user/memory-inbox/settings`, { credentials: "include" }),
            authFetch(`${API}/api/user/memory-inbox/apps`, { credentials: "include" }),
          ]);
          _inboxDays = s.ok ? (await s.json()).triage_interval_days : null;
          _inboxApps = a.ok ? (await a.json()).apps || [] : null;
        } catch {
          _inboxDays = null;
          _inboxApps = null;
        }
        renderInbox();
      }

      function renderInbox() {
        for (const days of INBOX_CHOICES) {
          const button = document.getElementById(`inbox-days-${days}`);
          button.classList.toggle("on", days === _inboxDays);
          button.setAttribute("aria-pressed", days === _inboxDays ? "true" : "false");
        }
        const apps = _inboxApps || [];
        const parts = [];
        if (_inboxDays !== null && INBOX_CHOICES.includes(_inboxDays)) parts.push(t(`settings.inbox_every_${_inboxDays}`));
        if (parts.length && apps.length) parts.push(plural("settings.inbox_apps", apps.length));
        setSettingsValue("settings-inbox-value", parts.join(" · "));
        document.getElementById("inbox-apps").innerHTML = _inboxApps === null ? "" : apps.length
          ? apps.map((app) => {
              const when = app.granted_at ? new Date(app.granted_at).toLocaleDateString(_currentLang, { dateStyle: "medium" }) : "";
              return `<div class="c-mini">
            <div class="c-mini-main"><div class="c-mini-t">${escapeHtml(app.client_name)}</div><div class="c-mini-s">${escapeHtml(`${t("settings.inbox_connected")} ${when}`.trim())}</div></div>
            <button type="button" class="c-lnk c-lnk-danger" data-grant="${escapeHtml(app.grant_id)}" onclick="revokeInboxApp(this.dataset.grant)">${t("settings.inbox_revoke")}</button>
          </div>`;
            }).join("")
          : `<div class="c-mini-s">${t("settings.inbox_none")}</div>`;
      }

      // A segment saves at once; a refused save puts the previous one back.
      async function setInboxInterval(days) {
        const before = _inboxDays;
        _inboxDays = days;
        renderInbox();
        try {
          const res = await authFetch(`${API}/api/user/memory-inbox/settings`, {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ triage_interval_days: days }),
          });
          if (!res.ok) throw new Error();
          _inboxDays = (await res.json()).triage_interval_days;
        } catch {
          _inboxDays = before;
          showToast(t("settings.inbox_failed"), "error");
        }
        renderInbox();
      }

      async function revokeInboxApp(grantId) {
        if (!confirm(t("settings.inbox_revoke_confirm"))) return;
        try {
          const res = await authFetch(`${API}/api/user/memory-inbox/apps/${encodeURIComponent(grantId)}`,
            { method: "DELETE", credentials: "include" });
          if (!res.ok) throw new Error();
          showToast(t("settings.inbox_revoked"), "success");
        } catch {
          showToast(t("settings.inbox_failed"), "error");
        }
        await loadInbox();
      }

      /* ── Voice notes (Voice row; VOICE_NOTES_RFC §9.5, §9.10) ── */
      // One choice, "Process my notes", and on screen only the chosen schedule's own fields. Every change saves at once
      // and a PUT states the whole of one schedule, so the server removes the values of the schedule left behind:
      // switching hides and clears them, and no two stored settings disagree. The quiet hours are inbox-wide: shown, and
      // sent, only with "Right after I record", the one schedule they hold. The phone line reads the passkey list (the
      // source of Face ID and passkeys, where a capture key is removed). A failed read leaves its part blank.
      const NOTES_HOW = ["daily", "interval", "immediate", "on_demand"];
      const NOTES_MAX_TIMES = 4;
      const NOTES_DAYS_MIN = 2;
      const NOTES_DAYS_MAX = 30;
      const NOTES_INTERVAL_DAYS = 3;   // what "Every few days" starts from when it is chosen
      const NOTES_HALF_HOURS = Array.from({ length: 48 }, (_, i) => `${String(Math.floor(i / 2)).padStart(2, "0")}:${i % 2 ? "30" : "00"}`);
      let _notes = null;           // {schedule, run_times, interval_days, quiet_hours} as the server answered; null: not read
      let _notesKey = undefined;   // the newest capture key's created_at; null: none; undefined: not read

      async function loadNotes() {
        try {
          const res = await authFetch(`${API}/api/user/voice-notes/settings`, { credentials: "include" });
          _notes = res.ok ? await res.json() : null;
        } catch {
          _notes = null;
        }
        try {
          const added = ((await fetchPasskeys()).passkeys || []).filter((p) => p.kind === "capture_key")
            .map((p) => p.created_at).sort();
          _notesKey = added.length ? added[added.length - 1] : null;
        } catch {
          _notesKey = undefined;
        }
        renderNotes();
      }

      // The closed row's value: the choice and, for a clock, its time.
      function notesValue(s) {
        if (!s) return "";
        if (s.schedule === "daily") {
          return `${t("settings.notes.how_daily")} · ${s.run_times.length === 1 ? s.run_times[0] : plural("settings.notes.times", s.run_times.length)}`;
        }
        if (s.schedule === "interval") {
          return t("settings.notes.value_interval").replace("{n}", String(s.interval_days)).replace("{time}", s.run_times[0] || "");
        }
        if (s.schedule === "immediate") return t("settings.notes.how_immediate");
        return t("settings.notes.value_on_demand");
      }

      function renderNotes() {
        setSettingsValue("settings-notes-value", notesValue(_notes));
        const phone = document.getElementById("notes-phone");
        phone.classList.toggle("hidden", _notesKey === undefined);
        if (_notesKey === undefined) phone.innerHTML = "";
        else if (_notesKey === null) phone.innerHTML = `<div class="c-mini-main"><div class="c-mini-t">${escapeHtml(t("settings.notes.key_none"))}</div></div>`;
        else {
          const date = new Date(_notesKey).toLocaleDateString(_currentLang, { day: "numeric", month: "short", year: "numeric" });
          phone.innerHTML = `<div class="c-mini-main"><div class="c-mini-t">${escapeHtml(t("settings.notes.key_added").replace("{date}", date))}</div></div>`
            + `<button type="button" class="c-lnk" onclick="openNotesDevices()">${escapeHtml(t("settings.notes.devices"))}</button>`;
        }
        const how = document.getElementById("notes-how");
        how.disabled = _notes === null;
        if (_notes) how.value = _notes.schedule;
        const fields = document.getElementById("notes-fields");
        fields.classList.toggle("hidden", _notes === null);
        fields.innerHTML = _notes ? notesFields(_notes) : "";
      }

      // A time of day in half-hour steps; a stored time off the steps is kept as one more option.
      function notesTimeSelect(value, handler, label) {
        const times = NOTES_HALF_HOURS.includes(value) ? NOTES_HALF_HOURS : [...NOTES_HALF_HOURS, value].sort();
        const options = times.map((h) => `<option value="${escapeHtml(h)}"${h === value ? " selected" : ""}>${escapeHtml(h)}</option>`).join("");
        return `<select class="c-input c-input-sm" aria-label="${escapeHtml(label)}" onchange="${handler}">${options}</select>`;
      }

      // The chosen schedule's own fields, and nothing of the others.
      function notesFields(s) {
        const hint = (key) => `<p class="c-hint">${escapeHtml(t(key))}</p>`;
        const word = (key) => `<span>${escapeHtml(t(key))}</span>`;
        if (s.schedule === "daily") {
          const many = s.run_times.length > 1;
          const lines = s.run_times.map((at, i) => `<div class="c-sched-hour">${word(i === 0 ? "settings.notes.at" : "settings.notes.and")}`
            + notesTimeSelect(at, `setNotesTime(${i}, this.value)`, t("settings.notes.how_daily"))
            + (many ? `<button type="button" class="c-x" aria-label="${escapeHtml(t("settings.notes.remove_time").replace("{time}", at))}" onclick="removeNotesTime(${i})"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>` : "")
            + `</div>`).join("");
          const add = s.run_times.length < NOTES_MAX_TIMES
            ? `<div><button type="button" class="c-lnk" onclick="addNotesTime()">${escapeHtml(t("settings.notes.add_time"))}</button></div>` : "";
          return lines + add + hint("settings.notes.timezone");
        }
        if (s.schedule === "interval") {
          return `<div class="c-sched-hour">${word("settings.notes.every")}`
            + `<input type="number" class="c-input c-input-sm c-input-num" min="${NOTES_DAYS_MIN}" max="${NOTES_DAYS_MAX}" value="${escapeHtml(String(s.interval_days))}" aria-label="${escapeHtml(t("settings.notes.how_interval"))}" onchange="setNotesDays(this.value)">`
            + word("settings.notes.days_at") + notesTimeSelect(s.run_times[0] || "", "setNotesTime(0, this.value)", t("settings.notes.how_interval"))
            + `</div>` + hint("settings.notes.timezone");
        }
        if (s.schedule === "immediate") {
          const [from, to] = String(s.quiet_hours).split("-");
          return hint("settings.notes.own_message")
            + `<div class="c-sched-hour">${word("settings.notes.not_between")}${notesTimeSelect(from, "setNotesQuiet(0, this.value)", t("settings.notes.not_between"))}`
            + `${word("settings.notes.and")}${notesTimeSelect(to, "setNotesQuiet(1, this.value)", t("settings.notes.not_between"))}</div>`
            + hint("settings.notes.night_waits");
        }
        const ask = escapeHtml(t("settings.notes.ask")).replace("{cmd}", '<span class="c-mono">$inbox</span>')
          .replace("{button}", `<b>${escapeHtml(t("inbox.process_now"))}</b>`);
        return `<p class="c-hint">${ask}</p>`;
      }

      // Saves one schedule's whole state: shown at once, the server's answer then shown as it is; a refusal puts the
      // previous state back.
      async function saveNotes(next) {
        const before = _notes;
        _notes = { ...before, ...next };
        renderNotes();
        try {
          const res = await authFetch(`${API}/api/user/voice-notes/settings`, {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(next),
          });
          if (!res.ok) throw new Error();
          _notes = await res.json();
          showToast(t("settings.notes.saved"), "success");
        } catch {
          _notes = before;
          showToast(t("settings.notes.failed"), "error");
        }
        renderNotes();
      }

      // A new choice sends the schedule alone (its clock starts from the default; "Every few days" from 3 days), so
      // every value of the choice left behind is removed.
      async function setNotesSchedule(how) {
        if (!_notes || !NOTES_HOW.includes(how) || how === _notes.schedule) return;
        await saveNotes(how === "interval" ? { schedule: how, interval_days: NOTES_INTERVAL_DAYS } : { schedule: how });
      }

      // The clock of the chosen schedule: every time of "Every day", the one of "Every few days".
      async function saveNotesClock(times, days) {
        if (_notes.schedule !== "interval") await saveNotes({ schedule: "daily", run_times: times });
        else if (times.length) await saveNotes({ schedule: "interval", interval_days: days, run_times: times.slice(0, 1) });
        else await saveNotes({ schedule: "interval", interval_days: days });
      }

      async function setNotesTime(index, value) {
        if (!_notes) return;
        if (_notes.schedule === "daily" && _notes.run_times.some((at, i) => i !== index && at === value)) {
          showToast(t("settings.notes.time_twice"), "error");
          renderNotes();
          return;
        }
        const times = _notes.run_times.slice();
        times[index] = value;
        await saveNotesClock(times, _notes.interval_days);
      }

      // The added time is an hour after the last one, or the next free half hour after that.
      async function addNotesTime() {
        if (!_notes || _notes.schedule !== "daily" || _notes.run_times.length >= NOTES_MAX_TIMES) return;
        const last = NOTES_HALF_HOURS.indexOf(_notes.run_times[_notes.run_times.length - 1]);
        let i = (last < 0 ? 0 : last + 2) % NOTES_HALF_HOURS.length;
        while (_notes.run_times.includes(NOTES_HALF_HOURS[i])) i = (i + 1) % NOTES_HALF_HOURS.length;
        await saveNotesClock([..._notes.run_times, NOTES_HALF_HOURS[i]]);
      }

      async function removeNotesTime(index) {
        if (!_notes || _notes.schedule !== "daily" || _notes.run_times.length < 2) return;
        await saveNotesClock(_notes.run_times.filter((_, i) => i !== index));
      }

      async function setNotesDays(value) {
        if (!_notes || _notes.schedule !== "interval") return;
        const days = Number(value);
        if (!Number.isInteger(days) || days < NOTES_DAYS_MIN || days > NOTES_DAYS_MAX) {
          showToast(t("settings.notes.days_range"), "error");
          renderNotes();
          return;
        }
        await saveNotesClock(_notes.run_times, days);
      }

      async function setNotesQuiet(index, value) {
        if (!_notes || _notes.schedule !== "immediate") return;
        const range = String(_notes.quiet_hours).split("-");
        range[index] = value;
        await saveNotes({ schedule: "immediate", quiet_hours: range.join("-") });
      }

      // The phone line's link: the row where a capture key is listed and removed.
      function openNotesDevices() {
        openSettingsRow("passkeys");
        const row = document.getElementById("srow-passkeys");
        if (row && row.scrollIntoView) row.scrollIntoView({ block: "start" });
      }

      /* ── Voice message languages ──────────────────────── */
      /* A pill per language, not an ordered list: any number may be spoken, and the provider treats the list as
         *possible* languages with no stated precedence, so there is no order for the user to arrange. A tap saves. */

      function toggleVoiceLang(button) {
        button.setAttribute("aria-pressed", button.getAttribute("aria-pressed") === "true" ? "false" : "true");
      }

      async function loadVoiceLanguages() {
        try {
          const res = await authFetch(`${API}/api/user/voice-languages`, { credentials: "include" });
          if (!res.ok) return;
          const data = await res.json();
          const selected = new Set(data.voice_languages || []);
          document.querySelectorAll(".voice-lang").forEach((b) => {
            b.setAttribute("aria-pressed", selected.has(b.dataset.lang) ? "true" : "false");
          });
        } catch { /* non-fatal */ }
      }

      // A refused save reads the stored list back, so the pills show what is saved.
      async function saveVoiceLanguages() {
        const codes = Array.from(document.querySelectorAll('.voice-lang[aria-pressed="true"]')).map((b) => b.dataset.lang);
        try {
          const res = await authFetch(`${API}/api/user/voice-languages`, {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ voice_languages: codes }),
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            showToast(err.error || t("toast.voice_failed"), "error");
            await loadVoiceLanguages();
          } else {
            showToast(t("toast.voice_saved"), "success");
          }
        } catch {
          showToast(t("toast.voice_failed"), "error");
          await loadVoiceLanguages();
        }
        renderSettingsValues();
      }

      async function loadLanguage() {
        try {
          const res = await authFetch(`${API}/api/user/language`, { credentials: "include" });
          if (!res.ok) return;
          const data = await res.json();
          setLangUI(data.preferred_language || "");
          setLangMirror(data.agent_mirror !== false);
        } catch { /* non-fatal */ }
      }

      // A refused save reads the stored pair back, so both rows show what is saved.
      async function saveLanguage() {
        try {
          const body = {
            preferred_language: _langUiSelected || null,
            agent_mirror: _langMirrorSelected,
          };
          const res = await authFetch(`${API}/api/user/language`, {
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            showToast(err.error || t("toast.lang_failed"), "error");
            await loadLanguage();
            return;
          }
          showToast(t("toast.lang_saved"), "success");
        } catch {
          showToast(t("toast.lang_failed"), "error");
          await loadLanguage();
        }
      }

      /* ── Settings → Connections: Telegram, Slack, phone ──────────────────────── */
      async function loadPlatforms() {
        try {
          const res = await authFetch(`${API}/api/user/platforms`, {
            credentials: "include",
          });
          const data = res.ok ? await res.json() : { platforms: {} };
          renderPlatforms(data.platforms || {});
        } catch {
          renderPlatforms({});
        }
      }

      // One row for the three ids a message or a call is recognised by. Telegram and Slack link by the id typed here; a
      // phone links only through its code check (request-phone-otp), which this page has never offered, so its item
      // shows the state and, once linked, the unlink.
      function renderPlatforms(platforms) {
        const linked = ["telegram", "slack", "phone"].filter((id) => !!platforms[id]).length;
        setSettingsChip("settings-platforms-chip", linked ? "ok" : "off", t("settings.platforms_count").replace("{n}", String(linked)));
        document.getElementById("platforms-container").innerHTML = [
          platformItem("telegram", platforms.telegram, "Telegram", t("platform.telegram_desc"), "123456789"),
          platformItem("slack", platforms.slack, "Slack", t("platform.slack_desc"), "U0AC..."),
          platformItem("phone", platforms.phone, t("platform.phone"), t("platform.phone_desc"), ""),
        ].join("");
      }

      function platformItem(id, linkedId, label, description, placeholder) {
        if (linkedId) {
          return `<div class="c-mini">
            <div class="c-mini-main"><div class="c-mini-t">${label}</div><div class="c-mini-s">${t("platform.connected")}: ${escapeHtml(linkedId)}</div></div>
            <button type="button" class="c-lnk c-lnk-danger" onclick="unlinkPlatform('${id}')">${t("platform.disconnect")}</button>
          </div>`;
        }
        if (!placeholder) {
          return `<div class="c-mini">
            <div class="c-mini-main"><div class="c-mini-t">${label}</div><div class="c-mini-s">${description} · ${t("platform.not_connected")}</div></div>
          </div>`;
        }
        return `<div class="c-mini">
          <div class="c-mini-main"><label class="c-mini-t" for="input-${id}">${label}</label><div class="c-mini-s">${description}</div></div>
          <div class="c-inline">
            <input id="input-${id}" type="text" placeholder="${placeholder}" class="c-input" />
            <button type="button" onclick="linkPlatform('${id}', '${label}')" class="c-btn c-sec">${t("platform.link_account")}</button>
          </div>
        </div>`;
      }

      // Linking a chat account needs a fresh proof on this session (CABINET_DEVICE_SESSIONS_RFC §7.3: a Face ID step-up
      // or a Google sign-in under five minutes) and, with a Memory PIN set, Memory open on it (§7.7). The server
      // refuses with the passkey change's answer (400 passkey_required) or the facts guard's (403 facts_locked), and the
      // page runs what it runs for those: the step-up, retried once; else, or when that fails, the Google sign-in, which
      // comes back to Settings with a resume flag that links again (the typed id waits in sessionStorage, never in a
      // URL); for the PIN, its entry, after which the link runs again.
      const PENDING_LINK_KEY = "alek.pendingLink";
      const LINKABLE = ["telegram", "slack"];
      let _linkAwaitingPin = null;

      function postLink(id, value) {
        const isTg = id === "telegram";
        return authFetch(
          `${API}${isTg ? "/api/user/link-telegram" : "/api/user/link-platform"}`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: "include",
            body: JSON.stringify(
              isTg
                ? { telegram_user_id: value }
                : { platform: id, platform_user_id: value },
            ),
          },
        );
      }

      async function linkError(res) {
        if (res.ok) return "";
        try {
          const body = await res.clone().json();
          return (body && body.error) || t("toast.link_failed");
        } catch {
          return t("toast.link_failed");
        }
      }

      // Storage can be absent or refuse (a private window): then the id is typed again after the sign-in.
      function rememberPendingLink(id, label, value) {
        try { sessionStorage.setItem(PENDING_LINK_KEY, JSON.stringify({ id, label, value })); } catch { /* typed again */ }
      }

      function takePendingLink() {
        try {
          const raw = sessionStorage.getItem(PENDING_LINK_KEY);
          sessionStorage.removeItem(PENDING_LINK_KEY);
          const pending = raw ? JSON.parse(raw) : null;
          return pending && LINKABLE.includes(pending.id) && typeof pending.value === "string" ? pending : null;
        } catch {
          return null;
        }
      }

      // `resumedValue` is the id of a link the page runs again (after the Google sign-in or the PIN): it never leaves
      // for Google a second time.
      async function linkPlatform(id, label, resumedValue) {
        const resumed = resumedValue !== undefined;
        const value = resumed ? resumedValue : document.getElementById(`input-${id}`).value.trim();
        if (!value) {
          showToast(t("toast.enter_platform_id").replace("{name}", () => label), "error");
          return "failed";
        }
        try {
          let res = await postLink(id, value);
          let error = await linkError(res);
          if (error === "passkey_required" && (await stepUpIfLocal())) {
            res = await postLink(id, value);
            error = await linkError(res);
          }
          if (error === "passkey_required" && !resumed) {
            rememberPendingLink(id, label, value);
            window.location.assign("/auth/login/google?next=" + encodeURIComponent("/cabinet?tab=settings&resume=link_platform"));
            return "redirect";
          }
          if (error === "facts_locked") {
            askLinkPin(id, label, value);
            return "pin";
          }
          if (error) throw new Error(error === "passkey_required" ? t("platform.link_proof_failed") : error);
          showToast(t("toast.platform_linked").replace("{name}", () => label), "success");
          loadPlatforms();
          return "linked";
        } catch (e) {
          showToast(e.message, "error");
          return "failed";
        }
      }

      // The PIN entry of a link: the Memory gate's unlock (POST /api/user/facts-pin/unlock), in a dialog of Settings.
      // The code is typed, sent once and cleared; a right one opens Memory on this session too, and the link runs again.
      function askLinkPin(id, label, value) {
        _linkAwaitingPin = { id, label, value };
        renderModal("link-pin", escapeHtml(t("pin.title")),
          `<p class="c-hint">${escapeHtml(t("platform.link_pin_desc"))}</p>
          <input id="link-pin-input" type="password" inputmode="numeric" pattern="[0-9]*" maxlength="4" autocomplete="off" class="c-input c-mem-pin"
            onkeydown="if (event.key === 'Enter') unlockForLink();" aria-label="${escapeHtml(t("pin.title"))}">
          <p id="link-pin-error" role="alert" class="c-mem-error"></p>`,
          `<button type="button" class="c-btn c-sec" onclick="closeModal()">${escapeHtml(t("platform.cancel"))}</button>
          <button type="button" class="c-btn c-pri" onclick="unlockForLink()">${escapeHtml(t("pin.unlock"))}</button>`);
      }

      async function unlockForLink() {
        const pending = _linkAwaitingPin;
        const input = document.getElementById("link-pin-input");
        const r = await pinRequest("POST", "/unlock", { pin: input.value });
        input.value = "";
        if (r.status === 423) { _linkAwaitingPin = null; closeModal(); onAccountLocked(); return; }
        if (!r.ok) {
          document.getElementById("link-pin-error").textContent = pinErrorText(r.data);
          return;
        }
        factsPin = { ...factsPin, has_pin: true, unlocked: true };
        _linkAwaitingPin = null;
        closeModal();
        if (pending) await linkPlatform(pending.id, pending.label, pending.value);
      }

      async function unlinkPlatform(platform) {
        if (!confirm(t("confirm.disconnect_platform").replace("{name}", () => platform))) return;
        try {
          const res = await authFetch(
            `${API}/api/user/link-platform?platform=${platform}`,
            { method: "DELETE", credentials: "include" },
          );
          if (!res.ok) throw new Error(t("toast.disconnect_failed"));
          showToast(t("toast.platform_disconnected").replace("{name}", () => platform), "success");
          loadPlatforms();
        } catch (e) {
          showToast(e.message, "error");
        }
      }

      /* ── Connectors (MULTI_DRIVE_RFC §5.2): the connect links come from GET /api/connectors ── */
      // Keyed by integration, never by connector kind: the Cabinet holds no kind of its own.
      const CONNECTED_TOAST_KEYS = {
        mail: "toast.gmail_connected",
        tasks: "toast.todo_connected",
        drive: "toast.drive_connected",
      };
      const SCOPE_TOAST_KEYS = {
        mail: "toast.scope_mail",
        tasks: "toast.scope_tasks",
      };
      let _connectorsPromise = null;

      function loadConnectors() {
        if (!_connectorsPromise) {
          _connectorsPromise = authFetch(`${API}/api/connectors`, { credentials: "include" })
            .then((res) => (res.ok ? res.json() : { connectors: [] }))
            .then((body) => body.connectors || [])
            .catch(() => {
              _connectorsPromise = null; // a failed read is retried on the next render
              return [];
            });
        }
        return _connectorsPromise;
      }

      // The connect (or, with a credential id, reconnect) link of an integration; "" when no connector offers it.
      async function connectHref(integration, credentialId) {
        const connector = (await loadConnectors()).find((c) => c.integration === integration);
        if (!connector) return "";
        const base = `/auth/connect/${encodeURIComponent(connector.kind)}`;
        return credentialId ? `${base}?credential=${encodeURIComponent(credentialId)}` : base;
      }

      // An <a> button to `href`, or nothing when the integration has no connector here. The drive card keeps the old
      // button look; the Settings rows pass the shared component's classes.
      function connectButton(href, label, classes = "btn btn-black") {
        return href ? `<a href="${escapeHtml(href)}" class="${classes}">${label}</a>` : "";
      }

      // The callback's ?connected=<kind> / ?connect_error=<status>&kind=<kind>, named by the connector's label.
      async function showConnectToasts(qs) {
        const connected = qs.get("connected");
        const error = qs.get("connect_error");
        if (!connected && !error) return;
        const connectors = await loadConnectors();
        const connector = connectors.find((c) => c.kind === (connected || qs.get("kind")));
        const label = connector ? connector.label : t("platform.integration");
        if (connected) {
          const key = connector && CONNECTED_TOAST_KEYS[connector.integration];
          showToast(key ? t(key) : t("toast.platform_connected").replace("{name}", () => label), "success");
          return;
        }
        if (error === "scope") {
          const scopeKey = connector && SCOPE_TOAST_KEYS[connector.integration];
          showToast(scopeKey ? t(scopeKey) : t("toast.scope_generic").replace("{name}", () => label), "error");
        }
        else if (error === "account")
          showToast(t("toast.connect_other_account").replace("{name}", () => label), "error");
        else
          showToast(t("toast.connect_error").replace("{name}", () => label), "error");
      }

      async function loadGmailStatus() {
        try {
          const [statusRes, autoIndexRes, dailyReviewRes] = await Promise.all([
            authFetch(`${API}/api/gmail/status`, { credentials: "include" }),
            authFetch(`${API}/api/gmail/auto-index`, { credentials: "include" }),
            authFetch(`${API}/api/gmail/daily-review`, { credentials: "include" }),
          ]);
          if (!statusRes.ok) throw new Error();
          const data = await statusRes.json();
          if (autoIndexRes.ok) {
            const ai = await autoIndexRes.json();
            data.auto_index_enabled = ai.enabled;
            data.auto_index_hour = ai.hour;
          }
          if (dailyReviewRes.ok) {
            const dr = await dailyReviewRes.json();
            data.daily_review_enabled = dr.enabled;
            data.daily_review_hour = dr.hour;
          }
          data.connect_href = await connectHref("mail");
          data.reconnect_href = await connectHref("mail", data.credential_id);
          renderGmailStatus(data);
          if (data.connected) offerConsent(await consentForIntegration("mail"));   // a connected Gmail without a current consent: Agree, once
        } catch {
          // Graceful degradation
        }
      }

      async function saveDailyReview(enabled, hour) {
        try {
          const res = await authFetch(`${API}/api/gmail/daily-review`, {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled, hour }),
          });
          if (!res.ok) throw new Error();
          showToast(t("toast.daily_review_saved"), "success");
        } catch {
          showToast(t("toast.daily_review_failed"), "error");
        }
      }

      async function saveGmailAutoIndex(enabled, hour) {
        try {
          const res = await authFetch(`${API}/api/gmail/auto-index`, {
            method: "PUT",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ enabled, hour }),
          });
          if (!res.ok) throw new Error();
          showToast(enabled ? t("toast.auto_index_on").replace("{hour}", () => hour) : t("toast.auto_index_off"), "success");
        } catch {
          showToast(t("toast.auto_index_save_failed"), "error");
        }
      }

      // The Gmail row: its chip, and in its body the coverage, the two schedules (a switch that saves at once; the
      // hour shows while the switch is on, by CSS) and the actions.
      function renderGmailStatus(data) {
        const container = document.getElementById("gmail-container");

        const linked = data.connected;
        // R1: the saved connection is gone while Gmail was connected before (SECRETS_AT_REST_RFC §6.2)
        const missing = !linked && !!data.reconnect_needed;
        const needsReconnect = (linked && !!data.needs_reconnect) || missing;
        const indexActive = linked && !!data.indexing_active;
        const activeJobId = data.active_job_id || null;

        // decisions/disconnect_purge_24h.md: the index waits for its deletion (a disconnect or a revoked grant)
        if (data.deletion) setSettingsChip("settings-gmail-chip", "warn", t("data.deletion_in").replace("{hours}", data.deletion.hours_left));
        else if (needsReconnect) setSettingsChip("settings-gmail-chip", "warn", t("gmail.needs_reconnect"));
        else if (linked) setSettingsChip("settings-gmail-chip", "ok", t("settings.chip_works"));
        else setSettingsChip("settings-gmail-chip", "off", t("platform.not_connected"));

        const reconnectHtml = needsReconnect
          ? `<div class="c-box c-box-danger">${missing ? t("gmail.reconnect_hint_missing") : t("gmail.reconnect_hint")}</div>`
          : "";

        let metaHtml = "";
        let schedulesHtml = "";
        if (linked) {
          const fmt = (iso) =>
            iso
              ? new Date(iso).toLocaleDateString(_currentLang, {
                  month: "short",
                  year: "numeric",
                })
              : null;
          const from = fmt(data.oldest_indexed_through),
            to = fmt(data.indexed_through);
          const cov =
            from && to ? `${from} – ${to}` : to ? t("gmail.coverage_up_to").replace("{date}", () => to) : t("gmail.not_indexed");
          metaHtml = `
            <div class="c-mini">
              <div class="c-mini-main"><div class="c-mini-t">${escapeHtml(t("gmail.coverage"))}</div><div class="c-mini-s">${cov}</div></div>
              ${data.indexed_through ? `<button type="button" class="c-lnk c-lnk-danger" onclick="deleteGmailData()">${escapeHtml(t("gmail.delete_data"))}</button>` : ""}
            </div>`;

          const makeHourOptions = (selectedHour) =>
            Array.from({length: 24}, (_, h) =>
              `<option value="${h}" ${h === selectedHour ? "selected" : ""}>${String(h).padStart(2,"0")}:00</option>`
            ).join("");
          const aiHour = data.auto_index_hour ?? 8;
          const drHour = data.daily_review_hour ?? 9;
          schedulesHtml = `
            <div class="c-mini c-sched">
              <label class="c-mini-t" for="dr-toggle">${t("gmail.daily_review")}</label>
              <input type="checkbox" class="c-switch" id="dr-toggle" ${data.daily_review_enabled ? "checked" : ""}
                onchange="saveDailyReview(this.checked, parseInt(document.getElementById('dr-hour').value))">
              <div class="c-sched-hour">
                <label for="dr-hour">${t("gmail.run_at")}</label>
                <select id="dr-hour" class="c-input c-input-sm" onchange="saveDailyReview(true, parseInt(this.value))">${makeHourOptions(drHour)}</select>
                <span>${t("gmail.in_your_tz")}</span>
              </div>
            </div>
            <div class="c-mini c-sched">
              <label class="c-mini-t" for="ai-toggle">${t("gmail.auto_index")}</label>
              <input type="checkbox" class="c-switch" id="ai-toggle" ${data.auto_index_enabled ? "checked" : ""}
                onchange="saveGmailAutoIndex(this.checked, parseInt(document.getElementById('ai-hour').value))">
              <div class="c-sched-hour">
                <label for="ai-hour">${t("gmail.run_at")}</label>
                <select id="ai-hour" class="c-input c-input-sm" onchange="saveGmailAutoIndex(true, parseInt(this.value))">${makeHourOptions(aiHour)}</select>
                <span>${t("gmail.in_your_tz")}</span>
              </div>
            </div>`;
        }

        const actionButtons = missing
          ? connectButton(data.connect_href, t("gmail.reconnect"), "c-btn c-pri")
          : !linked
          ? connectButton(data.connect_href, t("platform.connect_gmail"), "c-btn c-pri")
          : needsReconnect
          ? `${connectButton(data.reconnect_href, t("gmail.reconnect"), "c-btn c-pri")}
             <button type="button" onclick="disconnectGmail()" class="c-lnk c-lnk-danger">${t("platform.disconnect")}</button>`
          : `<button type="button" onclick="triggerGmailIndex()" class="c-btn c-sec" ${indexActive ? "disabled" : ""}>${indexActive ? t("platform.indexing") : t("platform.index_emails")}</button>
             ${indexActive && activeJobId ? `<button type="button" data-job-id="${escapeHtml(activeJobId)}" onclick="cancelGmailIndex(this.dataset.jobId, this)" class="c-btn c-sec">${t("platform.cancel")}</button>` : ""}
             <button type="button" onclick="disconnectGmail()" class="c-lnk c-lnk-danger">${t("platform.disconnect")}</button>`;

        container.innerHTML = `
          <p class="c-hint">${t("platform.gmail_desc")}</p>
          ${reconnectHtml}
          ${metaHtml}
          ${schedulesHtml}
          <div class="c-btns">${actionButtons}</div>
        `;
      }

      function triggerGmailIndex() {
        renderModal(
          "index-gmail",
          escapeHtml(t("gmail.index_title")),
          `<div class="c-flow">
            <div class="c-field">
              <span class="c-field-label">${escapeHtml(t("gmail.index_mode"))}</span>
              <div class="c-radios">
                <label class="c-radio"><input type="radio" name="index-mode" value="incremental" checked onchange="updateIndexModal()"> ${escapeHtml(t("gmail.mode_incremental"))}</label>
                <label class="c-radio"><input type="radio" name="index-mode" value="backfill" onchange="updateIndexModal()"> ${escapeHtml(t("gmail.mode_backfill"))}</label>
              </div>
            </div>
            <div id="backfill-date-row" class="c-field hidden">
              <label for="backfill-until-input">${escapeHtml(t("gmail.backfill_until"))}</label>
              <input type="date" id="backfill-until-input" class="c-input" />
            </div>
            <div id="index-pages-row" class="c-field">
              <label for="index-pages-input">${escapeHtml(t("gmail.max_pages"))}</label>
              <input type="number" id="index-pages-input" class="c-input" value="1" min="1" placeholder="${escapeHtml(t("gmail.max_pages_hint"))}" />
            </div>
          </div>`,
          `<button onclick="closeModal()" class="c-btn c-sec">${escapeHtml(t("platform.cancel"))}</button>
           <button id="modal-index-btn" onclick="submitIndexModal()" class="c-btn c-pri">${escapeHtml(t("gmail.start_indexing"))}</button>`,
        );
      }

      function updateIndexModal() {
        const mode = document.querySelector(
          'input[name="index-mode"]:checked',
        ).value;
        document.getElementById("backfill-date-row").classList.toggle("hidden", mode !== "backfill");
        if (mode === "incremental")
          document.getElementById("index-pages-input").value = "1";
        if (mode === "backfill")
          document.getElementById("index-pages-input").value = "";
      }

      async function submitIndexModal() {
        const mode = document.querySelector(
          'input[name="index-mode"]:checked',
        ).value;
        const pagesEl = document.getElementById("index-pages-input");
        const maxPages = Math.max(1, parseInt(pagesEl.value) || 1);
        const backfillUntil =
          (document.getElementById("backfill-until-input") || {}).value || null;

        if (mode === "backfill" && !backfillUntil) {
          showToast(t("toast.backfill_date_needed"), "error");
          return;
        }

        const btn = document.getElementById("modal-index-btn");
        btn.textContent = t("gmail.starting");
        btn.disabled = true;

        const body = { mode };
        if (mode === "incremental" || pagesEl.value.trim())
          body.max_pages = maxPages;
        if (mode === "backfill" && backfillUntil)
          body.backfill_until = backfillUntil;

        try {
          const res = await authFetch(`${API}/api/gmail/index`, {
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          });
          closeModal();
          if (res.status === 202) {
            showToast(t("toast.indexing_started"), "success");
            loadGmailStatus();
          } else if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            showToast(t("toast.error_detail").replace("{detail}", () => err.error || res.status), "error");
          } else {
            const data = await res.json();
            showToast(t("toast.indexing_done").replace("{n}", () => data.emails_stored), "success");
            loadGmailStatus();
          }
        } catch (e) {
          showToast(t("toast.error_detail").replace("{detail}", () => e.message), "error");
          btn.textContent = t("gmail.start_indexing");
          btn.disabled = false;
        }
      }

      async function cancelGmailIndex(jobId, btn) {
        if (!confirm(t("gmail.cancel_confirm"))) return;
        btn.textContent = t("gmail.canceling");
        btn.disabled = true;
        try {
          const res = await authFetch(`${API}/api/gmail/jobs/${jobId}/cancel`, {
            method: "POST",
            credentials: "include",
          });
          if (!res.ok) throw new Error();
          showToast(t("toast.indexing_canceled"), "success");
          loadGmailStatus();
        } catch {
          showToast(t("toast.cancel_failed"), "error");
          btn.textContent = t("platform.cancel");
          btn.disabled = false;
        }
      }

      async function deleteGmailData() {
        if (!confirm(t("gmail.delete_data_confirm"))) return;
        try {
          const res = await authFetch(`${API}/api/gmail/data`, {
            method: "DELETE",
            credentials: "include",
          });
          if (!res.ok) throw new Error();
          showToast(t("toast.data_deleted"), "success");
          loadGmailStatus();
        } catch {
          showToast(t("toast.delete_failed"), "error");
        }
      }

      async function disconnectGmail() {
        if (!confirm(t("gmail.disconnect_confirm"))) return;
        try {
          const res = await authFetch(`${API}/api/gmail/disconnect`, {
            method: "DELETE",
            credentials: "include",
          });
          if (!res.ok) throw new Error();
          showToast(t("toast.platform_disconnected").replace("{name}", "Gmail"), "success");
          loadGmailStatus();
        } catch {
          showToast(t("toast.disconnect_failed"), "error");
        }
      }

      /* ── Settings → Connections: Microsoft To Do ─────────────────────────────── */
      async function loadTasksStatus() {
        try {
          const res = await authFetch(`${API}/api/tasks/microsoft/status`, {
            credentials: "include",
          });
          if (!res.ok) throw new Error();
          const data = await res.json();
          data.connect_href = await connectHref("tasks");
          renderServiceStatus(
            "tasks",
            "Microsoft To Do",
            t("platform.tasks_desc"),
            data,
          );
        } catch {}
      }

      function renderServiceStatus(id, name, description, data) {
        const container = document.getElementById("tasks-container");

        const linked = data.connected;
        // R1: the saved connection is gone while a primary list shows a past connection (SECRETS_AT_REST_RFC §6.2)
        const missing = !linked && !!data.reconnect_needed;

        if (missing) setSettingsChip("settings-todo-chip", "warn", t("todo.needs_reconnect"));
        else if (linked) setSettingsChip("settings-todo-chip", "ok", t("settings.chip_works"));
        else setSettingsChip("settings-todo-chip", "off", t("platform.not_connected"));

        const actionButtons = linked
          ? `<button type="button" onclick="disconnectService('${id}')" class="c-lnk c-lnk-danger">${t("platform.disconnect_account")}</button>`
          : missing
          ? connectButton(data.connect_href, t("todo.reconnect"), "c-btn c-pri")
          : connectButton(data.connect_href, t("platform.connect_todo"), "c-btn c-pri");

        container.innerHTML = `
          <p class="c-hint">${description}</p>
          ${missing ? `<div class="c-box c-box-danger">${t("todo.reconnect_hint_missing")}</div>` : ""}
          <div class="c-btns">${actionButtons}</div>
        `;
      }

      async function disconnectService(id) {
        const name = "MS ToDo";
        if (!confirm(t("confirm.disconnect_platform").replace("{name}", name))) return;
        try {
          const res = await authFetch(`${API}/api/tasks/microsoft/disconnect`, {
            method: "DELETE",
            credentials: "include",
          });
          if (!res.ok) throw new Error();
          showToast(t("toast.platform_disconnected").replace("{name}", name), "success");
          loadTasksStatus();
        } catch (e) {
          showToast(t("toast.disconnect_failed"), "error");
        }
      }

      /* ── Settings → Connections: External workers (EXTERNAL_TASK_QUEUE_RFC §5.6) ─── */
      // The row exists only for a user with the flag. A minted key is shown once, in #workers-key-box, and is dropped
      // from the page when the row closes; the list is redrawn from the server and never holds a key. A wake-up target
      // (EXTERNAL_TASK_QUEUE_RFC §5.8) is typed into #workers-wake-box, always empty when it opens: after a save the
      // server sends back only the host, so the URL and the header values never return to the page. A worker's OAuth
      // grants (the apps connected to it through the task connector, EXTERNAL_TASK_QUEUE_RFC §5.4) are listed under
      // its keys, each with its own Revoke.
      async function loadExternalWorkers() {
        try {
          const res = await authFetch(`${API}/api/external-workers`, { credentials: "include" });
          if (!res.ok) throw new Error();
          renderExternalWorkers(await res.json());
        } catch { /* the row stays as it was */ }
      }

      function renderExternalWorkers(data) {
        const item = document.getElementById("settings-workers-item");
        // The help page is static, so the Cabinet's language travels in the link.
        document.getElementById("workers-help-link").href = `/cabinet/help/workers?lang=${encodeURIComponent(_currentLang)}`;
        const workers = data && data.enabled ? (data.workers || []) : [];
        item.classList.toggle("hidden", !(data && data.enabled));
        if (!(data && data.enabled)) {
          clearMintedWorkerKey();
          clearWorkerWakeForm();
          if (_openSettingsRow === "workers") openSettingsRow("");
          return;
        }
        setSettingsChip("settings-workers-chip", workers.length ? "ok" : "off", plural("workers.count", workers.length));
        const when = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
        const list = document.getElementById("workers-list");
        if (!workers.length) {
          list.innerHTML = `<p class="c-hint">${escapeHtml(t("workers.empty"))}</p>`;
          return;
        }
        list.innerHTML = workers.map((w) => {
          const keys = w.keys.length ? w.keys.map((k) => `<div class="c-mini-s">
              <span class="c-mono">${escapeHtml(k.hint)}</span> · ${escapeHtml(t("workers.key_created"))}: ${escapeHtml(when(k.created_at))} ·
              ${escapeHtml(t("workers.key_last_used"))}: ${escapeHtml(k.last_used_at ? when(k.last_used_at) : t("workers.never_used"))}
              <button type="button" class="c-lnk c-lnk-danger" data-worker="${escapeHtml(w.worker_id)}" data-key="${escapeHtml(k.key_id)}" onclick="revokeWorkerKey(this.dataset.worker, this.dataset.key)">${escapeHtml(t("workers.revoke_key"))}</button>
            </div>`).join("") : `<div class="c-mini-s">${escapeHtml(t("workers.no_keys"))}</div>`;
          const stamp = (iso) => escapeHtml(iso ? when(iso) : t("workers.grant_unknown"));
          const grants = (w.grants || []).length ? `<div class="c-mini-s">${escapeHtml(t("workers.grants_title"))}</div><div class="c-mini-s">${escapeHtml(t("workers.hint_grants"))}</div>` +
            w.grants.map((gr) => `<div class="c-mini-s">
              ${escapeHtml(gr.client_name)} · ${escapeHtml(t("workers.grant_granted"))}: ${stamp(gr.granted_at)} ·
              ${escapeHtml(t("workers.grant_refreshed"))}: ${stamp(gr.last_refresh)}
              <button type="button" class="c-lnk c-lnk-danger" data-worker="${escapeHtml(w.worker_id)}" data-grant="${escapeHtml(gr.grant_id)}" onclick="revokeWorkerGrant(this.dataset.worker, this.dataset.grant)">${escapeHtml(t("workers.revoke_grant"))}</button>
            </div>`).join("") : "";
          return `<div class="c-mini">
            <div class="c-mini-main">
              <div class="c-mini-t">${escapeHtml(w.label)}</div>
              ${w.description ? `<div class="c-mini-s">${escapeHtml(w.description)}</div>` : ""}
              <div class="c-mini-s">${escapeHtml(t("workers.hint_keys"))}</div>
              ${keys}
              ${grants}
              ${w.wake_host ? `<div class="c-mini-s">${escapeHtml(t("workers.wake_on"))}: <span class="c-mono">${escapeHtml(w.wake_host)}</span>
                <button type="button" class="c-lnk c-lnk-danger" data-worker="${escapeHtml(w.worker_id)}" onclick="clearWorkerWake(this.dataset.worker)">${escapeHtml(t("workers.wake_clear"))}</button>
              </div>` : `<div class="c-mini-s">${escapeHtml(t("workers.wake_polls"))}</div>`}
            </div>
            <button type="button" class="c-lnk" data-worker="${escapeHtml(w.worker_id)}" data-label="${escapeHtml(w.label)}" onclick="openWorkerWake(this.dataset.worker, this.dataset.label)">${escapeHtml(t("workers.wake_set"))}</button>
            <button type="button" class="c-lnk" data-worker="${escapeHtml(w.worker_id)}" data-label="${escapeHtml(w.label)}" onclick="mintWorkerKey(this.dataset.worker, this.dataset.label)">${escapeHtml(t("workers.mint"))}</button>
            <button type="button" class="c-lnk c-lnk-danger" data-worker="${escapeHtml(w.worker_id)}" onclick="removeExternalWorker(this.dataset.worker)">${escapeHtml(t("workers.remove"))}</button>
          </div>`;
        }).join("");
      }

      // A refusal code of the routes is a string of its own; anything else is the generic failure.
      async function workersFailure(res) {
        let code = "";
        try { code = (await res.json()).error || ""; } catch { /* no body */ }
        const key = `workers.err_${code}`;
        showToast(t(key) === key ? t("workers.err_failed") : t(key), "error");
      }

      async function addExternalWorker() {
        const label = document.getElementById("workers-label-input");
        const description = document.getElementById("workers-description-input");
        try {
          const res = await authFetch(`${API}/api/external-workers`, {
            method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ label: label.value.trim(), description: description.value.trim() || null }),
          });
          if (!res.ok) { await workersFailure(res); return; }
          label.value = "";
          description.value = "";
          showToast(t("workers.added"), "success");
          loadExternalWorkers();
        } catch {
          showToast(t("workers.err_failed"), "error");
        }
      }

      async function removeExternalWorker(workerId) {
        if (!confirm(t("workers.remove_confirm"))) return;
        try {
          const res = await authFetch(`${API}/api/external-workers/${encodeURIComponent(workerId)}`, {
            method: "DELETE", credentials: "include",
          });
          if (!res.ok) { await workersFailure(res); return; }
          showToast(t("workers.removed"), "success");
          loadExternalWorkers();
        } catch {
          showToast(t("workers.err_failed"), "error");
        }
      }

      async function mintWorkerKey(workerId, label) {
        try {
          const res = await authFetch(`${API}/api/external-workers/${encodeURIComponent(workerId)}/keys`, {
            method: "POST", credentials: "include",
          });
          if (!res.ok) { await workersFailure(res); return; }
          const minted = await res.json();
          document.getElementById("workers-key-box").innerHTML = `<div class="c-box">
            <div class="c-box-title">${escapeHtml(label)}</div>
            <p class="c-hint">${escapeHtml(t("workers.key_once"))}</p>
            <div class="c-mono" id="workers-key-value">${escapeHtml(minted.key)}</div>
            <div class="c-btns">
              <button type="button" class="c-btn c-pri" onclick="copyWorkerKey()">${escapeHtml(t("workers.copy"))}</button>
              <button type="button" class="c-btn c-sec" onclick="clearMintedWorkerKey()">${escapeHtml(t("workers.key_done"))}</button>
            </div>
          </div>`;
          loadExternalWorkers();
        } catch {
          showToast(t("workers.err_failed"), "error");
        }
      }

      function copyWorkerKey() {
        const value = document.getElementById("workers-key-value");
        if (!value) return;
        navigator.clipboard.writeText(value.textContent);
        showToast(t("workers.copied"), "success");
      }

      function clearMintedWorkerKey() {
        document.getElementById("workers-key-box").innerHTML = "";
      }

      // The wake-up form of one worker: a pasted curl command and its secret (the server reads the address and headers). Saving replaces the whole target.
      function openWorkerWake(workerId, label) {
        document.getElementById("workers-wake-box").innerHTML = `<div class="c-box">
            <div class="c-box-title">${escapeHtml(label)}</div>
            <p class="c-hint">${escapeHtml(t("workers.wake_hint"))}</p>
            <div class="c-field">
              <label for="workers-wake-curl">${escapeHtml(t("workers.wake_curl"))}</label>
              <textarea id="workers-wake-curl" class="c-input" rows="4" autocomplete="off" spellcheck="false" placeholder="${escapeHtml(t("workers.wake_curl_placeholder"))}"></textarea>
              <p class="c-hint">${escapeHtml(t("workers.hint_wake_curl"))}</p>
            </div>
            <div class="c-field">
              <label for="workers-wake-secret">${escapeHtml(t("workers.wake_secret"))}</label>
              <input id="workers-wake-secret" type="password" class="c-input" autocomplete="off" placeholder="${escapeHtml(t("workers.wake_secret_placeholder"))}" />
              <p class="c-hint">${escapeHtml(t("workers.hint_wake_secret"))}</p>
            </div>
            <div class="c-btns">
              <button type="button" class="c-btn c-pri" data-worker="${escapeHtml(workerId)}" onclick="saveWorkerWake(this.dataset.worker)">${escapeHtml(t("workers.wake_save"))}</button>
              <button type="button" class="c-btn c-sec" onclick="clearWorkerWakeForm()">${escapeHtml(t("workers.wake_cancel"))}</button>
            </div>
          </div>`;
      }

      function clearWorkerWakeForm() {
        document.getElementById("workers-wake-box").innerHTML = "";
      }

      async function saveWorkerWake(workerId) {
        const curl = document.getElementById("workers-wake-curl");
        const secret = document.getElementById("workers-wake-secret");
        try {
          const res = await authFetch(`${API}/api/external-workers/${encodeURIComponent(workerId)}/wake`, {
            method: "PUT", credentials: "include", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ curl: curl.value, secret: secret.value.trim() }),
          });
          if (!res.ok) { await workersFailure(res); return; }
          clearWorkerWakeForm();
          showToast(t("workers.wake_saved"), "success");
          loadExternalWorkers();
        } catch {
          showToast(t("workers.err_failed"), "error");
        }
      }

      async function clearWorkerWake(workerId) {
        if (!confirm(t("workers.wake_clear_confirm"))) return;
        try {
          const res = await authFetch(`${API}/api/external-workers/${encodeURIComponent(workerId)}/wake`, {
            method: "DELETE", credentials: "include",
          });
          if (!res.ok) { await workersFailure(res); return; }
          showToast(t("workers.wake_cleared"), "success");
          loadExternalWorkers();
        } catch {
          showToast(t("workers.err_failed"), "error");
        }
      }

      async function revokeWorkerKey(workerId, keyId) {
        if (!confirm(t("workers.revoke_key_confirm"))) return;
        try {
          const res = await authFetch(
            `${API}/api/external-workers/${encodeURIComponent(workerId)}/keys/${encodeURIComponent(keyId)}`,
            { method: "DELETE", credentials: "include" });
          if (!res.ok) { await workersFailure(res); return; }
          showToast(t("workers.key_revoked"), "success");
          loadExternalWorkers();
        } catch {
          showToast(t("workers.err_failed"), "error");
        }
      }

      async function revokeWorkerGrant(workerId, grantId) {
        if (!confirm(t("workers.revoke_grant_confirm"))) return;
        try {
          const res = await authFetch(
            `${API}/api/external-workers/${encodeURIComponent(workerId)}/grants/${encodeURIComponent(grantId)}`,
            { method: "DELETE", credentials: "include" });
          if (!res.ok) { await workersFailure(res); return; }
          showToast(t("workers.grant_revoked"), "success");
          loadExternalWorkers();
        } catch {
          showToast(t("workers.err_failed"), "error");
        }
      }

      /* ── Settings → Security: devices (CABINET_DEVICE_SESSIONS_RFC §7.5, §7.6) ─── */
      // One plain line per session (device_line.describe_session): the device, the app on it, and how long ago it
      // was active (no sign-in method: it is noise). The words come from this page's strings; the server's values only select among them (an
      // unknown device or browser arrives as null), so no User-Agent text is ever drawn. The sid only wires "Log out".
      // Line 2 tells two devices of one model apart: where it signed in ("City, Country" or "Country", stored at sign-in from the GeoLite database), the day it signed in
      // and how long ago it was active; an unknown part is left out. Every value is escaped like the rest.
      function renderDevices(devices) {
        const list = document.getElementById("devices-list");
        if (!devices.length) {
          list.innerHTML = `<p class="c-hint">${escapeHtml(t("devices.empty"))}</p>`;
          return;
        }
        const lineText = (d) => {
          const device = d.device || t("devices.unknown");
          let app = d.browser
            || (d.client === "app" ? t("devices.app_lelik")
              : d.client === "home_screen" ? t("devices.app_home_screen") : t("devices.app_browser"));
          if (d.calls) app = t("devices.calls").replace("{app}", app);
          return `${device} · ${app}`;
        };
        const placeText = (d) => (d.country ? (d.city ? `${d.city}, ${d.country}` : d.country) : "");
        const signedInText = (d) => {
          const when = d.created_at ? new Date(d.created_at) : null;
          if (!when || isNaN(when.getTime())) return "";
          const lang = typeof _currentLang === "string" ? _currentLang : "en";
          let date;
          try { date = when.toLocaleDateString(lang, { month: "short", day: "numeric" }); }
          catch { date = when.toISOString().slice(0, 10); }
          return t("devices.signed_in").replace("{date}", date);
        };
        const detailsText = (d) => [placeText(d), signedInText(d), t("devices.active").replace("{age}", ageText(d))]
          .filter(Boolean).join(" · ");
        const ageText = (d) => {
          const unit = ["now", "minutes", "hours", "yesterday", "days"].includes(d.age_unit) ? d.age_unit : "now";
          return t(`devices.age_${unit}`).replace("{n}", String(d.age_n || 0));
        };
        list.innerHTML = devices.map((d) => {
          const current = d.is_current
            ? ` <span class="c-chip c-chip-ok">${escapeHtml(t("devices.current"))}</span>`
            : "";
          return `<div class="c-mini">
            <div class="c-mini-main">
              <div class="c-mini-t">${escapeHtml(lineText(d))}${current}</div>
              <div class="c-mini-s">${escapeHtml(detailsText(d))}</div>
            </div>
            <button type="button" class="c-lnk c-lnk-danger" data-sid="${escapeHtml(d.sid)}" data-current="${d.is_current ? "1" : ""}" onclick="logoutDevice(this.dataset.sid, !!this.dataset.current)">${escapeHtml(t("devices.logout"))}</button>
          </div>`;
        }).join("");
      }

      // The screen's metrics, once per browser tab session: the server turns them into this session's model hint
      // ("MacBook Pro 14″") or nothing, and writes it only once (CABINET_DEVICE_SESSIONS_RFC §7.5, amended
      // 2026-12-14). Display only; a failure is ignored.
      async function sendScreenHint() {
        try {
          if (sessionStorage.getItem("screen-hint-sent")) return;
          sessionStorage.setItem("screen-hint-sent", "1");
          await authFetch(`${API}/api/user/devices/current/screen`, {
            method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ width: screen.width, height: screen.height, dpr: window.devicePixelRatio,
                                   touch: navigator.maxTouchPoints || 0 }),
          });
        } catch { /* display only */ }
      }

      async function loadDevices() {
        try {
          const res = await authFetch(`${API}/api/user/devices`, { credentials: "include" });
          if (!res.ok) throw new Error();
          const devices = (await res.json()).devices || [];
          renderDevices(devices);
          _settingsCounts.devices = devices.length;
          renderSettingsValues();
        } catch {
          showToast(t("devices.failed"), "error");
        }
      }

      async function postDevices(path) {
        const res = await authFetch(`${API}/api/user/devices/${path}`, { method: "POST", credentials: "include" });
        if (!res.ok) throw new Error();
      }

      async function logoutDevice(sid, isCurrent) {
        try {
          await postDevices(`${encodeURIComponent(sid)}/logout`);
        } catch {
          showToast(t("devices.failed"), "error");
          return;
        }
        if (isCurrent) { window.location.href = "/"; return; }
        showToast(t("devices.done"));
        loadDevices();
      }

      async function logoutOtherDevices() {
        if (!confirm(t("devices.confirm_others"))) return;
        try {
          await postDevices("logout-others");
        } catch {
          showToast(t("devices.failed"), "error");
          return;
        }
        showToast(t("devices.done"));
        loadDevices();
      }

      async function logoutAllDevices() {
        if (!confirm(t("devices.confirm_all"))) return;
        try {
          await postDevices("logout-all");
        } catch {
          showToast(t("devices.failed"), "error");
          return;
        }
        window.location.href = "/";
      }

      /* ── Settings → Security: Face ID and passkeys (CABINET_DEVICE_SESSIONS_RFC §7.3, §7.5) ─── */
      // label and platform_hint are the User-Agent text of the session that added the passkey: untrusted, escaped.
      // Adding one (addPasskeyHere) sits with the sign-in offer in cabinet-sections.js: the banner adds one too.
      function renderPasskeys(passkeys) {
        const list = document.getElementById("passkeys-list");
        if (!passkeys.length) {
          list.innerHTML = `<p class="c-hint">${escapeHtml(t("passkeys.empty"))}</p>`;
          return;
        }
        const when = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
        list.innerHTML = passkeys.map((p) => {
          const synced = p.synced ? ` · ${escapeHtml(t("passkeys.synced"))}` : "";
          const used = p.last_used_at
            ? `${escapeHtml(t("passkeys.last_used"))}: ${escapeHtml(when(p.last_used_at))}`
            : escapeHtml(t("passkeys.never_used"));
          return `<div class="c-mini">
            <div class="c-mini-main">
              <div class="c-mini-t">${escapeHtml(p.label)}</div>
              <div class="c-mini-s">${escapeHtml(p.kind === "app_key" ? t("passkeys.app_key") : p.kind === "capture_key" ? t("passkeys.capture_key") : p.platform_hint)}${synced}</div>
              <div class="c-mini-s">${escapeHtml(t("devices.created"))}: ${escapeHtml(when(p.created_at))} · ${used}</div>
            </div>
            <button type="button" class="c-lnk c-lnk-danger" data-id="${escapeHtml(p.id)}" onclick="removePasskey(this.dataset.id)">${escapeHtml(t("passkeys.remove"))}</button>
          </div>`;
        }).join("");
      }

      async function loadPasskeys() {
        try {
          const passkeys = (await fetchPasskeys()).passkeys || [];
          renderPasskeys(passkeys);
          _settingsCounts.passkeys = passkeys.length;
          renderSettingsValues();
        } catch {
          showToast(t("devices.failed"), "error");
        }
      }

      // A passkey change needs a fresh proof (RFC §7.3). This browser holds a passkey of the user (a local marker) ->
      // the Face ID step-up, retried once. Otherwise, or when the step-up fails, the page signs in with Google and
      // comes back to Settings with the passkeys row open (the `devices` alias) and a resume flag that restarts the
      // change. No passkey sheet ever opens on a device that holds no passkey (iOS shows it empty, with a QR code).
      function googleProofUrl(resume, id) {
        let next = "/cabinet?tab=devices&resume=" + resume;
        if (id) next += "&id=" + encodeURIComponent(id);
        return "/auth/login/google?next=" + encodeURIComponent(next);
      }

      async function stepUpIfLocal() {
        return window.alekSession.hasLocalPasskey() && (await window.alekSession.ensurePasskey());
      }

      async function removePasskey(id, resumed) {
        if (!resumed && !confirm(t("passkeys.confirm_remove"))) return;
        try {
          const url = `${API}/api/user/passkeys/${encodeURIComponent(id)}/remove`;
          let res = await authFetch(url, { method: "POST", credentials: "include" });
          if (!res.ok && (await window.alekSession.needsPasskey(res.clone()))) {
            if (await stepUpIfLocal()) res = await authFetch(url, { method: "POST", credentials: "include" });
            else if (!resumed) { window.location.assign(googleProofUrl("remove_passkey", id)); return; }
          }
          if (!res.ok) throw new Error();
        } catch {
          showToast(t("passkeys.failed"), "error");
          return;
        }
        showToast(t("devices.done"));
        loadPasskeys();
      }

      // Right after the Google sign-in the flag is consumed (removed from the URL) and the change starts by itself.
      // Safari allows WebAuthn without a tap since iOS 17.4; when it still refuses, the button and a hint are shown
      // in the passkeys row, which ?tab=devices opened.
      async function resumePasskeyFlow(qs) {
        const resume = qs.get("resume");
        if (!resume) return;
        const id = qs.get("id");
        try {
          const clean = new URLSearchParams(window.location.search);
          clean.delete("resume");
          clean.delete("id");
          const rest = clean.toString();
          window.history.replaceState(null, "", window.location.pathname + (rest ? "?" + rest : ""));
        } catch { /* the flag is still consumed here */ }
        if (resume === "add_passkey") {
          const outcome = await addPasskeyHere(true);
          if (outcome === "cancelled") {
            const hint = document.getElementById("passkeys-resume-hint");
            if (hint) hint.classList.remove("hidden");
          }
        } else if (resume === "remove_passkey" && id) {
          await removePasskey(id, true);
        } else if (resume === "link_platform") {
          const pending = takePendingLink();
          if (pending) {
            const outcome = await linkPlatform(pending.id, pending.label, pending.value);
            // Not linked: the typed id goes back into its field so it need not be typed again.
            const field = outcome !== "linked" && document.getElementById(`input-${pending.id}`);
            if (field) field.value = pending.value;
          }
        }
      }

      /* ── Settings → More: team invites (owners only) ────────────────────────── */
      // A refusal code of the invite routes is a string of its own; anything else is the generic failure.
      async function teamInviteError(res) {
        let code = "";
        try { code = (await res.json()).error || ""; } catch { /* no body */ }
        const key = `team.err_${code}`;
        return t(key) === key ? t("team.err_failed") : t(key);
      }

      function setTeamEmailError(text) {
        const el = document.getElementById("team-email-error");
        el.textContent = text;
        el.classList.toggle("hidden", !text);
      }

      // Issues a code: a new invite for the typed address, or, given `replaceId`, a new code in place of that unused
      // invite. The code is shown once, with the address it is for; later reads carry only the hint.
      async function generateTeamInvite(replaceId) {
        const input = document.getElementById("team-email-input");
        const email = input.value.trim();
        if (!replaceId) {
          setTeamEmailError("");
          if (!email) { setTeamEmailError(t("team.err_invalid_email")); return; }
        }
        let data;
        try {
          const res = replaceId
            ? await authFetch(`${API}/api/user/invite-codes/${encodeURIComponent(replaceId)}/regenerate`, {
              method: "POST", credentials: "include",
            })
            : await authFetch(`${API}/api/user/invite-codes`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              credentials: "include",
              body: JSON.stringify({ type: "team_invite", email, role: "MEMBER" }),
            });
          if (!res.ok) {
            const reason = await teamInviteError(res);
            if (replaceId) { showToast(reason, "error"); loadCodes(); } else setTeamEmailError(reason);
            return;
          }
          data = await res.json();
        } catch {
          if (replaceId) showToast(t("team.err_failed"), "error"); else setTeamEmailError(t("team.err_failed"));
          return;
        }
        if (!replaceId) input.value = "";
        const deepLink = `${window.location.origin}/join?code=${encodeURIComponent(data.code)}`;
        const expiry = new Date(data.expires_at).toLocaleString();
        const el = document.getElementById("generated-code-container");
        el.classList.remove("hidden");
        el.innerHTML = `
          <p class="c-mini-t">${escapeHtml(t("team.share_title"))}</p>
          <p class="c-hint">${escapeHtml(t("team.share_for"))} <span class="c-mono">${escapeHtml(data.email || "\u2014")}</span></p>
          <div class="c-code">${escapeHtml(data.code)}</div>
          <p class="c-hint">${escapeHtml(t("team.share_once"))} ${escapeHtml(expiry)}</p>
          <div class="c-inline">
            <input type="text" id="deep-link-input" class="c-input" value="${escapeHtml(deepLink)}" readonly />
            <button type="button" onclick="copyDeepLink()" class="c-btn c-blk">${escapeHtml(t("team.copy_link"))}</button>
          </div>`;
        if (replaceId) showToast(t("team.regenerated"), "success");
        loadCodes();
      }

      async function revokeTeamInvite(inviteId) {
        if (!confirm(t("team.revoke_confirm"))) return;
        try {
          const res = await authFetch(`${API}/api/user/invite-codes/${encodeURIComponent(inviteId)}`, {
            method: "DELETE", credentials: "include",
          });
          if (!res.ok) { showToast(await teamInviteError(res), "error"); loadCodes(); return; }
          showToast(t("team.revoked"), "success");
          loadCodes();
        } catch {
          showToast(t("team.err_failed"), "error");
        }
      }

      const TEAM_STATUS_CHIPS = { active: ["ok", "team.status_active"], accepted: ["off", "team.status_accepted"],
        expired: ["warn", "team.status_expired"] };

      function teamInviteRow(c) {
        const day = (iso) => new Date(iso).toLocaleDateString();
        const [chip, label] = TEAM_STATUS_CHIPS[c.status] || TEAM_STATUS_CHIPS.expired;
        const finished = c.status === "accepted"
          ? `${escapeHtml(t("team.accepted_on"))} ${escapeHtml(day(c.used_at))}`
          : `${escapeHtml(t(c.status === "expired" ? "team.expired_on" : "team.expires_on"))} ${escapeHtml(day(c.expires_at))}`;
        const regenerate = c.status === "accepted" ? "" : `<button type="button" class="c-lnk" data-invite-id="${escapeHtml(c.id)}" onclick="generateTeamInvite(this.dataset.inviteId)">${escapeHtml(t("team.regenerate"))}</button>`;
        const revoke = c.status === "active" ? `<button type="button" class="c-lnk c-lnk-danger" data-invite-id="${escapeHtml(c.id)}" onclick="revokeTeamInvite(this.dataset.inviteId)">${escapeHtml(t("team.revoke"))}</button>` : "";
        return `
            <div class="c-mini">
              <div class="c-mini-main">
                <div class="c-mini-t">${escapeHtml(c.email || "\u2014")} <span class="c-chip c-chip-${chip}">${escapeHtml(t(label))}</span></div>
                <div class="c-mini-s">${escapeHtml(t(c.role === "VIEWER" ? "team.role_viewer" : c.role === "OWNER" ? "team.role_owner" : "team.role_member"))} · ${escapeHtml(t("team.created_on"))} ${escapeHtml(day(c.created_at))} · ${finished}</div>
                <div class="c-mini-s c-mono">${escapeHtml(c.hint ? "\u2026" + c.hint : "\u2014")}</div>
              </div>
              ${regenerate}
              ${revoke}
            </div>`;
      }

      async function loadCodes() {
        try {
          const res = await authFetch(`${API}/api/user/invite-codes`, {
            credentials: "include",
          });
          if (!res.ok) throw new Error();
          const data = await res.json();
          const list = document.getElementById("codes-list-container");
          if (!data.invites.length) {
            list.innerHTML = `<p class="c-hint">${escapeHtml(t("team.empty"))}</p>`;
            return;
          }
          list.innerHTML = data.invites.map(teamInviteRow).join("");
        } catch (e) {
          showToast(t("team.err_load"), "error");
        }
      }

      function copyDeepLink() {
        navigator.clipboard.writeText(
          document.getElementById("deep-link-input").value,
        );
        showToast(t("toast.link_copied"), "success");
      }
