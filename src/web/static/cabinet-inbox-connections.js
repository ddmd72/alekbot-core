/* The Inbox tab's Connections block: the apps that put records into the owner's inbox through the intake door
   (`/inbox-mcp`), one row per connection, each with a Revoke button. One request (GET /api/user/inbox/connections)
   gives `{connections: [...]}`; a row shows the app's name, which inbox it puts into in words (`box_name`, localized by
   the server), when it was connected and when it was last active. Revoke asks first (DELETE
   /api/user/inbox/connections/<grant_id>); any answer reads the list again.
   Behind the same facts PIN gate as the notes (`factsFetch`, `loadFactsPin`, `ownerInboxLocked` are in cabinet-memory.js
   and cabinet-inbox.js); while the tab is locked the block stays empty. Loaded after cabinet-inbox.js. */
      let inboxConnections = [],
        inboxConnectionsLoaded = false,
        inboxConnectionsFailed = false,
        inboxConnectionsBusy = false;

      async function enterInboxConnections() {
        await loadFactsPin();
        if (_activeSection !== "inbox" || ownerInboxLocked()) return;
        loadInboxConnections();
      }

      async function loadInboxConnections() {
        inboxConnectionsFailed = false;
        try {
          const res = await factsFetch(`${API}/api/user/inbox/connections`, { credentials: "include" });
          if (res.ok) {
            inboxConnections = (await res.json()).connections || [];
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
        const puts = t("inbox.conn.puts").replace("{box}", String(c.box_name || "").toLocaleLowerCase(_currentLang));
        const connected = c.granted_at ? t("inbox.conn.connected").replace("{date}", inboxConnectionDay(c.granted_at)) : "";
        const active = c.last_active ? t("inbox.conn.active").replace("{date}", inboxConnectionDay(c.last_active)) : t("inbox.conn.never");
        const meta = [puts, connected, active].filter(Boolean).join(" · ");
        return `<div class="c-mini">
          <div class="c-mini-main"><div class="c-mini-t">${escapeHtml(c.client_name)}</div><div class="c-mini-s">${escapeHtml(meta)}</div></div>
          <button type="button" class="c-lnk c-lnk-danger" data-grant="${escapeHtml(c.grant_id)}" onclick="revokeInboxConnection(this.dataset.grant)">${escapeHtml(t("inbox.conn.revoke"))}</button>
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
        holder.innerHTML = head + body;
      }

      // Revoke: asks first; any answer reads the list again (the list is the truth).
      async function revokeInboxConnection(grantId) {
        if (inboxConnectionsBusy) return;
        if (!confirm(t("inbox.conn.confirm"))) return;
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
