/* The Cabinet's consents (decisions/consent_records_and_legal_pages.md): the Terms & Privacy sheet on entry, the Gmail
   and Drive sheets before a connect, and the Settings row "Data & privacy". The server holds the truth: a connect
   without a current consent is refused and returns here as ?consent=<connector kind>.
   Loaded after cabinet-sections.js (renderModal, closeModal, escapeHtml, showToast, authFetch, API, t) and
   cabinet-settings.js (loadConnectors, setSettingsValue); the plain scripts share one global scope, so nothing here
   runs at load time but one click listener.
   The indentation is the old inline script's, kept on purpose: the text tests find functions by it. */
      /* ── Consents ─────────────────────────────────────── */
      let _consents = null;            // GET /api/consents: kind -> {current_version, accepted_version, accepted_at, current, position, connectors}
      let _consentPending = null;      // the sheet on screen: {kind, href} (href "" = an agreement only, no connect)
      const _consentOffered = new Set();   // sheets already offered on this page load: each shows once

      async function loadConsents() {
        try {
          const res = await authFetch(`${API}/api/consents`, { credentials: "include" });
          if (!res.ok) throw new Error();
          _consents = await res.json();
        } catch {
          _consents = null;   // unknown: no sheet is offered unasked, and a connect click still asks
        }
        renderDataPrivacy();
        return _consents;
      }

      function consentIsCurrent(kind) {
        return !!(_consents && _consents[kind] && _consents[kind].current);
      }

      // The consent a connector kind needs, as the server says ("" when none, or when the consents are unknown).
      function consentForConnector(connectorKind) {
        return Object.keys(_consents || {}).find((kind) => _consents[kind].connectors.includes(connectorKind)) || "";
      }

      // The consent of the connector an integration is offered by here ("" when none).
      async function consentForIntegration(integration) {
        const connector = (await loadConnectors()).find((c) => c.integration === integration);
        return connector ? consentForConnector(connector.kind) : "";
      }

      function consentDate(iso) {
        return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
      }

      // Settings → More → Data & privacy: the collapsed value is the date the terms were accepted; the body lists each text.
      function renderDataPrivacy() {
        const terms = _consents && _consents.terms;
        const accepted = terms && terms.current ? t("consent.accepted_on").replace("{date}", consentDate(terms.accepted_at)) : "";
        setSettingsValue("settings-data-value", _consents ? accepted || t("consent.not_accepted") : "");
        const list = document.getElementById("data-consents");
        if (!list) return;
        list.innerHTML = !_consents ? "" : Object.keys(_consents).sort((a, b) => _consents[a].position - _consents[b].position).map((kind) => {
          const c = _consents[kind];
          const status = c.current ? t("consent.accepted_on").replace("{date}", consentDate(c.accepted_at)) : t("consent.not_accepted");
          return `<div class="c-mini"><div class="c-mini-main"><div class="c-mini-t">${escapeHtml(t("consent.kind_" + kind))}</div><div class="c-mini-s">${escapeHtml(status)}</div></div></div>`;
        }).join("");
      }

      function consentLinks() {
        return `<a href="/privacy" target="_blank" rel="noopener noreferrer">${escapeHtml(t("consent.privacy_policy"))}</a>`;
      }

      // The sheet of one consent. `href` is where "Agree & connect" goes after the consent is saved; "" asks for the
      // agreement alone (Accept on entry, Agree for a connection that already exists).
      function showConsentSheet(kind, href) {
        _consentPending = { kind, href };
        let title, body;
        if (kind === "terms") {
          title = t("consent.terms_title");
          body = `<p>${escapeHtml(t("consent.terms_text"))}</p>
            <p class="c-hint">${consentLinks()} · <a href="/terms" target="_blank" rel="noopener noreferrer">${escapeHtml(t("consent.terms_link"))}</a></p>`;
        } else {
          title = t(`consent.${kind}_title`);
          const points = [];
          while (t(`consent.${kind}_b${points.length + 1}`) !== `consent.${kind}_b${points.length + 1}`) points.push(points.length + 1);
          const choice = kind === "drive" && href ? `<label class="c-radio"><input type="checkbox" id="consent-transcribe"> ${escapeHtml(t("consent.transcribe_label"))}</label>
            <p class="c-hint">${escapeHtml(t("consent.transcribe_hint"))}</p>` : "";
          body = `<ul class="c-ol">${points.map((n) => `<li>${escapeHtml(t(`consent.${kind}_b${n}`))}</li>`).join("")}</ul>
            ${choice}<p class="c-hint">${consentLinks()}</p>`;
        }
        const agree = kind === "terms" ? t("consent.accept") : href ? t("consent.agree_connect") : t("consent.agree");
        const cancel = kind !== "terms" && href ? `<button type="button" class="c-btn c-sec" onclick="closeModal()">${escapeHtml(t("consent.cancel"))}</button>` : "";
        renderModal("consent", escapeHtml(title), body,
          `${cancel}<button type="button" class="c-btn c-pri" id="consent-agree" onclick="agreeConsent()">${escapeHtml(agree)}</button>`);
      }

      // Saves the consent of the open sheet (a connect re-asks each time; the save is skipped while it is current),
      // then goes on to the connect, or closes.
      async function agreeConsent() {
        const pending = _consentPending;
        if (!pending) return;
        const button = document.getElementById("consent-agree");
        if (button) button.disabled = true;
        const transcribe = !!(document.getElementById("consent-transcribe") || {}).checked;
        if (!consentIsCurrent(pending.kind)) {
          try {
            const version = _consents && _consents[pending.kind] ? _consents[pending.kind].current_version : "";
            const res = await authFetch(`${API}/api/consents/${encodeURIComponent(pending.kind)}`, {
              method: "POST",
              credentials: "include",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ version }),
            });
            if (!res.ok) throw new Error();
          } catch {
            if (button) button.disabled = false;
            showToast(t("consent.failed"), "error");
            return;
          }
          await loadConsents();
        }
        _consentPending = null;
        if (pending.href) {
          window.location.href = pending.kind === "drive" && transcribe
            ? `${pending.href}${pending.href.includes("?") ? "&" : "?"}transcribe=1` : pending.href;
          return;
        }
        closeModal();
        setTimeout(showNextConsent, 350);   // after the modal's close transition
      }

      // The connect buttons: the sheet always comes first (the drive one carries the transcription choice).
      function connectWithConsent(kind, href) {
        showConsentSheet(kind, href);
      }

      // The mail Connect is a plain link (it still works without this script: the server then sends the user back for
      // the consent); the click is taken here to show the sheet first. A reconnect of a held credential is left alone.
      document.addEventListener("click", (event) => {
        const link = event.target.closest ? event.target.closest("#gmail-container a[href^='/auth/connect/']") : null;
        if (!link || link.getAttribute("href").includes("credential=")) return;
        const consent = consentForConnector(decodeURIComponent(link.getAttribute("href").slice("/auth/connect/".length).split("?")[0]));
        if (!consent) return;   // consents unknown or none needed: the link goes on, and the server decides
        event.preventDefault();
        connectWithConsent(consent, link.getAttribute("href"));
      });

      // The sheets owed without a click: the terms on entry, and Agree for a connection that exists without a current
      // consent. One at a time, each once per page load.
      const _consentQueue = [];

      function offerConsent(kind) {
        if (!kind || !_consents || consentIsCurrent(kind) || _consentOffered.has(kind)) return;
        _consentOffered.add(kind);
        _consentQueue.push(kind);
        showNextConsent();
      }

      function showNextConsent() {
        if (!_consentQueue.length || document.querySelector(".modal-overlay")) return;
        showConsentSheet(_consentQueue.shift(), "");
      }

      // ?consent=<connector kind>: a connect the server refused for want of a consent opens that consent's sheet.
      async function openConsentFromAddress(qs) {
        const kind = qs.get("consent");
        if (!kind) return false;
        const connector = (await loadConnectors()).find((c) => c.kind === kind);
        if (!connector) return false;
        const consent = consentForConnector(connector.kind);
        if (!consent) return false;
        const base = `/auth/connect/${encodeURIComponent(connector.kind)}`;
        showConsentSheet(consent, connector.integration === "drive" ? `${base}?intent=add` : base);
        _consentOffered.add(consent);
        return true;
      }

      // On entry: the connect the server sent back, else the terms when not accepted at their current version.
      async function enterConsents(qs) {
        await loadConsents();
        if (await openConsentFromAddress(qs)) return;
        offerConsent("terms");
      }

      /* ── Data export (GET /api/user/export, closed by the facts PIN) ───────────────────── */
      let _exportBusy = false;

      const EXPORT_PASSPHRASE_MIN = 12;     // PASSPHRASE_MIN_LENGTH of src/domain/user_data_export.py
      let _exportPassphrase = null;         // in memory only, for the PIN retry of an encrypted download; then dropped

      function exportFileName(res, fallback) {
        const m = /filename="?([^";]+)"?/.exec(res.headers.get("Content-Disposition") || "");
        return m ? m[1] : (fallback || "alek-export.zip");
      }

      function passphraseLength(value) {
        return [...value].length;
      }

      async function exportIsLocked(res) {
        try { return (await res.clone().json()).error === "facts_locked"; } catch { return false; }
      }

      // Downloads the ZIP through a temporary link. A locked session (403 facts_locked) asks for the PIN, then the
      // download runs once more (`retried`); the button is disabled and reads "Preparing…" meanwhile.
      async function downloadMyData(retried) {
        const button = document.getElementById("data-export-btn");
        if (_exportBusy) return;
        _exportBusy = true;
        button.disabled = true;
        button.textContent = t("data.export_preparing");
        try {
          const res = await authFetch(`${API}/api/user/export`, { credentials: "include" });
          if (res.status === 403 && !retried && await exportIsLocked(res)) { askExportPin(); return; }
          if (!res.ok) throw new Error("export failed");
          const url = URL.createObjectURL(await res.blob());
          const link = document.createElement("a");
          link.href = url;
          link.download = exportFileName(res);
          document.body.appendChild(link);
          link.click();
          link.remove();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
        } catch {
          showToast(t("data.export_failed"), "error");
        } finally {
          _exportBusy = false;
          button.disabled = false;
          button.textContent = t("data.export_btn");
        }
      }

      // "Download my data": the dialog asks for a passphrase; the plain download stays as the second choice.
      function askExportPassphrase() {
        if (_exportBusy) return;
        renderModal("export-enc", escapeHtml(t("data.enc_title")),
          `<p class="c-hint">${escapeHtml(t("data.enc_desc"))}</p>
          <input id="export-pass-input" type="text" autocomplete="off" autocapitalize="off" spellcheck="false" class="c-input"
            oninput="exportPassphraseChanged()" aria-label="${escapeHtml(t("data.enc_label"))}">
          <div class="c-btns">
            <button type="button" class="c-btn c-sec" onclick="generateExportPassphrase()">${escapeHtml(t("data.enc_generate"))}</button>
            <button type="button" class="c-btn c-sec" onclick="copyExportPassphrase()">${escapeHtml(t("data.enc_copy"))}</button>
          </div>
          <p class="c-hint">${escapeHtml(t("data.enc_min").replace("{min}", String(EXPORT_PASSPHRASE_MIN)))}</p>
          <p class="c-hint">${escapeHtml(t("data.enc_warning"))}</p>`,
          `<div class="c-btns c-btns-col">
            <button type="button" class="c-btn c-pri" id="export-enc-btn" disabled onclick="startEncryptedDownload()">${escapeHtml(t("data.enc_download_btn"))}</button>
            <button type="button" class="c-btn c-sec" onclick="closeModal(); downloadMyData()">${escapeHtml(t("data.enc_plain_btn"))}</button>
            <button type="button" class="c-lnk" onclick="closeModal()">${escapeHtml(t("platform.cancel"))}</button>
          </div>`);
      }

      function exportPassphraseChanged() {
        const input = document.getElementById("export-pass-input");
        document.getElementById("export-enc-btn").disabled = passphraseLength(input.value) < EXPORT_PASSPHRASE_MIN;
      }

      function generateExportPassphrase() {
        document.getElementById("export-pass-input").value = agePassphrase();
        exportPassphraseChanged();
      }

      function copyExportPassphrase() {
        const value = document.getElementById("export-pass-input").value;
        if (!value || !navigator.clipboard) return;
        navigator.clipboard.writeText(value).then(() => showToast(t("data.enc_copied"), "success"), () => {});
      }

      function startEncryptedDownload() {
        const value = document.getElementById("export-pass-input").value;
        if (passphraseLength(value) < EXPORT_PASSPHRASE_MIN) return;
        _exportPassphrase = value;
        closeModal();
        downloadEncrypted(false);
      }

      // The same download through POST /api/user/export/encrypted; the file is the server's .zip.age. A locked
      // session keeps the passphrase for the one retry after the PIN; every other end drops it.
      async function downloadEncrypted(retried) {
        const button = document.getElementById("data-export-btn");
        if (_exportBusy || _exportPassphrase === null) return;
        _exportBusy = true;
        button.disabled = true;
        button.textContent = t("data.export_preparing");
        let keep = false;
        try {
          const res = await authFetch(`${API}/api/user/export/encrypted`, {
            method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ passphrase: _exportPassphrase }) });
          if (res.status === 403 && !retried && await exportIsLocked(res)) { keep = true; askExportPin(); return; }
          if (!res.ok) {
            let error = "";
            try { error = (await res.json()).error; } catch { error = ""; }
            showToast(t(error === "weak_passphrase" || error === "bad_passphrase" ? "data.enc_weak" : "data.export_failed"), "error");
            return;
          }
          const url = URL.createObjectURL(await res.blob());
          const link = document.createElement("a");
          link.href = url;
          link.download = exportFileName(res, `alek-export-${new Date().toISOString().slice(0, 10)}.zip.age`);
          document.body.appendChild(link);
          link.click();
          link.remove();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
        } catch {
          showToast(t("data.export_failed"), "error");
        } finally {
          if (!keep) _exportPassphrase = null;
          _exportBusy = false;
          button.disabled = false;
          button.textContent = t("data.export_btn");
        }
      }

      function cancelExportPin() {
        _exportPassphrase = null;
        closeModal();
      }

      // The Memory gate's unlock (POST /api/user/facts-pin/unlock) in a dialog; a right code opens Memory on this
      // session too and the download runs again.
      function askExportPin() {
        renderModal("export-pin", escapeHtml(t("pin.title")),
          `<p class="c-hint">${escapeHtml(t("data.export_pin_desc"))}</p>
          <input id="export-pin-input" type="password" inputmode="numeric" pattern="[0-9]*" maxlength="4" autocomplete="off" class="c-input c-mem-pin"
            onkeydown="if (event.key === 'Enter') unlockForExport();" aria-label="${escapeHtml(t("pin.title"))}">
          <p id="export-pin-error" role="alert" class="c-mem-error"></p>`,
          `<button type="button" class="c-btn c-sec" onclick="cancelExportPin()">${escapeHtml(t("platform.cancel"))}</button>
          <button type="button" class="c-btn c-pri" onclick="unlockForExport()">${escapeHtml(t("pin.unlock"))}</button>`);
      }

      async function unlockForExport() {
        const input = document.getElementById("export-pin-input");
        const r = await pinRequest("POST", "/unlock", { pin: input.value });
        input.value = "";
        if (r.status === 423) { _exportPassphrase = null; closeModal(); onAccountLocked(); return; }
        if (!r.ok) {
          document.getElementById("export-pin-error").textContent = pinErrorText(r.data);
          return;
        }
        factsPin = { ...factsPin, has_pin: true, unlocked: true };
        closeModal();
        if (_exportPassphrase !== null) { await downloadEncrypted(true); return; }
        await downloadMyData(true);
      }


      /* ── Index restore: the ZIP is read here (cabinet-zip.js) and sent in batches to POST /api/user/import/batch,
         closed by the facts PIN. The server keeps nothing between batches; this run keeps the file, how many batches
         were answered and the summed counts, so a PIN asked mid-way resumes from the batch that was refused. ── */
      let _importBusy = false;
      let _importRun = null;    // { file, opened (an encrypted archive's open result, memory only), parts (the user's choice), sent, totals }
      let _importPending = null;   // the encrypted file waiting for its passphrase

      function pickImportArchive() {
        if (_importBusy) return;
        document.getElementById("data-import-input").click();
      }

      function importReason(reason) {
        return t(`data.import_reason.${reason}`);
      }

      function emptyImportTotals() {
        const part = () => ({ imported: 0, present: 0, invalid: 0, skipped: null, skipped_counts: {} });
        return { facts: part(), confirmed_people: part(), profile_answers: part(), mail: part(), mail_state: part(),
                 transcripts: part(), drives: [] };
      }

      function addImportSkips(into, reason, n) {
        if (n) into.skipped_counts[reason] = (into.skipped_counts[reason] || 0) + n;
      }

      // One batch's answer added to the run's totals: counts summed, the first whole-part skip kept.
      function addImportAnswer(totals, part, answer) {
        const into = totals[part], got = answer[part];
        into.imported += got.imported;
        into.present += got.present;
        into.invalid += got.invalid;
        if (got.skipped && !into.skipped) into.skipped = got.skipped;
        for (const [reason, n] of Object.entries(got.skipped_counts || {})) addImportSkips(into, reason, n);
        if (part === "transcripts" && answer.drives && answer.drives.length) totals.drives = answer.drives;
      }

      // What became of one of memory's two documents (the confirmed people list, the profile answers).
      function importDocState(into) {
        if (into.imported) return t("data.restore_doc_restored");
        if (into.present) return t("data.restore_doc_present");
        if (into.invalid) return t("data.restore_doc_invalid");
        return t("data.restore_doc_missing");
      }

      // The summed counts, one sentence per selected part: restored, already there, left out (with the reasons), not valid.
      // The memory line also says what became of the confirmed people list and the profile answers.
      function importSummary(totals, parts) {
        const lines = [];
        for (const part of ["facts", "mail", "transcripts"]) {
          if (!parts.includes(part)) continue;
          const into = totals[part];
          const name = t(`data.restore_part_${part}`);
          if (into.skipped && !into.imported) {
            lines.push(t("data.restore_sum_not").replace("{part}", name).replace("{reason}", importReason(into.skipped)));
            continue;
          }
          const present = into.present + (part === "mail" ? totals.mail_state.present : 0);
          const reasons = Object.entries(into.skipped_counts).sort((x, y) => y[1] - x[1]);
          const left = reasons.reduce((sum, [, n]) => sum + n, 0);
          let line = t("data.restore_sum_line").replace("{part}", name).replace("{imported}", String(into.imported))
            .replace("{present}", String(present)).replace("{skipped}", String(left)).replace("{invalid}", String(into.invalid));
          if (left) {
            line += " " + t("data.restore_sum_why").replace("{reasons}",
              reasons.map(([reason, n]) => `${importReason(reason)} (${n})`).join(", "));
          }
          if (part === "facts") {
            line += " " + t("data.restore_sum_memory_docs").replace("{people}", importDocState(totals.confirmed_people))
              .replace("{answers}", importDocState(totals.profile_answers));
          }
          lines.push(line);
        }
        return lines.join(" ");
      }

      function importRefusalText(error) {
        if (error === "too_large") return t("data.import_too_large");
        if (error === "bad_format") return t("data.import_bad_format");
        if (error === "wrong_user" || error === "wrong_account") return t("data.import_wrong_owner");
        return t("data.import_failed");
      }

      function showImportProgress(fraction) {
        document.getElementById("data-import-hint").textContent =
          t("data.import_progress").replace("{percent}", String(Math.floor(fraction * 100)));
      }

      // Reads the chosen ZIP and posts its batches one after another. A locked session (403 facts_locked) asks for the
      // PIN and `resume` starts again from the batch that was refused (the ones answered are read past, not re-sent);
      // a part the server left out whole (another mailbox, a window open) sends no more of its batches. The button is
      // disabled and the hint shows the progress meanwhile.
      async function restoreFromArchive(resume) {
        const input = document.getElementById("data-import-input");
        const picked = resume && _importRun ? _importRun.file : (input.files && input.files[0]);
        input.value = "";
        if (!picked || _importBusy) return;
        if (!resume && await ageIsEncrypted(picked)) { askImportPassphrase(picked); return; }
        if (!resume || !_importRun) _importRun = { file: picked, opened: null, parts: null, sent: 0, totals: emptyImportTotals() };
        const run = _importRun;
        const file = run.opened ? new AgeBlobView(picked, run.opened, ageFetch) : picked;   // what the reader reads
        if (!run.parts) { await offerImportChoice(run, file); return; }     // nothing is sent before the user chose
        const button = document.getElementById("data-import-btn");
        _importBusy = true;
        button.disabled = true;
        button.textContent = t("data.import_working");
        let index = 0;
        try {
          for await (const request of importRequests(file, showImportProgress, run.parts)) {
            if (index++ < run.sent) continue;
            const into = run.totals[request.part];
            addImportSkips(into, "too_large", request.oversized);
            if (!request.body || (into.skipped && request.part !== "mail_state")) { run.sent++; continue; }
            const res = await authFetch(`${API}/api/user/import/batch`, {
              method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
              body: JSON.stringify(request.body) });
            if (res.status === 403 && await exportIsLocked(res)) { askImportPin(); return; }
            let answer = null;
            try { answer = await res.json(); } catch { answer = null; }
            if (res.status === 503 && answer && answer.error === "embedding_unavailable") {
              _importRun = null;          // nothing of this batch was written; the same restore run again continues
              const stopped = t("data.restore_embedding_unavailable").replace("{summary}", importSummary(run.totals, run.parts));
              showToast(stopped, "error");
              document.getElementById("data-import-hint").textContent = stopped;
              return;
            }
            if (!res.ok || !answer || !answer[request.part]) {
              _importRun = null;
              const error = answer && answer.error;
              const ownerParts = (error === "wrong_user" || error === "wrong_account")
                && run.totals.facts.imported + run.totals.facts.present > 0;
              showToast(ownerParts ? t("data.restore_other_owner_parts") : importRefusalText(error), ownerParts ? "success" : "error");
              document.getElementById("data-import-hint").textContent =
                ownerParts ? `${importSummary(run.totals, run.parts)} ${t("data.restore_other_owner_parts")}` : t("data.import_hint");
              return;
            }
            addImportAnswer(run.totals, request.part, answer);
            run.sent++;
          }
          const summary = importSummary(run.totals, run.parts);
          document.getElementById("data-import-hint").textContent = summary;
          showToast(summary, "success");
          _importRun = null;
        } catch (e) {
          _importRun = null;
          showToast(e && e.name === "AgeRefusal"
            ? t(e.code === "cannot_decrypt" ? "data.restore_cannot_decrypt" : "data.import_failed")
            : t("data.import_bad_format"), "error");
          document.getElementById("data-import-hint").textContent = t("data.import_hint");
        } finally {
          _importBusy = false;
          button.disabled = false;
          button.textContent = t("data.import_btn");
        }
      }

      // The page's fetch for the decrypt routes (the archive view calls it with a path).
      function ageFetch(path, init) {
        return authFetch(`${API}${path}`, { credentials: "include", ...init });
      }

      // An encrypted archive: the passphrase goes to the server with the file's head; the answer holds the payload
      // key, kept in `_importRun` for this run only. The server decrypts in slices; the browser never does.
      function askImportPassphrase(file) {
        _importPending = file;
        renderModal("import-pass", escapeHtml(t("data.restore_open_title")),
          `<p class="c-hint">${escapeHtml(t("data.restore_passphrase_desc"))}</p>
          <input id="import-pass-input" type="password" autocomplete="off" class="c-input"
            onkeydown="if (event.key === 'Enter') openEncryptedArchive();" aria-label="${escapeHtml(t("data.enc_label"))}">
          <p id="import-pass-error" role="alert" class="c-mem-error"></p>`,
          `<button type="button" class="c-btn c-sec" onclick="_importPending = null; closeModal()">${escapeHtml(t("platform.cancel"))}</button>
          <button type="button" class="c-btn c-pri" onclick="openEncryptedArchive()">${escapeHtml(t("data.restore_open_btn"))}</button>`);
      }

      async function openEncryptedArchive() {
        const input = document.getElementById("import-pass-input");
        const error = document.getElementById("import-pass-error");
        const file = _importPending;
        if (!input || !input.value || !file) return;
        let opened;
        try {
          opened = await ageOpen(file, input.value, ageFetch);
        } catch (e) {
          error.textContent = t(e && e.code === "cannot_decrypt" ? "data.restore_cannot_decrypt" : "data.import_failed");
          return;
        }
        input.value = "";
        _importPending = null;
        closeModal();
        _importRun = { file, opened, parts: null, sent: 0, totals: emptyImportTotals() };
        await restoreFromArchive(true);
      }

      // The choice of what to restore: the archive's manifest says what it holds and whose it is; the dialog shows a
      // row for each part with records. Mail and transcripts start checked, memory (the facts, with the confirmed people
      // list and the profile answers) never does; an archive of another account offers memory only. The run goes on in
      // `startImportChoice`.
      function restoreChoiceRow(part, count, checked, disabled, extra) {
        const cons = extra ? `<ul class="c-hint">${extra.map((k) => `<li>${escapeHtml(t(k))}</li>`).join("")}</ul>` : "";
        return `<div class="c-field">
          <label class="c-radio"><input type="checkbox" id="restore-pick-${part}" onchange="restoreChoiceChanged()"${checked ? " checked" : ""}${disabled ? " disabled" : ""}>
            <b>${escapeHtml(t(`data.restore_choice_${part}`).replace("{count}", String(count)))}</b></label>
          <p class="c-hint">${escapeHtml(t(`data.restore_choice_${part}_desc`))}</p>${cons}</div>`;
      }

      async function offerImportChoice(run, file) {
        let overview;
        try {
          overview = await archiveOverview(file);
        } catch (e) {
          _importRun = null;
          showToast(e && e.name === "AgeRefusal"
            ? t(e.code === "cannot_decrypt" ? "data.restore_cannot_decrypt" : "data.import_failed")
            : t("data.import_bad_format"), "error");
          return;
        }
        const { manifest, counts } = overview;
        const other = manifest.user_id !== currentUser.user.user_id || manifest.account_id !== currentUser.account.account_id;
        const rows = [];
        if (counts.mail) rows.push(restoreChoiceRow("mail", counts.mail, !other, other));
        if (counts.transcripts) rows.push(restoreChoiceRow("transcripts", counts.transcripts, !other, other));
        const note = other && (counts.mail || counts.transcripts)
          ? `<p class="c-hint">${escapeHtml(t("data.restore_choice_other_account"))}</p>` : "";
        if (counts.facts) {
          rows.push(restoreChoiceRow("facts", counts.facts, false, false,
            ["data.restore_choice_facts_cons_1", "data.restore_choice_facts_cons_2", "data.restore_choice_facts_cons_3",
             "data.restore_choice_facts_cons_4"]));
        }
        if (!rows.length) {
          _importRun = null;
          showToast(t("data.restore_choice_none"), "error");
          return;
        }
        const when = new Date(manifest.exported_at);
        const date = isNaN(when) ? String(manifest.exported_at || "") : when.toLocaleDateString(_currentLang, { dateStyle: "medium" });
        _importRun = run;
        renderModal("import-choice", escapeHtml(t("data.restore_choice_title").replace("{date}", date)),
          note + `<div class="c-radios">${rows.join("")}</div>`,
          `<button type="button" class="c-btn c-sec" onclick="cancelImportPin()">${escapeHtml(t("platform.cancel"))}</button>
          <button type="button" class="c-btn c-pri" id="restore-choice-go" disabled onclick="startImportChoice()">${escapeHtml(t("data.restore_choice_go"))}</button>`);
        restoreChoiceChanged();
      }

      function pickedImportParts() {
        return ["facts", "mail", "transcripts"].filter((p) => {
          const box = document.getElementById(`restore-pick-${p}`);
          return box && box.checked && !box.disabled;
        });
      }

      function restoreChoiceChanged() {
        document.getElementById("restore-choice-go").disabled = pickedImportParts().length === 0;
      }

      async function startImportChoice() {
        const parts = pickedImportParts();
        if (!parts.length || !_importRun) return;
        _importRun.parts = parts;
        closeModal();
        await restoreFromArchive(true);
      }

      function cancelImportPin() {
        _importRun = null;
        closeModal();
      }

      function askImportPin() {
        renderModal("import-pin", escapeHtml(t("pin.title")),
          `<p class="c-hint">${escapeHtml(t("data.import_pin_desc"))}</p>
          <input id="import-pin-input" type="password" inputmode="numeric" pattern="[0-9]*" maxlength="4" autocomplete="off" class="c-input c-mem-pin"
            onkeydown="if (event.key === 'Enter') unlockForImport();" aria-label="${escapeHtml(t("pin.title"))}">
          <p id="import-pin-error" role="alert" class="c-mem-error"></p>`,
          `<button type="button" class="c-btn c-sec" onclick="cancelImportPin()">${escapeHtml(t("platform.cancel"))}</button>
          <button type="button" class="c-btn c-pri" onclick="unlockForImport()">${escapeHtml(t("pin.unlock"))}</button>`);
      }

      async function unlockForImport() {
        const input = document.getElementById("import-pin-input");
        const r = await pinRequest("POST", "/unlock", { pin: input.value });
        input.value = "";
        if (r.status === 423) { closeModal(); onAccountLocked(); return; }
        if (!r.ok) {
          document.getElementById("import-pin-error").textContent = pinErrorText(r.data);
          return;
        }
        factsPin = { ...factsPin, has_pin: true, unlocked: true };
        closeModal();
        await restoreFromArchive(true);
      }
