/* The Inbox tab's Connections block: what puts records into the owner's inbox through the intake door
   (`/inbox-mcp`), one row per connection, each with a Revoke button: the apps connected by OAuth (`kind` "oauth" or
   absent) and the programs given an inbox key (`kind` "key"). One request (GET /api/user/inbox/connections) gives
   `{connections: [...], key_boxes?: [...]}`; an app's row shows its name, a key's row the owner's label, then which inbox
   it puts into in words (`box_name`, localized by the server), when it was connected or created and when it was last
   active or used. Revoke asks first (DELETE /api/user/inbox/connections/<grant_id>, either kind); any answer reads the
   list again.
   The "New key" form (shown when `key_boxes` is not empty): an inbox and a name; POST /api/user/inbox/connections gives
   the raw key, shown once with a Copy button until Done, and kept in this page only.
   Behind the same facts PIN gate as the notes (`factsFetch`, `loadFactsPin`, `ownerInboxLocked` are in cabinet-memory.js
   and cabinet-inbox.js); while the tab is locked the block stays empty. Loaded after cabinet-inbox.js. */
      let inboxConnections = [],
        inboxKeyBoxes = [],
        inboxKeyMinted = null,
        inboxConnectionsLoaded = false,
        inboxConnectionsFailed = false,
        inboxConnectionsBusy = false;

      async function enterInboxConnections() {
        inboxKeyMinted = null;
        await loadFactsPin();
        if (_activeSection !== "inbox" || ownerInboxLocked()) return;
        loadInboxConnections();
      }

      async function loadInboxConnections() {
        inboxConnectionsFailed = false;
        try {
          const res = await factsFetch(`${API}/api/user/inbox/connections`, { credentials: "include" });
          if (res.ok) {
            const body = await res.json();
            inboxConnections = body.connections || [];
            inboxKeyBoxes = body.key_boxes || [];
            inboxConnectionsLoaded = true;
          } else if (res.status !== 403) {
            inboxConnectionsFailed = true;
          }
        } catch {
          inboxConnectionsFailed = true;
        }
        renderInboxConnections();
      }

      function inboxConnectionDay(iso) {
        return new Date(iso).toLocaleDateString(_currentLang, { dateStyle: "medium" });
      }

      function inboxConnectionHtml(c) {
        const isKey = c.kind === "key";
        const puts = t("inbox.conn.puts").replace("{box}", String(c.box_name || "").toLocaleLowerCase(_currentLang));
        let meta;
        if (isKey) {
          const created = c.granted_at ? t("inbox.key.created").replace("{date}", inboxConnectionDay(c.granted_at)) : "";
          const used = c.last_active ? t("inbox.key.used").replace("{date}", inboxConnectionDay(c.last_active)) : t("inbox.key.never");
          meta = [t("inbox.key.kind"), puts, created, used];
        } else {
          const connected = c.granted_at ? t("inbox.conn.connected").replace("{date}", inboxConnectionDay(c.granted_at)) : "";
          const active = c.last_active ? t("inbox.conn.active").replace("{date}", inboxConnectionDay(c.last_active)) : t("inbox.conn.never");
          meta = [puts, connected, active];
        }
        const title = isKey ? c.label : c.client_name;
        return `<div class="c-mini">
          <div class="c-mini-main"><div class="c-mini-t">${escapeHtml(title)}</div><div class="c-mini-s">${escapeHtml(meta.filter(Boolean).join(" · "))}</div></div>
          <button type="button" class="c-lnk c-lnk-danger" data-grant="${escapeHtml(c.grant_id)}" data-kind="${isKey ? "key" : "oauth"}" onclick="revokeInboxConnection(this.dataset.grant, this.dataset.kind)">${escapeHtml(t("inbox.conn.revoke"))}</button>
        </div>`;
      }

      // The key just minted: shown once, until Done; it lives in this variable only.
      function inboxKeyMintedHtml() {
        if (!inboxKeyMinted) return "";
        return `<div class="c-box">
          <div class="c-box-title">${escapeHtml(inboxKeyMinted.label)}</div>
          <p class="c-hint">${escapeHtml(t("inbox.key.once"))}</p>
          <div class="c-mono" id="inbox-key-value">${escapeHtml(inboxKeyMinted.key)}</div>
          <div class="c-btns">
            <button type="button" class="c-btn c-pri" onclick="copyInboxKey()">${escapeHtml(t("inbox.key.copy"))}</button>
            <button type="button" class="c-btn c-sec" onclick="clearMintedInboxKey()">${escapeHtml(t("inbox.key.done"))}</button>
          </div>
        </div>`;
      }

      function inboxKeyFormHtml() {
        if (!inboxKeyBoxes.length) return "";
        const options = inboxKeyBoxes.map((b) => `<option value="${escapeHtml(b.box)}">${escapeHtml(b.box_name)}</option>`).join("");
        return `<div class="c-box">
          <div class="c-box-title">${escapeHtml(t("inbox.key.new"))}</div>
          <p class="c-hint">${escapeHtml(t("inbox.key.hint"))}</p>
          <div class="c-field">
            <label for="inbox-key-box">${escapeHtml(t("inbox.key.box"))}</label>
            <select id="inbox-key-box" class="c-input c-input-sm">${options}</select>
          </div>
          <div class="c-field">
            <label for="inbox-key-label">${escapeHtml(t("inbox.key.label"))}</label>
            <input id="inbox-key-label" class="c-input" maxlength="60" autocomplete="off" placeholder="${escapeHtml(t("inbox.key.label_placeholder"))}" />
          </div>
          <div class="c-btns">
            <button type="button" class="c-btn c-pri" onclick="mintInboxKey()">${escapeHtml(t("inbox.key.create"))}</button>
          </div>
        </div>`;
      }

      function renderInboxConnections() {
        const holder = document.getElementById("owner-inbox-connections");
        if (ownerInboxLocked() || (!inboxConnectionsLoaded && !inboxConnectionsFailed)) {
          holder.innerHTML = "";
          return;
        }
        const head = `<h2 class="c-glabel">${escapeHtml(t("inbox.conn.title"))}</h2><p class="c-hint">${escapeHtml(t("inbox.conn.hint"))}</p>`;
        let body;
        if (inboxConnectionsFailed && !inboxConnectionsLoaded) body = `<p class="c-hint">${escapeHtml(t("inbox.conn.load_failed"))}</p>`;
        else if (!inboxConnections.length) body = `<p class="c-hint">${escapeHtml(t("inbox.conn.empty"))}</p>`;
        else body = `<div class="c-stack">${inboxConnections.map(inboxConnectionHtml).join("")}</div>`;
        holder.innerHTML = head + body + inboxKeyMintedHtml() + inboxKeyFormHtml();
      }

      // Revoke: asks first; any answer reads the list again (the list is the truth).
      async function revokeInboxConnection(grantId, kind) {
        if (inboxConnectionsBusy) return;
        if (!confirm(kind === "key" ? t("inbox.key.confirm") : t("inbox.conn.confirm"))) return;
        inboxConnectionsBusy = true;
        try {
          const res = await factsFetch(`${API}/api/user/inbox/connections/${encodeURIComponent(grantId)}`, {
            method: "DELETE",
            credentials: "include",
          });
          if (res.ok) showToast(t("inbox.conn.revoked"), "success");
          else if (res.status !== 403) showToast(t("inbox.conn.failed"), "error");
        } catch {
          showToast(t("inbox.conn.failed"), "error");
        }
        inboxConnectionsBusy = false;
        if (!ownerInboxLocked()) await loadInboxConnections();
      }

      // Mint: the chosen inbox and the name; the answer's key is shown once, then the list is read again.
      async function mintInboxKey() {
        if (inboxConnectionsBusy) return;
        const box = document.getElementById("inbox-key-box").value;
        const label = document.getElementById("inbox-key-label").value.trim();
        if (!label) {
          showToast(t("inbox.key.err_label"), "error");
          return;
        }
        inboxConnectionsBusy = true;
        try {
          const res = await factsFetch(`${API}/api/user/inbox/connections`, {
            method: "POST",
            credentials: "include",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ box, label }),
          });
          if (res.ok) {
            const minted = await res.json();
            inboxKeyMinted = { key: minted.key, label: minted.label };
          } else if (res.status === 400) {
            const body = await res.json();
            showToast(body.error === "label_invalid" ? t("inbox.key.err_label") : t("inbox.key.err_failed"), "error");
          } else if (res.status !== 403) {
            showToast(t("inbox.key.err_failed"), "error");
          }
        } catch {
          showToast(t("inbox.key.err_failed"), "error");
        }
        inboxConnectionsBusy = false;
        if (!ownerInboxLocked()) await loadInboxConnections();
      }

      function copyInboxKey() {
        if (!inboxKeyMinted || !navigator.clipboard) return;
        navigator.clipboard.writeText(inboxKeyMinted.key).then(() => showToast(t("inbox.key.copied"), "success"), () => {});
      }

      function clearMintedInboxKey() {
        inboxKeyMinted = null;
        renderInboxConnections();
      }
