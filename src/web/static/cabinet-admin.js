/* The system owner's administration area (CONFIG_OVERRIDE_HIERARCHY_RFC §4.7–§4.9, §6.2; CABINET_REDESIGN_RFC §5.1):
   the Administration group of Settings, the view with its System · Accounts · Users control, the two lists, the cards,
   the pending change sets, the review dialog and the actions. Loaded after cabinet-settings.js (it uses its step-up,
   its plural forms and the address Settings was opened with); the plain scripts share one global scope.

   Who sees it: the page learns it from GET /api/admin/probe only (200 for the system owner, 404 for anyone else), never
   from the account role the Team row uses (the shell's isOwner).
   Nothing here saves at once (owner decision 4, the one exception to "switches save at once"): an edit enters a
   pending set; "Review and apply" asks the server to preview the set and shows every change with what it does, old ->
   new, who it reaches, when, its side effects, how to revert it and whether a fresh proof is needed; Apply sends the
   preview's `expected`, so a value that moved since is refused (409) and the review is computed again. The access list
   is its own set with its own apply (one change set writes one document). Actions open the same dialog.
   Every server text is set escaped; ids reach handlers through data- attributes, never inside a handler's code.
   The indentation is the other scripts': the text tests find functions by it. */
      Object.assign(I18N_SELECTORS, {
        "#admin-entry-label": "admin.entry_group",
        "#admin-entry-title": "admin.entry_title",
      });

      const ADMIN_TABS = ["system", "accounts", "users"];
      // The tab whose list or card a target belongs to.
      const ADMIN_TAB_OF = { system: "system", account: "accounts", user: "users" };
      const ADMIN_RESUME_KEY = "alek.pendingAdmin";
      const ADMIN_REVIEW_KINDS = ["settings", "access", "action"];
      const ADMIN_ACTIONS = ["lock", "unlock", "reset_user_cache", "reset_prompt_cache", "rebuild_biography"];
      // The catalogue table: providers by their proper names, tiers in their order; tier1–3 are reserved slots.
      const ADMIN_PROVIDER_NAMES = { anthropic: "Claude", claude: "Claude", gemini: "Gemini", google: "Gemini", grok: "Grok",
        xai: "Grok", openai: "OpenAI" };
      const ADMIN_PROVIDER_ORDER = ["Claude", "Gemini", "Grok", "OpenAI"];
      const ADMIN_TIERS = ["eco", "balanced", "performance", "ultra"];
      const ADMIN_RESERVED_TIERS = ["tier1", "tier2", "tier3"];
      // The account-level biography limits: the user card shows them as one read-only row pointing to the account.
      const ADMIN_BIOGRAPHY_KEYS = ["biographical_cache_limit", "principles_cache_limit"];
      const ADMIN_MEMORY_GROUP = "admin.group.memory";
      // The owner inbox: each user sets his own boxes' schedules in Settings → Inbox, so this area edits the group's
      // system defaults only (owner, 2026-12-17) and a user card shows none of it.
      const ADMIN_INBOX_GROUP = "admin.group.inbox";
      // Voice & limits (S5): the cost alert threshold is an amount in US dollars (SYSTEM and Account cards only).
      const ADMIN_AMOUNT_KEY = "daily_cost_limit";
      // The models tables (CONFIG_OVERRIDE_HIERARCHY_RFC §4.9, S4). The choices mirror the registry (TIER_VALUES,
      // THINKING_EFFORTS of setting_registry.py; a test holds them equal); an agent's providers and models come from its row.
      const ADMIN_TIER_CHOICES = ["eco", "balanced", "performance", "ultra", "tier1", "tier2", "tier3"];
      const ADMIN_THINKING_CHOICES = ["none", "low", "medium", "high", "xhigh", "max"];
      // Agent types by area, in the order the table shows them; an agent type not listed goes by its prefix, else "other".
      const ADMIN_AREAS = [
        ["dialogue", ["router", "quick", "smart", "postprocessing", "compute", "tasks", "external_tasks"]],
        ["memory", ["consolidation", "facts_memory", "fact_query_slots"]],
        ["mail", ["email_classifier", "email_search"]],
        ["drive", ["drive", "drive_passages", "drive_profiler", "drive_reader", "drive_triage"]],
        ["search", ["web_search", "web_search_light", "maps_search", "deep_research", "domain_researcher"]],
        ["documents", ["notes", "doc_planner", "doc_generator", "pdf_generator", "html_page"]],
        ["media", ["image_generation", "video_generation"]],
        ["voice", ["lelik_summarizer"]],
      ];
      const ADMIN_AREA_PREFIXES = [["drive_", "drive"], ["email_", "mail"], ["web_", "search"], ["doc_", "documents"],
        ["lelik", "voice"]];
      const ADMIN_NAMES_SHOWN = 8;        // names listed under "who is affected" before "and n more"
      const ADMIN_FILTER_FROM = 8;        // a family longer than this gets a filter field
      let _adminOk = false;
      let _adminEntryRead = false;
      let _adminUnloadGuard = false;
      let _adminUsers = [];
      let _adminAccounts = [];
      let _adminTab = "users";
      let _adminTarget = "";              // "" = the open tab's list; else "system", "account:<id>" or "user:<id>"
      let _adminView = null;              // the AdminView of the open card
      let _adminViewError = "";
      let _adminPending = {};             // token -> { value, keep }: the settings change set of _adminPendingTarget
      let _adminPendingTarget = "";
      let _adminList = {};                // access list token -> true (add) | null (remove); the system's own set
      let _adminOpenFamily = "";
      let _adminOpenValue = "";            // the numeric row whose field is open (one at a time)
      let _adminTimeDraft = {};            // ref -> the times (a list) or the range ([start, end]) being typed in the open row
      let _adminOpenAgent = "";            // the agent (or "cx:<complexity>") whose fields are open
      let _adminModelsAll = false;         // the user card: every agent, not only those with own values
      let _adminModelIndex = {};           // ref -> SettingRow of the two models tables
      let _adminFamilyFilter = "";
      let _adminQuery = "";
      let _adminReview = null;            // { kind, target, changes, action, preview, error, resumed, busy }

      /* ── Small helpers ─────────────────────────────────────────── */
      function adminSet(v) {
        return v !== null && v !== undefined;
      }

      function adminLevel(target) {
        return target === "system" ? "system" : target.split(":")[0];
      }

      function adminTargetId(target) {
        const i = target.indexOf(":");
        return i < 0 ? "" : target.slice(i + 1);
      }

      function adminBase(target) {
        return `${API}/api/admin/${encodeURIComponent(target)}`;
      }

      // A setting address as the server writes it (`key` or `key:member`, SettingRef.token).
      function adminToken(ref) {
        if (typeof ref === "string") return ref;
        if (ref && typeof ref.key === "string") return adminSet(ref.member) ? `${ref.key}:${ref.member}` : ref.key;
        return "";
      }

      function adminSplit(token) {
        const i = token.indexOf(":");
        return i < 0 ? { key: token, member: null } : { key: token.slice(0, i), member: token.slice(i + 1) };
      }

      function adminValueText(v) {
        if (v === true) return t("admin.on");
        if (v === false) return t("admin.off");
        if (!adminSet(v) || v === "") return t("admin.none");
        if (Array.isArray(v)) return v.length ? v.map(adminValueText).join(", ") : t("admin.none");
        if (typeof v === "object") return Object.entries(v).map(([k, x]) => `${k}: ${adminValueText(x)}`).join(" · ");
        return String(v);
      }

      function adminMoney(v) {
        return `$${Number(v || 0).toFixed(2)}`;
      }

      function adminFill(key, values) {
        let text = t(key);
        for (const [name, value] of Object.entries(values)) text = text.split(`{${name}}`).join(String(value));
        return text;
      }

      // A source chip: "own" when the value is set at the open card's level, else the level it comes from.
      function adminChip(source, level) {
        if (!source) return "";
        const own = source === level;
        const kind = own ? "own" : source;
        return `<span class="c-src c-src-${escapeHtml(kind)}">${escapeHtml(own ? t("admin.src.own") : t(`admin.src.${source}`))}</span>`;
      }

      const ADMIN_CHEV = `<svg class="c-chev" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 6 15 12 9 18"/></svg>`;

      function adminUser(id) {
        return _adminUsers.find((u) => u.user_id === id) || null;
      }

      function adminUserName(id) {
        const u = adminUser(id);
        return u ? u.display_name || u.email || id : id;
      }

      // An account has no name of its own: its members' names say whose it is.
      function adminAccountName(id) {
        const names = _adminUsers.filter((u) => u.account_id === id).map((u) => u.display_name || u.email || u.user_id);
        if (!names.length) return t("admin.account_unnamed");
        return names.length > 3 ? `${names.slice(0, 3).join(", ")} +${names.length - 3}` : names.join(", ");
      }

      function adminMe() {
        return (currentUser && currentUser.user && currentUser.user.user_id) || "";
      }

      function adminTargetName(target) {
        if (target === "system") return t("admin.tab.system");
        const id = adminTargetId(target);
        return adminLevel(target) === "user" ? adminUserName(id) : adminAccountName(id);
      }

      /* ── Requests ──────────────────────────────────────────────── */
      async function adminGet(url) {
        try {
          const res = await authFetch(url, { credentials: "include" });
          let data = null;
          try { data = await res.json(); } catch { data = null; }
          return { ok: res.ok, status: res.status, data };
        } catch {
          return { ok: false, status: 0, data: null };
        }
      }

      async function adminPost(url, body) {
        try {
          const res = await authFetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: "include",
            body: JSON.stringify(body),
          });
          let data = null;
          try { data = await res.json(); } catch { data = null; }
          return { ok: res.ok, status: res.status, data };
        } catch {
          return { ok: false, status: 0, data: null };
        }
      }

      function adminRefusal(r) {
        return (r.data && (r.data.refusal || r.data.error)) || "";
      }

      // 400 {"error": "passkey_required"} (the channel link's answer) or an apply refused for want of the proof.
      function adminProofNeeded(r) {
        const refusal = adminRefusal(r);
        return refusal === "passkey_required" || refusal === "proof_required";
      }

      // Only "stale" asks for a fresh review; the other 409s (already_locked, not_locked) say what they say.
      function adminStale(r) {
        return adminRefusal(r) === "stale" || (r.status === 409 && !adminRefusal(r));
      }

      function adminErrorText(r) {
        const refusal = adminRefusal(r);
        if (r.status === 501) return t("admin.not_configured");
        if (refusal && t(`admin.refusal.${refusal}`) !== `admin.refusal.${refusal}`) return t(`admin.refusal.${refusal}`);
        if (r.status === 404) return t("admin.refusal.not_found");
        return t("admin.load_failed");
      }

      function adminArray(data, key) {
        if (Array.isArray(data)) return data;
        return data && Array.isArray(data[key]) ? data[key] : [];
      }

      /* ── Settings → Administration (the entry) ─────────────────── */
      // A language switch redraws what is open, from what it read (applyTranslations calls it on a change).
      function renderAdminLanguage() {
        if (!_adminOk) return;
        renderAdminEntry();
        const view = document.getElementById("admin-view");
        if (view && !view.classList.contains("hidden")) renderAdmin();
        if (_adminReview && document.getElementById("admin-review-dialog")) {
          renderAdminReview(_adminReview, "", !_adminReview.preview && !_adminReview.error);
        }
      }

      async function loadAdminEntry() {
        const probe = await adminGet(`${API}/api/admin/probe`);
        _adminOk = probe.status === 200;
        document.getElementById("admin-entry").classList.toggle("hidden", !_adminOk);
        if (!_adminOk) return;
        adminGuardUnload();
        adminListenHistory();
        await loadAdminLists();
        renderAdminEntry();
        if (!_adminEntryRead) {
          _adminEntryRead = true;
          if (SETTINGS_ENTRY.get("tab") === "admin" && _activeSection === "settings") await openAdminFromAddress();
        }
      }

      async function loadAdminLists() {
        const [users, accounts] = await Promise.all([
          adminGet(`${API}/api/admin/users`),
          adminGet(`${API}/api/admin/accounts`),
        ]);
        if (users.ok) _adminUsers = adminArray(users.data, "users");
        if (accounts.ok) _adminAccounts = adminArray(accounts.data, "accounts");
        return users.ok && accounts.ok;
      }

      function renderAdminEntry() {
        setSettingsValue("admin-entry-value",
          `${plural("admin.count_users", _adminUsers.length)} · ${plural("admin.count_accounts", _adminAccounts.length)}`);
      }

      // Changes not applied yet are lost with the page: the browser asks before it leaves.
      function adminGuardUnload() {
        if (_adminUnloadGuard || !window.addEventListener) return;
        _adminUnloadGuard = true;
        window.addEventListener("beforeunload", (event) => {
          if (adminPendingCount() + adminListCount() > 0) {
            event.preventDefault();
            event.returnValue = "";
          }
        });
      }

      /* ── The view, its address and its history ──────────────────── */
      // Every move inside the area is a browser history step (unlike the sections, which replace the address): a step
      // is { tab, target, prev } in history.state.admin, with the address ?tab=admin&view=<tab>[&id=<id>]. `prev` is
      // the step it was opened from ("settings" when opened from the Settings row, null when opened by a direct link),
      // so the in-page back goes to it through history.back() and the browser's back (or a swipe) does the same; with
      // no previous step the in-page back goes one level up and replaces the entry. Before this, every move replaced
      // the one entry of the Cabinet, so a browser back from anywhere in the area left the page for the entry before
      // it: usually the Cabinet's earlier load, the Home section.
      let _adminStep = null;
      let _adminPopGuard = false;

      function adminAddressQuery(step) {
        const at = step || { tab: _adminTab, target: _adminTarget };
        const qs = new URLSearchParams();
        qs.set("tab", "admin");
        qs.set("view", at.tab);
        if (at.target && at.target !== "system") qs.set("id", adminTargetId(at.target));
        return qs.toString();
      }

      function adminWriteStep(step, push) {
        _adminStep = step;
        try {
          const url = `${window.location.pathname}?${adminAddressQuery(step)}`;
          if (push) history.pushState({ admin: step }, "", url);
          else history.replaceState({ admin: step }, "", url);
        } catch { /* the address stays as it was; the view works the same */ }
      }

      // The step that the in-page back returns to, by name: the previous step, else the level above.
      function adminStepName(step) {
        if (!step || step === "settings") return t("nav.settings");
        if (!step.target) return t(`admin.tab.${step.tab}`);
        return step.target === "system" ? t("admin.tab.system") : adminTargetName(step.target);
      }

      function adminUpStep() {
        return _adminTarget && _adminTarget !== "system" ? { tab: _adminTab, target: "" } : "settings";
      }

      function adminBackLabel() {
        return adminStepName(_adminStep && _adminStep.prev ? _adminStep.prev : adminUpStep());
      }

      async function openAdminFromAddress() {
        const view = SETTINGS_ENTRY.get("view");
        const id = SETTINGS_ENTRY.get("id");
        const tab = ADMIN_TABS.includes(view) ? view : "users";
        let target = "";
        if (tab === "system") target = "system";
        else if (id) target = `${tab === "users" ? "user" : "account"}:${id}`;
        await openAdmin(tab, target, "address");
        if (SETTINGS_ENTRY.get("resume") === "admin_apply") await adminResume();
      }

      // From the Settings row: the place the owner left, else the users' list; a step after Settings. A direct link
      // (`how` = "address") replaces its own entry and has no previous step.
      async function openAdmin(tab, target, how) {
        if (!_adminOk) return;
        const nextTab = tab !== undefined ? (ADMIN_TABS.includes(tab) ? tab : "users") : _adminTab;
        if (target === undefined) target = _adminTarget || (nextTab === "system" ? "system" : "");
        if (!adminLeaveOk(target)) return;
        adminWriteStep({ tab: nextTab, target, prev: how === "address" ? null : "settings" }, how !== "address");
        await adminShow(nextTab, target);
      }

      // Settings opens with its own column; the admin view's state stays in memory for the next visit.
      function closeAdminView() {
        const view = document.getElementById("admin-view");
        if (view) view.classList.add("hidden");
        const main = document.getElementById("settings-main");
        if (main) main.classList.remove("hidden");
      }

      function adminViewOpen() {
        const view = document.getElementById("admin-view");
        return !!view && !view.classList.contains("hidden");
      }

      // A forward move: a new history step whose previous step is the one shown now.
      async function adminMove(tab, target) {
        if (!ADMIN_TABS.includes(tab) || (tab === _adminTab && target === _adminTarget)) return false;
        if (!adminLeaveOk(target)) return false;
        adminWriteStep({ tab, target, prev: _adminStep ? { tab: _adminTab, target: _adminTarget } : "settings" }, true);
        await adminShow(tab, target);
        return true;
      }

      function adminSelectTab(tab) {
        return adminMove(tab, tab === "system" ? "system" : "");
      }

      function adminOpenUser(id) {
        return id ? adminMove("users", `user:${id}`) : false;
      }

      function adminOpenAccount(id) {
        return id ? adminMove("accounts", `account:${id}`) : false;
      }

      // The in-page back: the previous step when there is one (the browser's back, so both behave the same), else one
      // level up in place of this entry (a card -> its list -> Settings).
      async function adminBack() {
        if (_adminStep && _adminStep.prev) {
          history.back();
          return;
        }
        const up = adminUpStep();
        if (!adminLeaveOk(up === "settings" ? "" : up.target)) return;
        if (up === "settings") {
          adminDropPending("");
          closeAdminView();
          _adminStep = null;
          try { history.replaceState(null, "", `${window.location.pathname}?tab=settings`); } catch { /* as it was */ }
          if (window.scrollTo) window.scrollTo(0, 0);
          return;
        }
        adminWriteStep({ ...up, prev: null }, false);
        await adminShow(up.tab, up.target);
      }

      // The browser's back and forward (and the in-page back, through it). An admin step is shown again; an entry that
      // is not one closes the view (Settings) or opens its section. Leaving a card with changes not applied asks first;
      // a "no" puts the step back on top of the history.
      async function adminOnPop(event) {
        const step = event && event.state && event.state.admin;
        const tab = new URLSearchParams(window.location.search).get("tab");
        const ours = step && tab === "admin";
        if (!ours && !adminViewOpen()) return;
        if (!adminLeaveOk(ours ? step.target : "")) {
          if (_adminStep) adminWriteStep(_adminStep, true);
          return;
        }
        if (document.getElementById("admin-review-dialog")) closeAdminReview();
        if (!ours) {
          adminDropPending("");
          _adminStep = null;
          if (resolveSection(tab) === "settings") closeAdminView();
          else navigate(resolveSection(tab));
          return;
        }
        if (_activeSection !== "settings") navigate("settings");
        _adminStep = step;
        try { history.replaceState({ admin: step }, "", `${window.location.pathname}?${adminAddressQuery(step)}`); } catch { /* as it was */ }
        await adminShow(step.tab, step.target);
      }

      function adminListenHistory() {
        if (_adminPopGuard || !window.addEventListener) return;
        _adminPopGuard = true;
        window.addEventListener("popstate", adminOnPop);
      }

      // A move to `target` in its own tab (a list keeps the open tab).
      function adminOpenTarget(target) {
        const tab = target ? ADMIN_TAB_OF[adminLevel(target)] : _adminTab;
        return adminMove(tab, target);
      }

      // Leaving a card drops its change sets, after asking; the same card keeps them.
      function adminLeaveOk(target) {
        if (target === _adminPendingTarget || adminPendingCount() + adminListCount() === 0) return true;
        return confirm(t("admin.discard_confirm"));
      }

      function adminDropPending(target) {
        if (target === _adminPendingTarget) return;
        _adminPending = {};
        _adminList = {};
        _adminPendingTarget = target;
      }

      // Shows a step: the view in place of the Settings column, its rows read afresh. No address is written here.
      async function adminShow(tab, target) {
        adminDropPending(target);
        if (target !== _adminTarget) {
          _adminOpenFamily = "";
          _adminOpenValue = "";
          _adminOpenAgent = "";
          _adminModelsAll = false;
          _adminFamilyFilter = "";
          _adminView = null;
        }
        _adminTab = tab;
        _adminTarget = target;
        _adminViewError = "";
        document.getElementById("settings-main").classList.add("hidden");
        document.getElementById("admin-view").classList.remove("hidden");
        renderAdmin();
        if (window.scrollTo) window.scrollTo(0, 0);
        if (target) await loadAdminView();
        else if (await loadAdminLists()) { renderAdminEntry(); renderAdmin(); }
        return true;
      }

      async function loadAdminView() {
        const target = _adminTarget;
        const r = await adminGet(`${adminBase(target)}/view`);
        if (target !== _adminTarget) return;            // the owner moved on meanwhile
        if (r.ok && r.data && !r.data.refusal) {
          _adminView = r.data;
          _adminView.rows = (r.data.rows || []).map((row) => ({ ...row, ref: adminToken(row.ref) }));
          adminIndexModels();
          _adminViewError = "";
        } else {
          _adminView = null;
          _adminViewError = adminErrorText(r);
        }
        renderAdmin();
      }

      /* ── Rendering ─────────────────────────────────────────────── */
      function renderAdmin(focusRef) {
        const root = document.getElementById("admin-view");
        if (!root) return;
        root.innerHTML = `${adminHeadHtml()}<div class="c-admin-body">${adminBodyHtml()}</div>${adminPendingHtml()}`;
        if (focusRef) {
          const input = Array.from(root.querySelectorAll("input[data-ref]")).find((el) => el.dataset.ref === focusRef);
          if (input && input.focus) input.focus();
        }
      }

      function adminHeadHtml() {
        const back = adminBackLabel();
        if (_adminTarget && _adminTarget !== "system") {
          const level = adminLevel(_adminTarget);
          const user = level === "user" ? adminUser(adminTargetId(_adminTarget)) : null;
          const me = user && user.user_id === adminMe() ? ` <span class="c-chip c-chip-off">${escapeHtml(t("admin.you"))}</span>` : "";
          return `<div class="c-admin-head">
            <button type="button" class="c-lnk c-back" onclick="adminBack()">‹ ${escapeHtml(back)}</button>
            <h1 class="c-title">${escapeHtml(adminTargetName(_adminTarget))}${me}</h1>
            <p class="c-lead">${escapeHtml(t(`admin.lead.${level}`))}</p>
          </div>`;
        }
        const tabs = ADMIN_TABS.map((tab) => {
          const on = tab === _adminTab;
          return `<button type="button" class="${on ? "on" : ""}" aria-pressed="${on ? "true" : "false"}" data-tab="${tab}" onclick="adminSelectTab(this.dataset.tab)">${escapeHtml(t(`admin.tab.${tab}`))}</button>`;
        }).join("");
        const lead = _adminTab === "system" ? `<p class="c-lead">${escapeHtml(t("admin.lead.system"))}</p>` : "";
        return `<div class="c-admin-head">
          <button type="button" class="c-lnk c-back" onclick="adminBack()">‹ ${escapeHtml(back)}</button>
          <h1 class="c-title">${escapeHtml(t("admin.title"))}</h1>
          <div class="c-seg" role="group" aria-label="${escapeHtml(t("admin.title"))}">${tabs}</div>
          ${lead}
        </div>`;
      }

      function adminBodyHtml() {
        if (!_adminTarget) {
          return `<div class="c-field"><label for="admin-search">${escapeHtml(t("admin.search_label"))}</label>
            <input id="admin-search" class="c-input" type="search" autocomplete="off" value="${escapeHtml(_adminQuery)}"
              placeholder="${escapeHtml(t("admin.search_placeholder"))}" oninput="adminSearch(this.value)"></div>
            <div class="c-group" id="admin-list">${adminListHtml()}</div>`;
        }
        if (_adminViewError) return `<div class="c-group"><p class="c-admin-note" role="alert">${escapeHtml(_adminViewError)}</p></div>`;
        if (!_adminView) return `<div class="c-group"><p class="c-admin-note">${escapeHtml(t("admin.loading"))}</p></div>`;
        const level = adminLevel(_adminTarget);
        let html = level === "system" ? adminDriftHtml() : "";
        html += adminLegendHtml(level);
        if (level === "user") html += adminUserFactsHtml();
        if (level === "account") html += adminAccountFactsHtml();
        html += adminGroupsHtml(level);
        html += adminModelsHtml(level);
        if (level === "system") html += adminAccessListHtml() + adminServiceHtml() + adminReferenceHtml();
        if (level === "account") html += adminStoredHtml();
        if (level === "user") html += adminUserDecidedHtml();
        return html;
      }

      function adminMatches(...parts) {
        const q = _adminQuery.trim().toLowerCase();
        return !q || parts.some((p) => String(p || "").toLowerCase().includes(q));
      }

      function adminListHtml() {
        if (_adminTab === "accounts") {
          const rows = _adminAccounts.filter((a) => adminMatches(a.account_id, adminAccountName(a.account_id))).map((a) => {
            const chip = a.is_active === false ? `<span class="c-chip c-chip-off">${escapeHtml(t("admin.account_inactive"))}</span>` : "";
            return `<button type="button" class="c-row" data-id="${escapeHtml(a.account_id)}" onclick="adminOpenAccount(this.dataset.id)">
              <span class="c-row-head"><span class="c-set-title">${escapeHtml(adminAccountName(a.account_id))}</span>
              <span class="c-row-sub">${escapeHtml(plural("admin.count_members", a.members || 0))} · <span class="c-mono">${escapeHtml(a.account_id)}</span></span></span>
              ${chip}${ADMIN_CHEV}</button>`;
          });
          if (!_adminAccounts.length) return `<p class="c-admin-note">${escapeHtml(t("admin.list_empty"))}</p>`;
          return rows.length ? rows.join("") : `<p class="c-admin-note">${escapeHtml(t("admin.list_no_match"))}</p>`;
        }
        const rows = _adminUsers.filter((u) => adminMatches(u.display_name, u.email, u.user_id)).map((u) => {
          const me = u.user_id === adminMe() ? ` <span class="c-chip c-chip-off">${escapeHtml(t("admin.you"))}</span>` : "";
          const sub = [u.email, u.account_id ? adminAccountName(u.account_id) : ""];
          if (u.is_active === false) sub.push(adminReasonText(u.inactive_reason));
          const chip = u.is_active === false
            ? `<span class="c-chip c-chip-warn">${escapeHtml(t("admin.user_locked"))}</span>`
            : `<span class="c-chip c-chip-ok">${escapeHtml(t("admin.user_active"))}</span>`;
          return `<button type="button" class="c-row" data-id="${escapeHtml(u.user_id)}" onclick="adminOpenUser(this.dataset.id)">
            <span class="c-row-head"><span class="c-set-title">${escapeHtml(u.display_name || u.email || u.user_id)}${me}</span>
            <span class="c-row-sub">${escapeHtml(sub.filter(Boolean).join(" · "))}</span></span>
            ${chip}${ADMIN_CHEV}</button>`;
        });
        if (!_adminUsers.length) return `<p class="c-admin-note">${escapeHtml(t("admin.list_empty"))}</p>`;
        return rows.length ? rows.join("") : `<p class="c-admin-note">${escapeHtml(t("admin.list_no_match"))}</p>`;
      }

      // Typing filters the list in place: the field keeps its focus.
      function adminSearch(value) {
        _adminQuery = String(value || "");
        const list = document.getElementById("admin-list");
        if (list) list.innerHTML = adminListHtml();
      }

      function adminReasonText(reason) {
        if (!reason) return t("admin.user_locked");
        const key = `admin.reason.${reason}`;
        return t(key) === key ? reason : t(key);
      }

      function adminLegendHtml(level) {
        const kinds = ["own", ...(level === "user" ? ["account"] : []), ...(level !== "system" ? ["system"] : []), "built_in"];
        const items = kinds.map((kind) => {
          const label = kind === "own" ? t("admin.src.own") : t(`admin.src.${kind}`);
          return `<span class="c-legend-item"><span class="c-src c-src-${kind}">${escapeHtml(label)}</span>${escapeHtml(t(`admin.legend.${kind}`))}</span>`;
        }).join("");
        return `<p class="c-legend">${items}<span class="c-legend-note">${escapeHtml(t("admin.legend.note"))}</span></p>`;
      }

      // A plain row: a title, a line under it, a value or a control on the right.
      function adminInfoRow(title, sub, side) {
        return `<div class="c-row c-set c-set-info${sub ? "" : " c-set-mid"}"><div class="c-set-main"><span class="c-set-title">${escapeHtml(title)}</span>${
          sub ? `<span class="c-row-sub">${escapeHtml(sub)}</span>` : ""}</div>${side ? `<div class="c-set-side">${side}</div>` : ""}</div>`;
      }

      function adminActionButton(action, labelKey, danger) {
        return `<button type="button" class="c-btn ${danger ? "c-dng" : "c-sec"}" data-action="${action}" onclick="adminAction(this.dataset.action)">${escapeHtml(t(labelKey))}</button>`;
      }

      function adminUserFactsHtml() {
        const ro = _adminView.read_only || {};
        const id = adminTargetId(_adminTarget);
        const user = adminUser(id) || {};
        const active = ro.is_active !== undefined ? ro.is_active !== false : user.is_active !== false;
        const accountId = ro.account_id || user.account_id || "";
        const self = id === adminMe();
        let rows = adminInfoRow(t("admin.u.email"), "", user.email ? `<span class="c-set-value">${escapeHtml(user.email)}</span>` : "");
        if (accountId) {
          rows += `<button type="button" class="c-row" data-id="${escapeHtml(accountId)}" onclick="adminOpenAccount(this.dataset.id)">
            <span class="c-row-title">${escapeHtml(t("admin.u.account"))}</span><span class="c-row-value">${escapeHtml(adminAccountName(accountId))}</span>${ADMIN_CHEV}</button>`;
        }
        const chip = active ? `<span class="c-chip c-chip-ok">${escapeHtml(t("admin.user_active"))}</span>`
          : `<span class="c-chip c-chip-warn">${escapeHtml(t("admin.user_locked"))}</span>`;
        let statusSub = active ? t("admin.u.status_active") : adminFill("admin.u.status_locked", { reason: adminReasonText(ro.inactive_reason || user.inactive_reason) });
        let button = "";
        if (self) statusSub += ` ${t("admin.u.self")}`;
        else button = active ? adminActionButton("lock", "admin.u.lock", true) : adminActionButton("unlock", "admin.u.unlock", false);
        rows += adminInfoRow(t("admin.u.status"), statusSub, chip + button);
        rows += adminInfoRow(t("admin.action.reset_user_cache.title"), t("admin.u.reset_hint"),
          adminActionButton("reset_user_cache", "admin.reset_btn", false));
        return `<h2 class="c-glabel">${escapeHtml(t("admin.group.user"))}</h2><div class="c-group">${rows}</div>`;
      }

      function adminAccountFactsHtml() {
        const ro = _adminView.read_only || {};
        const members = Object.entries(ro.members || {});
        const list = members.length ? `<div class="c-set-list">${members.map(([uid, role]) => `<div class="c-member">
            <button type="button" class="c-lnk c-member-name" data-id="${escapeHtml(uid)}" onclick="adminOpenUser(this.dataset.id)">${escapeHtml(adminUserName(uid))}</button>
            <span class="c-chip c-chip-off">${escapeHtml(t(`admin.role.${role}`) === `admin.role.${role}` ? role : t(`admin.role.${role}`))}</span></div>`).join("")}</div>`
          : `<span class="c-row-sub">${escapeHtml(t("admin.a.no_members"))}</span>`;
        let rows = `<div class="c-row c-set"><div class="c-set-main"><span class="c-set-title">${escapeHtml(t("admin.a.members"))}</span>${list}</div></div>`;
        const u = ro.usage || {};
        rows += adminInfoRow(t("admin.a.spend"), adminFill("admin.a.spend_value", {
          d: adminMoney(u.daily_cost), y: adminMoney(u.prev_daily_cost), m: adminMoney(u.monthly_cost), all: adminMoney(u.total_cost) }), "");
        const active = ro.is_active !== false;
        rows += adminInfoRow(t("admin.a.status"), "", active ? `<span class="c-chip c-chip-ok">${escapeHtml(t("admin.a.active"))}</span>`
          : `<span class="c-chip c-chip-off">${escapeHtml(t("admin.account_inactive"))}</span>`);
        rows += adminInfoRow(t("admin.action.rebuild_biography.title"), t("admin.a.rebuild_hint"),
          adminActionButton("rebuild_biography", "admin.a.rebuild_btn", false));
        return `<h2 class="c-glabel">${escapeHtml(t("admin.group.account"))}</h2><div class="c-group">${rows}</div>`;
      }

      function adminStoredHtml() {
        const stored = (_adminView.read_only || {}).stored_not_applied;
        if (!stored) return "";
        const shown = { tier: (v) => adminValueText(v), daily_token_limit: (v) => (adminSet(v) ? Number(v).toLocaleString(_currentLang) : t("admin.none")),
          monthly_cost_limit: (v) => (adminSet(v) ? adminMoney(v) : t("admin.none")) };
        const rows = Object.entries(stored).map(([name, value]) => adminInfoRow(
          t(`admin.na.${name}`) === `admin.na.${name}` ? name : t(`admin.na.${name}`), "",
          `<span class="c-set-value c-inh">${escapeHtml((shown[name] || adminValueText)(value))}</span>`)).join("");
        return `<h2 class="c-glabel">${escapeHtml(t("admin.group.stored_not_applied"))}</h2>
          <div class="c-group">${rows}<div class="c-row"><p class="c-hint">${escapeHtml(t("admin.na.hint"))}</p></div></div>`;
      }

      function adminUserDecidedHtml() {
        const d = (_adminView.read_only || {}).user_decided;
        if (!d) return "";
        const onOff = (v) => (v ? t("admin.on") : t("admin.off"));
        const hour = (on, h) => (on && adminSet(h) ? `, ${String(h).padStart(2, "0")}:00` : "");
        const voices = Array.isArray(d.voice_languages) && d.voice_languages.length
          ? adminFill("admin.ud.voice", { v: d.voice_languages.join(", ") }) : t("admin.ud.voice_auto");
        const profile = [
          d.timezone || t("admin.none"),
          d.location ? t("admin.ud.city_set") : t("admin.ud.city_none"),
          d.preferred_language ? adminFill("admin.ud.lang", { v: d.preferred_language }) : t("admin.ud.lang_system"),
          d.agent_mirror ? t("admin.ud.mirror") : t("admin.ud.fixed"),
          voices,
        ].join(" · ");
        const gmail = `${adminFill("admin.ud.gmail_index", { v: onOff(d.gmail_auto_index) })}${hour(d.gmail_auto_index, d.gmail_auto_index_hour)} · ${
          adminFill("admin.ud.gmail_review", { v: onOff(d.gmail_daily_review) })}${hour(d.gmail_daily_review, d.gmail_daily_review_hour)}`;
        const research = `${adminFill("admin.ud.two_pass", { v: onOff(d.deep_research_second_pass) })} · ${
          adminFill("admin.ud.drive_copy", { v: onOff(d.drive_copy_deep_research) })}`;
        const inbox = adminSet(d.memory_inbox_triage_interval_days)
          ? plural("admin.ud.every_days", Number(d.memory_inbox_triage_interval_days)) : t("admin.none");
        const rows = adminInfoRow(t("admin.ud.profile"), profile, "") + adminInfoRow(t("admin.ud.gmail"), gmail, "")
          + adminInfoRow(t("admin.ud.research"), research, "") + adminInfoRow(t("admin.ud.inbox"), inbox, "");
        return `<h2 class="c-glabel">${escapeHtml(t("admin.group.user_decided"))}</h2>
          <div class="c-group">${rows}<div class="c-row"><p class="c-hint">${escapeHtml(t("admin.ud.note"))}</p></div></div>`;
      }

      function adminServiceHtml() {
        return `<h2 class="c-glabel">${escapeHtml(t("admin.group.service"))}</h2><div class="c-group">${
          adminInfoRow(t("admin.action.reset_prompt_cache.title"), t("admin.s.reset_prompt_hint"),
            adminActionButton("reset_prompt_cache", "admin.reset_btn", false))}</div>`;
      }

      // The model catalogue and each agent's allowed providers stay in code (owner decision 7): the system view carries
      // them as read_only.provider_catalogue = { allowed_providers: agent -> [provider], models: provider -> tier -> model }.
      // Two tables (they scroll sideways inside their box on a phone): providers × ECO → ULTRA, with the reserved slots
      // tier1–3 in a collapsed line under it; agents × providers with a mark where the agent may run.
      function adminProviderName(key) {
        const k = String(key || "").toLowerCase();
        return ADMIN_PROVIDER_NAMES[k] || (k ? k.charAt(0).toUpperCase() + k.slice(1) : "");
      }

      function adminProviderSort(a, b) {
        const ia = ADMIN_PROVIDER_ORDER.indexOf(adminProviderName(a));
        const ib = ADMIN_PROVIDER_ORDER.indexOf(adminProviderName(b));
        return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || adminProviderName(a).localeCompare(adminProviderName(b));
      }

      function adminModelsTableHtml(models) {
        const providers = Object.keys(models).sort(adminProviderSort);
        const head = ADMIN_TIERS.map((tier) => `<th scope="col">${escapeHtml(tier.toUpperCase())}</th>`).join("");
        const body = providers.map((p) => `<tr><th scope="row">${escapeHtml(adminProviderName(p))}</th>${ADMIN_TIERS.map((tier) =>
          `<td class="c-mono">${escapeHtml((models[p] || {})[tier] || "—")}</td>`).join("")}</tr>`).join("");
        const reserved = providers.map((p) => {
          const slots = ADMIN_RESERVED_TIERS.filter((tier) => (models[p] || {})[tier]).map((tier) => `${tier}: ${models[p][tier]}`);
          return slots.length ? `<li><strong>${escapeHtml(adminProviderName(p))}</strong> <span class="c-mono">${escapeHtml(slots.join(" · "))}</span></li>` : "";
        }).join("");
        const more = reserved ? `<details class="c-details"><summary>${escapeHtml(t("admin.ref.reserved"))}</summary>
            <p class="c-hint">${escapeHtml(t("admin.ref.reserved_hint"))}</p><ul class="c-details-list">${reserved}</ul></details>` : "";
        return `<div class="c-table-wrap"><table class="c-table"><thead><tr><th scope="col">${escapeHtml(t("admin.ref.provider"))}</th>${head}</tr></thead>
          <tbody>${body}</tbody></table></div>${more}`;
      }

      function adminProvidersTableHtml(allowed) {
        const agents = Object.keys(allowed).sort();
        const providers = [];
        for (const agent of agents) for (const p of allowed[agent] || []) if (!providers.includes(p)) providers.push(p);
        providers.sort(adminProviderSort);
        const head = providers.map((p) => `<th scope="col">${escapeHtml(adminProviderName(p))}</th>`).join("");
        const body = agents.map((agent) => `<tr><th scope="row" class="c-mono">${escapeHtml(agent)}</th>${providers.map((p) =>
          ((allowed[agent] || []).includes(p)
            ? `<td class="c-table-yes" aria-label="${escapeHtml(t("admin.ref.allowed"))}">✓</td>`
            : `<td class="c-table-no" aria-label="${escapeHtml(t("admin.ref.not_allowed"))}">·</td>`)).join("")}</tr>`).join("");
        return `<div class="c-table-wrap"><table class="c-table"><thead><tr><th scope="col">${escapeHtml(t("admin.ref.agent"))}</th>${head}</tr></thead>
          <tbody>${body}</tbody></table></div>`;
      }

      function adminReferenceHtml() {
        const ro = (_adminView && _adminView.read_only) || {};
        const catalogue = ro.provider_catalogue && typeof ro.provider_catalogue === "object" ? ro.provider_catalogue : {};
        const filled = (data) => data && typeof data === "object" && Object.keys(data).length;
        let rows = "";
        if (filled(catalogue.models)) {
          rows += `<div class="c-row c-set"><div class="c-set-main"><span class="c-set-title">${escapeHtml(t("admin.ref.model_catalogue"))}</span>${adminModelsTableHtml(catalogue.models)}</div></div>`;
        }
        if (filled(catalogue.allowed_providers)) {
          rows += `<div class="c-row c-set"><div class="c-set-main"><span class="c-set-title">${escapeHtml(t("admin.ref.allowed_providers"))}</span>${adminProvidersTableHtml(catalogue.allowed_providers)}</div></div>`;
        }
        return rows ? `<h2 class="c-glabel">${escapeHtml(t("admin.group.reference"))}</h2><div class="c-group">${rows}</div>` : "";
      }

      /* ── The models tables (S4) ───────────────────────────────────── */
      // One dense table per area at every level: agent | tier | provider | thinking | model. A cell shows the value the
      // agent runs with, grey with its source when inherited, with a reset when set here; a row opens the agent's fields
      // under its area's table. Edits enter the pending set like every other row. A stored provider the agent may not
      // run on, and a model pin outside the catalogue, are shown as warnings (kept as stored, never dropped). Smart by
      // router complexity is a second table (complexity | tier | thinking | provider).
      function adminIndexModels() {
        _adminModelIndex = {};
        const fix = (row) => (row ? { ...row, ref: adminToken(row.ref) } : null);
        _adminView.models = (_adminView.models || []).map((a) => ({ ...a, tier: fix(a.tier), provider: fix(a.provider),
          thinking: fix(a.thinking), model: fix(a.model) }));
        _adminView.complexity = (_adminView.complexity || []).map((c) => ({ ...c, tier: fix(c.tier),
          thinking: fix(c.thinking), provider: fix(c.provider) }));
        for (const a of _adminView.models) {
          for (const row of [a.tier, a.provider, a.thinking, a.model]) if (row) _adminModelIndex[row.ref] = row;
        }
        for (const c of _adminView.complexity) {
          for (const row of [c.tier, c.thinking, c.provider]) if (row) _adminModelIndex[row.ref] = row;
        }
      }

      // A value as the owner reads it: a tier in capitals, a provider by its name (the voice provider too), an amount
      // in dollars, a list of life areas by their labels.
      function adminModelText(key, value) {
        const unset = !adminSet(value) || value === "";
        if (unset && (key === "agent_thinking" || key === "complexity_thinking")) return t("admin.models.thinking_default");
        if (unset) return t("admin.none");
        if (key === "agent_tiers" || key === "complexity_tier") return String(value).toUpperCase();
        if (key === "agent_providers" || key === "complexity_provider" || key === "voice_provider") return adminProviderName(value);
        if (key === ADMIN_AMOUNT_KEY) return adminMoney(value);
        if (key === "inbox_schedule") return adminChoiceLabel(key, value);
        if (Array.isArray(value) && adminOptionsOf(key)) {
          return value.length ? value.map((v) => adminChoiceLabel(key, v)).join(", ") : t("admin.none");
        }
        return adminValueText(value);
      }

      function adminArea(agent) {
        for (const [area, agents] of ADMIN_AREAS) if (agents.includes(agent)) return area;
        for (const [prefix, area] of ADMIN_AREA_PREFIXES) if (agent.startsWith(prefix)) return area;
        return "other";
      }

      function adminAgentOwn(a, level) {
        return [a.tier, a.provider, a.thinking, a.model].some((row) => row
          && (adminShown(row, level).source === level || _adminPending[row.ref] !== undefined));
      }

      // One cell: the value, grey with its source chip when inherited; set here, the own chip and a reset.
      function adminModelCell(row, level, text, warn) {
        if (!row) return `<td class="c-inh">${escapeHtml(text || t("admin.none"))}</td>`;
        const shown = adminShown(row, level);
        const own = shown.source === level;
        const reset = own && !shown.pending
          ? `<button type="button" class="c-lnk c-cell-reset" data-ref="${escapeHtml(row.ref)}" aria-label="${escapeHtml(t("admin.reset"))}" onclick="event.stopPropagation(); adminReset(this.dataset.ref)">↺</button>` : "";
        const changed = shown.pending ? `<span class="c-src c-src-changed">${escapeHtml(t("admin.changed"))}</span>` : "";
        const mark = warn ? `<span class="c-src c-src-changed" title="${escapeHtml(t("admin.models.warn"))}">!</span>` : "";
        const cls = [own ? "" : "c-inh", shown.pending ? "c-cell-pending" : ""].filter(Boolean).join(" ");
        return `<td${cls ? ` class="${cls}"` : ""}><span class="c-cell">${escapeHtml(text)}${adminChip(shown.source, level)}${changed}${mark}${reset}</span></td>`;
      }

      function adminAgentRowHtml(a, level) {
        const tierShown = adminShown(a.tier, level);
        const providerShown = adminShown(a.provider, level);
        const tier = adminModelText("agent_tiers", tierShown.pending && adminSet(tierShown.value) ? tierShown.value : (tierShown.value || a.effective_tier));
        const provider = adminModelText("agent_providers", providerShown.pending && adminSet(providerShown.value) ? providerShown.value : a.effective_provider);
        const thinking = a.thinking ? adminModelText("agent_thinking", adminShown(a.thinking, level).value) : t("admin.none");
        const pin = a.model ? adminShown(a.model, level) : null;
        const model = pin && adminSet(pin.value) && pin.value !== "" ? String(pin.value)
          : adminFill("admin.models.by_tier", { m: a.effective_model || t("admin.none") });
        const open = _adminOpenAgent === a.agent_type;
        return `<tr class="c-row-link${open ? " open" : ""}" data-agent="${escapeHtml(a.agent_type)}" onclick="adminToggleAgent(this.dataset.agent)">
          <th scope="row" class="c-mono"><button type="button" class="c-lnk c-cell-open" aria-expanded="${open ? "true" : "false"}">${escapeHtml(a.agent_type)}</button></th>
          ${adminModelCell(a.tier, level, tier)}${adminModelCell(a.provider, level, provider, a.provider_not_allowed)}
          ${adminModelCell(a.thinking, level, thinking)}${adminModelCell(a.model, level, model, a.pin_outside_catalogue)}</tr>`;
      }

      function adminModelsTable(head, body) {
        return `<div class="c-table-wrap"><table class="c-table c-models"><thead><tr>${head.map((h) => `<th scope="col">${escapeHtml(h)}</th>`).join("")}</tr></thead>
          <tbody>${body}</tbody></table></div>`;
      }

      function adminModelsHtml(level) {
        const agents = (_adminView && _adminView.models) || [];
        const complexity = (_adminView && _adminView.complexity) || [];
        if (!agents.length && !complexity.length) return "";
        const head = [t("admin.models.agent"), t("admin.models.tier"), t("admin.models.provider"), t("admin.models.thinking"), t("admin.models.model")];
        // The user card: the agents with an own value first; the rest, all inherited, behind one row.
        const condensed = level === "user" && !_adminModelsAll;
        const listed = condensed ? agents.filter((a) => adminAgentOwn(a, level)) : agents;
        const areas = [...ADMIN_AREAS.map(([area]) => area), "other"];
        let blocks = areas.map((area) => {
          const inArea = listed.filter((a) => adminArea(a.agent_type) === area);
          if (!inArea.length) return "";
          const order = (ADMIN_AREAS.find(([name]) => name === area) || [area, []])[1];
          const rank = (agent) => (order.includes(agent) ? order.indexOf(agent) : 99);
          inArea.sort((x, y) => rank(x.agent_type) - rank(y.agent_type) || x.agent_type.localeCompare(y.agent_type));
          const editing = inArea.find((a) => a.agent_type === _adminOpenAgent);
          return `<div class="c-row c-set c-models-area"><div class="c-set-main"><span class="c-set-title">${escapeHtml(t(`admin.area.${area}`))}</span>
            ${adminModelsTable(head, inArea.map((a) => adminAgentRowHtml(a, level)).join(""))}${editing ? adminAgentEditorHtml(editing, level) : ""}</div></div>`;
        }).join("");
        const hidden = agents.length - listed.length;
        if (condensed && hidden > 0) {
          blocks += `<button type="button" class="c-row" onclick="adminShowAllModels(true)"><span class="c-row-head"><span class="c-set-title">${escapeHtml(plural("admin.models.more", hidden))}</span></span>${ADMIN_CHEV}</button>`;
        } else if (level === "user" && _adminModelsAll) {
          blocks += `<button type="button" class="c-row" onclick="adminShowAllModels(false)"><span class="c-row-head"><span class="c-set-title">${escapeHtml(t("admin.models.show_own"))}</span></span></button>`;
        }
        let html = `<h2 class="c-glabel">${escapeHtml(t("admin.group.models"))}</h2><div class="c-group">${blocks}</div>`;
        if (complexity.length) {
          const cxHead = [t("admin.models.complexity"), t("admin.models.tier"), t("admin.models.thinking"), t("admin.models.provider")];
          const body = complexity.map((c) => {
            const open = _adminOpenAgent === `cx:${c.complexity}`;
            const provider = adminShown(c.provider, level);
            const providerText = adminSet(provider.value) && provider.value !== ""
              ? adminModelText("complexity_provider", provider.value) : t("admin.models.as_smart");
            return `<tr class="c-row-link${open ? " open" : ""}" data-agent="cx:${escapeHtml(c.complexity)}" onclick="adminToggleAgent(this.dataset.agent)">
              <th scope="row"><button type="button" class="c-lnk c-cell-open" aria-expanded="${open ? "true" : "false"}">${escapeHtml(adminComplexityName(c.complexity))}</button></th>
              ${adminModelCell(c.tier, level, adminModelText("complexity_tier", adminShown(c.tier, level).value))}
              ${adminModelCell(c.thinking, level, adminModelText("complexity_thinking", adminShown(c.thinking, level).value))}
              ${adminModelCell(c.provider, level, providerText)}</tr>`;
          }).join("");
          const editing = complexity.find((c) => `cx:${c.complexity}` === _adminOpenAgent);
          html += `<h2 class="c-glabel">${escapeHtml(t("admin.models.by_complexity"))}</h2><div class="c-group"><div class="c-row c-set"><div class="c-set-main">
            <span class="c-row-sub">${escapeHtml(t("admin.models.by_complexity_hint"))}</span>
            ${adminModelsTable(cxHead, body)}${editing ? adminComplexityEditorHtml(editing, level) : ""}</div></div></div>`;
        }
        return html;
      }

      function adminComplexityName(value) {
        const key = `admin.cx.${value}`;
        return t(key) === key ? value : t(key);
      }

      function adminToggleAgent(agent) {
        _adminOpenAgent = _adminOpenAgent === agent ? "" : agent;
        renderAdmin();
      }

      function adminShowAllModels(all) {
        _adminModelsAll = !!all;
        renderAdmin();
      }

      // One field of an open agent: label above, the control (segmented up to four options with "inherit", else a
      // select; a model is always a select, its list grows with the catalogue), what applies without an own value, a reset or an undo.
      function adminChoiceField(row, level, label, options, inheritText, asSelect) {
        const shown = adminShown(row, level);
        const inherited = adminInherited(row, level);
        const key = adminSplit(row.ref).key;
        const pending = _adminPending[row.ref];
        const stored = adminSet(row[level]) ? String(row[level]) : "";
        const current = pending !== undefined ? (adminSet(pending.value) ? String(pending.value) : "") : stored;
        const all = [{ value: "", label: inheritText }, ...options];
        const id = `admin-choice-${row.ref}`;
        let control;
        let labelHtml;
        if (!asSelect && all.length <= 4 && !options.some((o) => o.group)) {
          labelHtml = `<span class="c-field-label">${escapeHtml(label)}</span>`;
          control = `<div class="c-seg" role="group" aria-label="${escapeHtml(label)}">${all.map((o) => `<button type="button" class="${o.value === current ? "on" : ""}" aria-pressed="${o.value === current ? "true" : "false"}" data-ref="${escapeHtml(row.ref)}" data-value="${escapeHtml(o.value)}" onclick="adminChoose(this.dataset.ref, this.dataset.value)">${escapeHtml(o.label)}</button>`).join("")}</div>`;
        } else {
          const option = (o) => `<option value="${escapeHtml(o.value)}"${o.value === current ? " selected" : ""}>${escapeHtml(o.label)}</option>`;
          const grouped = options.filter((o) => o.group);
          const extra = grouped.length ? `<optgroup label="${escapeHtml(grouped[0].group)}">${grouped.map(option).join("")}</optgroup>` : "";
          labelHtml = `<label for="${escapeHtml(id)}">${escapeHtml(label)}</label>`;
          control = `<select id="${escapeHtml(id)}" class="c-input" data-ref="${escapeHtml(row.ref)}" onchange="adminChoose(this.dataset.ref, this.value)">${all.filter((o) => !o.group).map(option).join("")}${extra}</select>`;
        }
        const links = shown.pending
          ? `<button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" onclick="adminUndo(this.dataset.ref)">${escapeHtml(t("admin.undo"))}</button>`
          : shown.source === level ? `<button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" onclick="adminReset(this.dataset.ref)">↺ ${escapeHtml(t("admin.reset"))}</button>` : "";
        const hint = adminInheritHint({ ...shown, value: adminModelText(key, shown.value) },
          { ...inherited, value: adminModelText(key, inherited.value) }, level, true);
        return `<div class="c-field">${labelHtml}${control}
          <span class="c-row-sub">${escapeHtml(hint)}</span>${links ? `<span class="c-set-links">${links}</span>` : ""}</div>`;
      }

      function adminTierOptions() {
        const reserved = t("admin.ref.reserved");
        return ADMIN_TIER_CHOICES.map((tier) => ({ value: tier, label: tier.toUpperCase(),
          group: ADMIN_RESERVED_TIERS.includes(tier) ? reserved : "" }));
      }

      function adminThinkingOptions() {
        return ADMIN_THINKING_CHOICES.map((v) => ({ value: v, label: v }));
      }

      function adminInheritLabel(row, level, key) {
        const inherited = adminInherited(row, level);
        return adminFill("admin.models.inherit", { v: adminModelText(key, inherited.value), src: t(`admin.src.${inherited.source}`) });
      }

      function adminAgentEditorHtml(a, level) {
        const warnings = [];
        if (a.provider_not_allowed) {
          warnings.push(adminFill("admin.models.not_allowed", { p: adminModelText("agent_providers", a.provider.effective),
            a: a.agent_type, e: adminModelText("agent_providers", a.effective_provider) }));
        }
        if (a.pin_outside_catalogue && a.model) {
          warnings.push(adminFill("admin.models.pin_outside", { m: String(a.model.effective),
            p: adminModelText("agent_providers", a.effective_provider) }));
        }
        const providers = (a.allowed_providers || []).map((p) => ({ value: p, label: adminProviderName(p) }));
        const models = (a.catalogue || []).map((m) => ({ value: m, label: m }));
        const pinned = a.model && adminSet(a.model[level]) ? String(a.model[level]) : "";
        if (pinned && !(a.catalogue || []).includes(pinned)) {
          models.push({ value: pinned, label: adminFill("admin.models.outside_option", { m: pinned }) });
        }
        const byTier = adminFill("admin.models.by_tier", { m: a.effective_model || t("admin.none") });
        return `<div class="c-models-edit" role="group" aria-label="${escapeHtml(a.agent_type)}">
          <span class="c-step c-mono">${escapeHtml(a.agent_type)}</span>
          ${warnings.map((w) => `<div class="c-box" role="alert">${escapeHtml(w)}</div>`).join("")}
          ${adminChoiceField(a.tier, level, t("admin.models.tier"), adminTierOptions(), adminInheritLabel(a.tier, level, "agent_tiers"))}
          ${adminChoiceField(a.provider, level, t("admin.models.provider"), providers, adminInheritLabel(a.provider, level, "agent_providers"))}
          ${a.thinking ? adminChoiceField(a.thinking, level, t("admin.models.thinking"), adminThinkingOptions(), adminInheritLabel(a.thinking, level, "agent_thinking")) : ""}
          ${a.model ? adminChoiceField(a.model, level, adminFill("admin.models.model_of", { p: adminModelText("agent_providers", a.effective_provider) }), models, byTier, true) : ""}
          <div class="c-btns"><button type="button" class="c-btn c-sec" data-agent="${escapeHtml(a.agent_type)}" onclick="adminToggleAgent(this.dataset.agent)">${escapeHtml(t("admin.models.close"))}</button></div>
        </div>`;
      }

      function adminComplexityEditorHtml(c, level) {
        const smart = ((_adminView && _adminView.models) || []).find((a) => a.agent_type === "smart");
        const providers = ((smart && smart.allowed_providers) || []).map((p) => ({ value: p, label: adminProviderName(p) }));
        return `<div class="c-models-edit" role="group" aria-label="${escapeHtml(adminComplexityName(c.complexity))}">
          <span class="c-step">${escapeHtml(adminComplexityName(c.complexity))}</span>
          ${adminChoiceField(c.tier, level, t("admin.models.tier"), adminTierOptions(), adminInheritLabel(c.tier, level, "complexity_tier"))}
          ${adminChoiceField(c.thinking, level, t("admin.models.thinking"), adminThinkingOptions(), adminInheritLabel(c.thinking, level, "complexity_thinking"))}
          ${adminChoiceField(c.provider, level, t("admin.models.provider"), providers, t("admin.models.as_smart"))}
          <div class="c-btns"><button type="button" class="c-btn c-sec" data-agent="cx:${escapeHtml(c.complexity)}" onclick="adminToggleAgent(this.dataset.agent)">${escapeHtml(t("admin.models.close"))}</button></div>
        </div>`;
      }

      // A choice enters the pending set; "inherit" removes the own value; the value already stored here is no change.
      function adminChoose(ref, value) {
        const row = adminRow(ref);
        if (!row) return;
        const next = value === "" || value === undefined || value === null ? null : String(value);
        const stored = adminSet(row[adminLevel(_adminTarget)]) ? String(row[adminLevel(_adminTarget)]) : null;
        if (next === stored) delete _adminPending[ref];
        else _adminPending[ref] = { value: next, keep: false };
        _adminPendingTarget = _adminTarget;
        renderAdmin();
      }

      /* ── Setting rows ──────────────────────────────────────────── */
      function adminRow(ref) {
        return (_adminView && (_adminView.rows || []).find((row) => row.ref === ref)) || _adminModelIndex[ref] || null;
      }

      // A SET (the access list) is one global value: no source, its members listed.
      function adminIsList(row) {
        return !row.source && Array.isArray(row.members);
      }

      // What the row resolves to without a value at `level`: the nearest level above that sets it, else the built-in.
      function adminInherited(row, level) {
        if (level === "user" && adminSet(row.account)) return { value: row.account, source: "account" };
        if (level !== "system" && adminSet(row.system)) return { value: row.system, source: "system" };
        return { value: row.built_in, source: "built_in" };
      }

      // What the row shows: the pending value when the owner changed it, else the effective one.
      function adminShown(row, level) {
        const pending = _adminPending[row.ref];
        if (pending === undefined) return { value: row.effective, source: row.source, pending: false };
        if (adminSet(pending.value)) return { value: pending.value, source: level, pending: true };
        const inherited = adminInherited(row, level);
        return { value: inherited.value, source: inherited.source, pending: true };
      }

      // A row carries the levels that accept it; a level that does not is not offered the row.
      function adminAccepted(row, level) {
        return !Array.isArray(row.levels) || row.levels.includes(level);
      }

      function adminIsNumber(row) {
        return row.value_kind === "integer" || adminIsAmount(row) || (!row.value_kind && typeof row.built_in === "number");
      }

      // An amount in US dollars (the cost alert threshold): typed with cents, shown with the currency.
      function adminIsAmount(row) {
        return row.value_kind === "decimal";
      }

      function adminMinimum(row) {
        if (adminIsAmount(row)) return typeof row.minimum === "number" ? row.minimum : 0.01;
        return Number.isInteger(row.minimum) ? row.minimum : 1;
      }

      // A whole-number row's highest valid value, or null when the setting has none.
      function adminMaximum(row) {
        return !adminIsAmount(row) && Number.isInteger(row.maximum) ? row.maximum : null;
      }

      // A row's value as the owner reads it (an amount with its currency).
      function adminRowText(row, value) {
        return adminIsAmount(row) ? (adminSet(value) ? adminMoney(value) : t("admin.none")) : adminValueText(value);
      }

      function adminGroupsHtml(level) {
        const all = (_adminView.rows || []).filter((row) => !adminIsList(row));
        const rows = all.filter((row) => adminAccepted(row, level) && !(level === "user" && row.group === ADMIN_INBOX_GROUP));
        if (level === "user" && !rows.some((row) => row.group === ADMIN_MEMORY_GROUP) && all.some((row) => row.group === ADMIN_MEMORY_GROUP)) {
          rows.push(...all.filter((row) => row.group === ADMIN_MEMORY_GROUP).slice(0, 1).map((row) => ({ ...row, _pointerOnly: true })));
        }
        const groups = [];
        for (const row of rows) if (!groups.includes(row.group)) groups.push(row.group);
        return groups.map((group) => {
          const inGroup = rows.filter((row) => row.group === group);
          const keys = [];
          for (const row of inGroup) {
            const key = adminSplit(row.ref).key;
            if (!keys.includes(key)) keys.push(key);
          }
          const html = keys.map((key) => {
            const members = inGroup.filter((row) => adminSplit(row.ref).key === key);
            if (members[0]._pointerOnly) return "";
            if (adminSplit(members[0].ref).member !== null) {
              return adminIsTypedFamily(members) ? adminTypedFamilyHtml(key, members, level) : adminFamilyHtml(key, members, level);
            }
            if (members[0].value_kind === "time_range") return adminTimeRangeHtml(members[0], level);
            if (adminIsNumber(members[0])) return adminNumberHtml(members[0], level);
            if (members[0].value_kind === "choice") return adminChoiceRowHtml(members[0], level);
            if (members[0].value_kind === "choices") return adminChoicesRowHtml(members[0], level);
            return adminSettingHtml(members[0], level, false);
          }).join("");
          const pointer = level === "user" && group === ADMIN_MEMORY_GROUP ? adminBiographyPointerHtml(all) : "";
          return `<h2 class="c-glabel">${escapeHtml(t(group))}</h2><div class="c-group">${html}${pointer}</div>`;
        }).join("");
      }

      // One setting: its title (and, for a scalar, what it does), what it inherits, its source and its switch.
      function adminSettingHtml(row, level, inFamily) {
        const { member } = adminSplit(row.ref);
        const shown = adminShown(row, level);
        const inherited = adminInherited(row, level);
        const label = inFamily ? member : t(row.title_key);
        const own = shown.source === level;
        const links = [];
        if (shown.pending) links.push(`<button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" onclick="adminUndo(this.dataset.ref)">${escapeHtml(t("admin.undo"))}</button>`);
        else if (own) links.push(`<button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" onclick="adminReset(this.dataset.ref)">↺ ${escapeHtml(t("admin.reset"))}</button>`);
        const control = typeof shown.value === "boolean" || typeof row.built_in === "boolean"
          ? `<input type="checkbox" class="c-switch${own ? "" : " c-inh"}" data-ref="${escapeHtml(row.ref)}" aria-label="${escapeHtml(label)}"${shown.value === true ? " checked" : ""} onchange="adminToggle(this)">`
          : `<span class="c-set-value${own ? "" : " c-inh"}">${escapeHtml(adminValueText(shown.value))}</span>`;
        const changed = shown.pending ? `<span class="c-src c-src-changed">${escapeHtml(t("admin.changed"))}</span>` : "";
        return `<div class="c-row c-set${shown.pending ? " c-set-pending" : ""}">
          <div class="c-set-main">
            <span class="c-set-title${inFamily ? " c-mono" : ""}">${escapeHtml(label)}</span>
            ${inFamily ? "" : `<span class="c-row-sub">${escapeHtml(t(row.hint_key))}</span>`}
            <span class="c-row-sub">${escapeHtml(adminInheritHint(shown, inherited, level))}</span>
            ${links.length ? `<span class="c-set-links">${links.join("")}</span>` : ""}
          </div>
          <div class="c-set-side">${changed}${adminChip(shown.source, level)}${control}</div>
        </div>`;
      }

      // A number (memory & context; the video cap and the cost alert): the row shows the value, its source and what
      // applies without an own one; it opens to a field whose "Set" enters the pending set. A value that is not a whole
      // number (an amount: not a sum with at most two decimals) or is under the minimum is said under the field and
      // never enters the set.
      function adminNumberHtml(row, level, typeLabel) {
        const shown = adminShown(row, level);
        const inherited = adminInherited(row, level);
        const own = shown.source === level;
        const open = _adminOpenValue === row.ref;
        const title = typeLabel || t(row.title_key);
        const changed = shown.pending ? `<span class="c-src c-src-changed">${escapeHtml(t("admin.changed"))}</span>` : "";
        const links = [];
        if (shown.pending) links.push(`<button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" onclick="adminUndo(this.dataset.ref)">${escapeHtml(t("admin.undo"))}</button>`);
        else if (own) links.push(`<button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" onclick="adminReset(this.dataset.ref)">↺ ${escapeHtml(t("admin.reset"))}</button>`);
        const min = adminMinimum(row);
        const amount = adminIsAmount(row);
        const field = `admin-num-${row.ref}`;
        const hint = amount ? adminInheritHint({ ...shown, value: adminRowText(row, shown.value) },
          { ...inherited, value: adminRowText(row, inherited.value) }, level, true) : adminInheritHint(shown, inherited, level, true);
        const max = adminMaximum(row);
        const label = amount ? adminFill("admin.num.label_amount", { min: adminMoney(min) })
          : max === null ? adminFill("admin.num.label", { min }) : adminFill("admin.num.label_range", { min, max });
        const input = amount ? `type="text" inputmode="decimal" autocomplete="off"`
          : `type="number" inputmode="numeric" min="${min}"${max === null ? "" : ` max="${max}"`} step="1"`;
        return `<div class="c-item${shown.pending ? " c-set-pending" : ""}">
          <button type="button" class="c-row c-set${open ? " open" : ""}" aria-expanded="${open ? "true" : "false"}" data-ref="${escapeHtml(row.ref)}" onclick="adminToggleValue(this.dataset.ref)">
            <span class="c-row-head"><span class="c-set-title">${escapeHtml(title)}</span>
            <span class="c-row-sub">${escapeHtml(hint)}</span></span>
            <span class="c-set-side">${changed}${adminChip(shown.source, level)}<span class="c-set-value${own ? "" : " c-inh"}">${escapeHtml(adminRowText(row, shown.value))}</span></span>
            ${ADMIN_CHEV}
          </button>
          <div class="c-row-body${open ? "" : " hidden"}">
            <p class="c-hint">${escapeHtml(t(row.hint_key))}</p>
            <div class="c-field"><label for="${escapeHtml(field)}">${escapeHtml(label)}</label>
              <div class="c-inline">
                <input id="${escapeHtml(field)}" class="c-input c-input-num" ${input}
                  value="${escapeHtml(adminSet(shown.value) ? String(shown.value) : "")}" data-ref="${escapeHtml(row.ref)}"
                  aria-describedby="${escapeHtml(field)}-err" onkeydown="if (event.key === 'Enter') adminSetValue(this.dataset.ref)">
                <button type="button" class="c-btn c-sec" data-ref="${escapeHtml(row.ref)}" onclick="adminSetValue(this.dataset.ref)">${escapeHtml(t("admin.num.set"))}</button>
              </div>
              <p class="c-msg c-msg-err hidden" id="${escapeHtml(field)}-err" role="alert"></p>
            </div>
            ${links.length ? `<span class="c-set-links">${links.join("")}</span>` : ""}
          </div>
        </div>`;
      }

      function adminToggleValue(ref) {
        _adminTimeDraft = {};
        _adminOpenValue = _adminOpenValue === ref ? "" : ref;
        renderAdmin();
      }

      // The typed value as a whole number at or above the row's minimum and at or below its maximum (null: none), else
      // the reason it is refused.
      function adminParseNumber(raw, min, max = null) {
        const text = String(raw ?? "").trim();
        if (!/^[0-9]+$/.test(text)) return { error: t("admin.num.not_integer") };
        const value = Number(text);
        if (!Number.isSafeInteger(value)) return { error: t("admin.num.not_integer") };
        if (value < min) return { error: adminFill("admin.num.below_min", { min }) };
        if (max !== null && value > max) return { error: adminFill("admin.num.above_max", { max }) };
        return { value };
      }

      // A typed amount: dollars with at most two decimals (a comma reads as the point), at or above the minimum.
      function adminParseAmount(raw, min) {
        const text = String(raw ?? "").trim().replace(",", ".");
        if (!/^[0-9]+(\.[0-9]{1,2})?$/.test(text)) return { error: t("admin.num.not_amount") };
        const value = Number(text);
        if (!Number.isFinite(value)) return { error: t("admin.num.not_amount") };
        if (value < min) return { error: adminFill("admin.num.below_min_amount", { min: adminMoney(min) }) };
        return { value };
      }

      function adminSetValue(ref) {
        const row = adminRow(ref);
        const input = document.getElementById(`admin-num-${ref}`);
        const error = document.getElementById(`admin-num-${ref}-err`);
        if (!row || !input) return;
        const parsed = adminIsAmount(row) ? adminParseAmount(input.value, adminMinimum(row)) : adminParseNumber(input.value, adminMinimum(row), adminMaximum(row));
        if (parsed.error) {
          if (error) { error.textContent = parsed.error; error.classList.remove("hidden"); }
          return;
        }
        // The value already stored here is no change; any other typed value is (equal to the inherited one, it pins it).
        const stored = row[adminLevel(_adminTarget)];
        if (adminSet(stored) && parsed.value === stored) delete _adminPending[ref];
        else _adminPending[ref] = { value: parsed.value, keep: false };
        _adminPendingTarget = _adminTarget;
        _adminOpenValue = "";
        renderAdmin();
      }

      /* ── Choice rows of a scalar (S5: the voice provider, Lelik's life areas) ── */
      // What a choice row offers (AdminView.options, by row token): its allowed values, their labels per UI language and,
      // for Lelik's areas, each level's value as Lelik reads it (an old stored value mapped to the registry's areas).
      function adminOptions(row) {
        const all = (_adminView && _adminView.options) || {};
        const o = (row && all[row.ref]) || {};
        return { allowed: Array.isArray(o.allowed) ? o.allowed : [], labels: o.labels || {}, reads_as: o.reads_as || {} };
      }

      function adminOptionsOf(key) {
        const all = (_adminView && _adminView.options) || {};
        return all[key] || null;
      }

      function adminChoiceLabel(key, value) {
        if (key === "voice_provider") return adminProviderName(value);
        if (key === "inbox_schedule") return t(`admin.inbox_schedule.${value}`);
        const labels = ((adminOptionsOf(key) || {}).labels || {})[value] || {};
        return labels[_currentLang] || labels.en || String(value);
      }

      // One of a few choices: the row (title, what applies, source, value) opens to a segmented control with "inherit".
      function adminChoiceRowHtml(row, level, label) {
        const key = adminSplit(row.ref).key;
        const title = label || t(row.title_key);
        const shown = adminShown(row, level);
        const own = shown.source === level;
        const open = _adminOpenValue === row.ref;
        const inherited = adminInherited(row, level);
        const changed = shown.pending ? `<span class="c-src c-src-changed">${escapeHtml(t("admin.changed"))}</span>` : "";
        const options = adminOptions(row).allowed.map((v) => ({ value: String(v), label: adminChoiceLabel(key, v) }));
        const hint = adminInheritHint({ ...shown, value: adminModelText(key, shown.value) },
          { ...inherited, value: adminModelText(key, inherited.value) }, level, true);
        return `<div class="c-item${shown.pending ? " c-set-pending" : ""}">
          <button type="button" class="c-row c-set${open ? " open" : ""}" aria-expanded="${open ? "true" : "false"}" data-ref="${escapeHtml(row.ref)}" onclick="adminToggleValue(this.dataset.ref)">
            <span class="c-row-head"><span class="c-set-title">${escapeHtml(title)}</span>
            <span class="c-row-sub">${escapeHtml(hint)}</span></span>
            <span class="c-set-side">${changed}${adminChip(shown.source, level)}<span class="c-set-value${own ? "" : " c-inh"}">${escapeHtml(adminModelText(key, shown.value))}</span></span>
            ${ADMIN_CHEV}
          </button>
          <div class="c-row-body${open ? "" : " hidden"}">
            <p class="c-hint">${escapeHtml(t(row.hint_key))}</p>
            ${adminChoiceField(row, level, title, options, adminInheritLabel(row, level, key))}
          </div>
        </div>`;
      }

      // A value of a list row as Lelik reads it: the server's reading of a level's stored value, else the value itself.
      function adminReadAs(row, source, value) {
        const reads = adminOptions(row).reads_as;
        if (adminSet(value) && source && value === row[source] && Array.isArray(reads[source])) return reads[source];
        return Array.isArray(value) ? value : [];
      }

      // The areas a list row shows marked: the pending list, else what applies (inherited after a pending reset).
      function adminChoicesCurrent(row, level) {
        const pending = _adminPending[row.ref];
        if (pending !== undefined && adminSet(pending.value)) return pending.value;
        if (pending !== undefined) {
          const inherited = adminInherited(row, level);
          return adminReadAs(row, inherited.source, inherited.value);
        }
        const reads = adminOptions(row).reads_as;
        return Array.isArray(reads.effective) ? reads.effective : (Array.isArray(row.effective) ? row.effective : []);
      }

      // Several choices (Lelik's life areas): the row says how many apply; it opens to one pill per area, pressed when
      // it applies. A pill toggles the area in this level's own list (in the registry's order); the list stored here
      // again is no change; reset inherits. An old stored form is said, with what it reads as.
      function adminChoicesRowHtml(row, level) {
        const key = adminSplit(row.ref).key;
        const shown = adminShown(row, level);
        const inherited = adminInherited(row, level);
        const own = shown.source === level;
        const open = _adminOpenValue === row.ref;
        const current = adminChoicesCurrent(row, level);
        const count = (list) => plural("admin.choices.count", list.length);
        const inheritedList = adminReadAs(row, inherited.source, inherited.value);
        const hint = adminInheritHint({ ...shown, value: count(current) }, { ...inherited, value: count(inheritedList) }, level, true);
        const changed = shown.pending ? `<span class="c-src c-src-changed">${escapeHtml(t("admin.changed"))}</span>` : "";
        const pills = adminOptions(row).allowed.map((v) => {
          const on = current.includes(v);
          return `<button type="button" class="c-pill" aria-pressed="${on ? "true" : "false"}" data-ref="${escapeHtml(row.ref)}" data-value="${escapeHtml(v)}" onclick="adminToggleChoice(this.dataset.ref, this.dataset.value)">${escapeHtml(adminChoiceLabel(key, v))}</button>`;
        }).join("");
        const stored = row[level];
        const reads = adminOptions(row).reads_as[level];
        const legacy = !shown.pending && Array.isArray(stored) && Array.isArray(reads) && stored.join(",") !== reads.join(",")
          ? `<div class="c-box">${escapeHtml(adminFill("admin.choices.legacy", { v: stored.join(", ") || t("admin.none") }))}</div>` : "";
        const links = shown.pending
          ? `<button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" onclick="adminUndo(this.dataset.ref)">${escapeHtml(t("admin.undo"))}</button>`
          : own ? `<button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" onclick="adminReset(this.dataset.ref)">↺ ${escapeHtml(t("admin.reset"))}</button>` : "";
        return `<div class="c-item${shown.pending ? " c-set-pending" : ""}">
          <button type="button" class="c-row c-set${open ? " open" : ""}" aria-expanded="${open ? "true" : "false"}" data-ref="${escapeHtml(row.ref)}" onclick="adminToggleValue(this.dataset.ref)">
            <span class="c-row-head"><span class="c-set-title">${escapeHtml(t(row.title_key))}</span>
            <span class="c-row-sub">${escapeHtml(hint)}</span></span>
            <span class="c-set-side">${changed}${adminChip(shown.source, level)}<span class="c-set-value${own ? "" : " c-inh"}">${escapeHtml(count(current))}</span></span>
            ${ADMIN_CHEV}
          </button>
          <div class="c-row-body${open ? "" : " hidden"}">
            <p class="c-hint">${escapeHtml(t(row.hint_key))}</p>
            ${legacy}
            <div class="c-inline" role="group" aria-label="${escapeHtml(t("admin.choices.label"))}">${pills}</div>
            ${links ? `<span class="c-set-links">${links}</span>` : ""}
          </div>
        </div>`;
      }

      function adminToggleChoice(ref, value) {
        const row = adminRow(ref);
        if (!row) return;
        const level = adminLevel(_adminTarget);
        const current = adminChoicesCurrent(row, level).slice();
        const at = current.indexOf(value);
        if (at >= 0) current.splice(at, 1);
        else current.push(value);
        const next = adminOptions(row).allowed.filter((v) => current.includes(v));
        const stored = row[level];
        if (Array.isArray(stored) && stored.length === next.length && stored.every((v, i) => v === next[i])) delete _adminPending[ref];
        else _adminPending[ref] = { value: next, keep: false };
        _adminPendingTarget = _adminTarget;
        renderAdmin();
      }

      // The user card: the biography limits are the account's; one read-only row says so and opens the account card.
      function adminBiographyPointerHtml(rows) {
        const id = adminTargetId(_adminTarget);
        const user = adminUser(id) || {};
        const accountId = ((_adminView && _adminView.read_only) || {}).account_id || user.account_id || "";
        const limits = ADMIN_BIOGRAPHY_KEYS.map((key) => rows.find((row) => row.ref === key)).filter(Boolean);
        const value = limits.length === ADMIN_BIOGRAPHY_KEYS.length
          ? adminFill("admin.bio.value", { f: adminValueText(limits[0].effective), p: adminValueText(limits[1].effective) }) : "";
        const chip = limits.length ? adminChip(limits[0].source, "user") : "";
        if (!accountId) return adminInfoRow(t("admin.bio.title"), t("admin.bio.hint"), value ? `<span class="c-set-value c-inh">${escapeHtml(value)}</span>` : "");
        return `<button type="button" class="c-row c-set" data-id="${escapeHtml(accountId)}" onclick="adminOpenAccount(this.dataset.id)">
          <span class="c-row-head"><span class="c-set-title">${escapeHtml(t("admin.bio.title"))}</span>
          ${value ? `<span class="c-row-sub c-set-value c-inh">${escapeHtml(value)}</span>` : ""}
          <span class="c-row-sub">${escapeHtml(t("admin.bio.hint"))}</span></span>
          <span class="c-set-side">${chip}</span>${ADMIN_CHEV}</button>`;
      }

      // Under the title: with an own value, what applies without it; without one, where the value comes from and that
      // the switch sets one here (owner: a built-in value must not read as fixed).
      function adminInheritHint(shown, inherited, level, typed) {
        if (shown.source === level) {
          return adminFill("admin.without_own", { v: adminValueText(inherited.value), src: t(`admin.src.${inherited.source}`) });
        }
        // A value that already ends a sentence ("вимк.") takes no second full stop from the template.
        const v = adminValueText(shown.value);
        let sentence = t("admin.applies_from");
        if (/[.!?…]$/.test(v)) sentence = sentence.split("{v}.").join("{v}");
        sentence = sentence.split("{from}").join(t(`admin.from.${shown.source}`)).split("{v}").join(v);
        return `${sentence} ${t(`admin.set_here${typed ? "_value" : ""}.${level}`)}`;
      }

      // A family (intent access) is one row, "n of m on · k own", that opens the list of its members.
      function adminFamilyHtml(key, members, level) {
        const open = _adminOpenFamily === key;
        const shown = members.map((row) => adminShown(row, level));
        const on = shown.filter((s) => s.value === true).length;
        const own = shown.filter((s) => s.source === level).length;
        const changed = shown.filter((s) => s.pending).length;
        const chip = changed ? `<span class="c-src c-src-changed">${escapeHtml(plural("admin.changed_n", changed))}</span>` : "";
        const filter = members.length > ADMIN_FILTER_FROM
          ? `<div class="c-field"><label for="admin-family-filter">${escapeHtml(t("admin.family_filter"))}</label>
              <input id="admin-family-filter" class="c-input" type="search" autocomplete="off" value="${escapeHtml(_adminFamilyFilter)}" data-key="${escapeHtml(key)}" oninput="adminFilterFamily(this.dataset.key, this.value)"></div>` : "";
        return `<div class="c-item">
          <button type="button" class="c-row${open ? " open" : ""}" aria-expanded="${open ? "true" : "false"}" data-key="${escapeHtml(key)}" onclick="adminToggleFamily(this.dataset.key)">
            <span class="c-row-head"><span class="c-set-title">${escapeHtml(t(members[0].title_key))}</span>
            <span class="c-row-sub">${escapeHtml(adminFill("admin.family_summary", { on, total: members.length, own }))}</span></span>
            ${chip}${ADMIN_CHEV}
          </button>
          <div class="c-row-body${open ? "" : " hidden"}">
            <p class="c-hint">${escapeHtml(t(members[0].hint_key))}</p>
            ${filter}
            <div class="c-set-list" id="admin-family-${escapeHtml(key)}">${open ? adminFamilyRowsHtml(members, level) : ""}</div>
          </div>
        </div>`;
      }

      function adminFamilyRowsHtml(members, level) {
        const q = _adminFamilyFilter.trim().toLowerCase();
        const rows = members.filter((row) => !q || adminSplit(row.ref).member.toLowerCase().includes(q));
        return rows.length ? rows.map((row) => adminSettingHtml(row, level, true)).join("")
          : `<p class="c-hint">${escapeHtml(t("admin.list_no_match"))}</p>`;
      }

      // A family whose rows are not switches (the owner inbox: one value per item type) is one row, "n types · k own",
      // that opens a row per type with the control of the value's kind.
      function adminIsTypedFamily(members) {
        return !!members[0].value_kind && members[0].value_kind !== "boolean";
      }

      function adminTypedFamilyHtml(key, members, level) {
        const open = _adminOpenFamily === key;
        const shown = members.map((row) => adminShown(row, level));
        const own = shown.filter((s) => s.source === level).length;
        const changed = shown.filter((s) => s.pending).length;
        const chip = changed ? `<span class="c-src c-src-changed">${escapeHtml(plural("admin.changed_n", changed))}</span>` : "";
        return `<div class="c-item">
          <button type="button" class="c-row${open ? " open" : ""}" aria-expanded="${open ? "true" : "false"}" data-key="${escapeHtml(key)}" onclick="adminToggleFamily(this.dataset.key)">
            <span class="c-row-head"><span class="c-set-title">${escapeHtml(t(members[0].title_key))}</span>
            <span class="c-row-sub">${escapeHtml(adminFill("admin.typed_family_summary", { total: members.length, own }))}</span></span>
            ${chip}${ADMIN_CHEV}
          </button>
          <div class="c-row-body${open ? "" : " hidden"}">
            <p class="c-hint">${escapeHtml(t(members[0].hint_key))}</p>
            <div class="c-set-list">${open ? members.map((row) => adminTypeRowHtml(row, level)).join("") : ""}</div>
          </div>
        </div>`;
      }

      // One item type's row of a typed family, labelled by the type, with the control of its value's kind.
      function adminTypeRowHtml(row, level) {
        const type = adminSplit(row.ref).member;
        if (row.value_kind === "time_list") return adminTimeHtml(row, level, type);
        if (row.value_kind === "choice") return adminChoiceRowHtml(row, level, type);
        return adminNumberHtml(row, level, type);
      }

      /* ── Owner-local times: a list of up to four, or one range (the owner inbox) ── */
      const ADMIN_MAX_TIMES = 4;

      function adminTimeOk(text) {
        return /^([01][0-9]|2[0-3]):[0-5][0-9]$/.test(String(text));
      }

      // The times shown in an open row: what is being typed, else what applies (a range as [start, end]).
      function adminTimeParts(row, level) {
        const draft = _adminTimeDraft[row.ref];
        if (Array.isArray(draft)) return draft;
        const value = adminShown(row, level).value;
        if (row.value_kind === "time_range") {
          const m = /^([0-9:]{5})-([0-9:]{5})$/.exec(String(value || ""));
          return m ? [m[1], m[2]] : ["", ""];
        }
        return Array.isArray(value) ? value.slice() : [];
      }

      function adminTimeField(row, label, value, index) {
        const id = `admin-time-${row.ref}-${index}`;
        return `<label for="${escapeHtml(id)}">${escapeHtml(label)}</label>
          <input id="${escapeHtml(id)}" class="c-input" type="time" value="${escapeHtml(value)}" data-ref="${escapeHtml(row.ref)}" data-index="${index}" oninput="adminTimeEdit(this)">`;
      }

      // A time list or a range: the row shows the value, its source and what applies without an own one; it opens to its
      // time fields, and "Set" enters the pending set (a list sorted ascending). Nothing invalid ever enters the set.
      function adminTimeHtml(row, level, label) {
        const shown = adminShown(row, level);
        const inherited = adminInherited(row, level);
        const own = shown.source === level;
        const open = _adminOpenValue === row.ref;
        const range = row.value_kind === "time_range";
        const parts = adminTimeParts(row, level);
        const changed = shown.pending ? `<span class="c-src c-src-changed">${escapeHtml(t("admin.changed"))}</span>` : "";
        const links = [];
        if (shown.pending) links.push(`<button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" onclick="adminUndo(this.dataset.ref)">${escapeHtml(t("admin.undo"))}</button>`);
        else if (own) links.push(`<button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" onclick="adminReset(this.dataset.ref)">↺ ${escapeHtml(t("admin.reset"))}</button>`);
        const fields = range
          ? `<div class="c-field">${adminTimeField(row, t("admin.time.start"), parts[0] || "", 0)}</div>
             <div class="c-field">${adminTimeField(row, t("admin.time.end"), parts[1] || "", 1)}</div>`
          : parts.map((value, i) => `<div class="c-field"><div class="c-inline">${adminTimeField(row, t("admin.time.at"), value, i)}
              <button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" data-index="${i}" onclick="adminTimeRemove(this.dataset.ref, this.dataset.index)">${escapeHtml(t("admin.time.remove"))}</button></div></div>`).join("");
        const add = range || parts.length >= ADMIN_MAX_TIMES ? ""
          : `<button type="button" class="c-btn c-sec" data-ref="${escapeHtml(row.ref)}" onclick="adminTimeAdd(this.dataset.ref)">${escapeHtml(t("admin.time.add"))}</button>`;
        const err = `admin-time-${row.ref}-err`;
        return `<div class="c-item${shown.pending ? " c-set-pending" : ""}">
          <button type="button" class="c-row c-set${open ? " open" : ""}" aria-expanded="${open ? "true" : "false"}" data-ref="${escapeHtml(row.ref)}" onclick="adminToggleValue(this.dataset.ref)">
            <span class="c-row-head"><span class="c-set-title${label ? " c-mono" : ""}">${escapeHtml(label || t(row.title_key))}</span>
            <span class="c-row-sub">${escapeHtml(adminInheritHint(shown, inherited, level, true))}</span></span>
            <span class="c-set-side">${changed}${adminChip(shown.source, level)}<span class="c-set-value${own ? "" : " c-inh"}">${escapeHtml(adminValueText(shown.value))}</span></span>
            ${ADMIN_CHEV}
          </button>
          <div class="c-row-body${open ? "" : " hidden"}">
            ${label ? "" : `<p class="c-hint">${escapeHtml(t(row.hint_key))}</p>`}
            ${open ? fields : ""}
            <div class="c-inline">${open ? add : ""}
              <button type="button" class="c-btn c-sec" data-ref="${escapeHtml(row.ref)}" onclick="adminTimeSet(this.dataset.ref)">${escapeHtml(t("admin.time.set"))}</button></div>
            <p class="c-msg c-msg-err hidden" id="${escapeHtml(err)}" role="alert"></p>
            ${links.length ? `<span class="c-set-links">${links.join("")}</span>` : ""}
          </div>
        </div>`;
      }

      function adminTimeRangeHtml(row, level) {
        return adminTimeHtml(row, level, "");
      }

      function adminTimeEdit(input) {
        const row = adminRow(input.dataset.ref);
        if (!row) return;
        const parts = adminTimeParts(row, adminLevel(_adminTarget)).slice();
        parts[Number(input.dataset.index)] = input.value;
        _adminTimeDraft[row.ref] = parts;
      }

      function adminTimeAdd(ref) {
        const row = adminRow(ref);
        if (!row) return;
        const parts = adminTimeParts(row, adminLevel(_adminTarget)).slice();
        if (parts.length < ADMIN_MAX_TIMES) parts.push("");
        _adminTimeDraft[ref] = parts;
        renderAdmin();
      }

      function adminTimeRemove(ref, index) {
        const row = adminRow(ref);
        if (!row) return;
        const parts = adminTimeParts(row, adminLevel(_adminTarget)).slice();
        parts.splice(Number(index), 1);
        _adminTimeDraft[ref] = parts;
        renderAdmin();
      }

      // The typed times as the stored value: a list sorted ascending, or "HH:MM-HH:MM"; the value already stored here
      // is no change.
      function adminTimeSet(ref) {
        const row = adminRow(ref);
        if (!row) return;
        const level = adminLevel(_adminTarget);
        const parts = adminTimeParts(row, level);
        const range = row.value_kind === "time_range";
        const error = document.getElementById(`admin-time-${ref}-err`);
        const refuse = (key) => {
          if (error) { error.textContent = t(key); error.classList.remove("hidden"); }
        };
        if (!range && !parts.length) return refuse("admin.time.none");
        if (!parts.every(adminTimeOk) || (range && parts.length !== 2)) return refuse("admin.time.invalid");
        if (new Set(parts).size !== parts.length && !range) return refuse("admin.time.duplicate");
        const next = range ? parts.join("-") : parts.slice().sort();
        const stored = row[level];
        const same = range ? stored === next : Array.isArray(stored) && stored.join(",") === next.join(",");
        if (adminSet(stored) && same) delete _adminPending[ref];
        else _adminPending[ref] = { value: next, keep: false };
        _adminPendingTarget = _adminTarget;
        _adminTimeDraft = {};
        _adminOpenValue = "";
        renderAdmin();
      }

      function adminToggleFamily(key) {
        _adminOpenFamily = _adminOpenFamily === key ? "" : key;
        _adminFamilyFilter = "";
        renderAdmin();
      }

      function adminFilterFamily(key, value) {
        _adminFamilyFilter = String(value || "");
        const list = document.getElementById(`admin-family-${key}`);
        const members = ((_adminView && _adminView.rows) || []).filter((row) => adminSplit(row.ref).key === key && adminSplit(row.ref).member !== null);
        if (list) list.innerHTML = adminFamilyRowsHtml(members, adminLevel(_adminTarget));
      }

      /* ── The pending change set (settings) ─────────────────────── */
      function adminPendingCount() {
        return Object.keys(_adminPending).length;
      }

      // A switch moved back to what the row shows without a pending change is no change.
      function adminToggle(input) {
        const row = adminRow(input.dataset.ref);
        if (!row) return;
        if (input.checked === row.effective && !(_adminPending[row.ref] || {}).keep) delete _adminPending[row.ref];
        else _adminPending[row.ref] = { value: input.checked, keep: false };
        _adminPendingTarget = _adminTarget;
        renderAdmin(row.ref);
      }

      // Reset = remove the own value: the row inherits again.
      function adminReset(ref) {
        const row = adminRow(ref);
        if (!row) return;
        delete _adminTimeDraft[ref];
        _adminPending[ref] = { value: null, keep: false };
        _adminPendingTarget = _adminTarget;
        renderAdmin();
      }

      function adminUndo(ref) {
        delete _adminPending[ref];
        delete _adminTimeDraft[ref];
        renderAdmin();
      }

      function adminDiscard() {
        if (!adminPendingCount() || !confirm(t("admin.discard_confirm"))) return;
        _adminPending = {};
        renderAdmin();
      }

      function adminPendingHtml() {
        const n = adminPendingCount();
        if (!_adminTarget || !n) return "";
        return `<div class="c-pending" role="region" aria-label="${escapeHtml(t("admin.review_apply"))}">
          <span class="c-apply-text">${escapeHtml(plural("admin.pending", n))}</span>
          <span class="c-btns">
            <button type="button" class="c-btn c-sec" onclick="adminDiscard()">${escapeHtml(t("admin.discard"))}</button>
            <button type="button" class="c-btn c-pri" onclick="adminReview('settings')">${escapeHtml(t("admin.review_apply"))}</button>
          </span>
        </div>`;
      }

      /* ── Built-in drift (system card) ──────────────────────────── */
      // The code's built-in moved under a SYSTEM override: keep it (re-recorded over the new built-in) or take the
      // code's value (the override goes). Both are changes in the pending set.
      function adminDriftHtml() {
        return ((_adminView && _adminView.rows) || []).filter((row) => row.drift).map((row) => {
          const { member } = adminSplit(row.ref);
          const title = member ? `${t(row.title_key)} · ${member}` : t(row.title_key);
          const pending = _adminPending[row.ref];
          const chosen = pending === undefined ? `<div class="c-btns">
              <button type="button" class="c-btn c-sec" data-ref="${escapeHtml(row.ref)}" onclick="adminDriftKeep(this.dataset.ref)">${escapeHtml(t("admin.drift.keep"))}</button>
              <button type="button" class="c-btn c-sec" data-ref="${escapeHtml(row.ref)}" onclick="adminDriftTake(this.dataset.ref)">${escapeHtml(t("admin.drift.take"))}</button></div>`
            : `<div class="c-btns"><span class="c-src c-src-changed">${escapeHtml(t(adminSet(pending.value) ? "admin.drift.chosen_keep" : "admin.drift.chosen_take"))}</span>
              <button type="button" class="c-lnk" data-ref="${escapeHtml(row.ref)}" onclick="adminUndo(this.dataset.ref)">${escapeHtml(t("admin.undo"))}</button></div>`;
          return `<div class="c-box"><span class="c-box-title">${escapeHtml(t("admin.drift.title"))}</span>
            <p class="c-hint">${escapeHtml(adminFill("admin.drift.text", { setting: title, current: adminValueText(row.drift.current),
              recorded: adminValueText(row.drift.recorded), value: adminValueText(row.system) }))}</p>${chosen}</div>`;
        }).join("");
      }

      function adminDriftKeep(ref) {
        const row = adminRow(ref);
        if (!row) return;
        _adminPending[ref] = { value: row.system, keep: true };
        _adminPendingTarget = _adminTarget;
        renderAdmin();
      }

      function adminDriftTake(ref) {
        adminReset(ref);
      }

      /* ── Access to the system: the whitelist, its own set ──────── */
      function adminListCount() {
        return Object.keys(_adminList).length;
      }

      function adminAccessListHtml() {
        const lists = ((_adminView && _adminView.rows) || []).filter(adminIsList);
        if (!lists.length) return "";
        const group = lists[0].group;
        const blocks = lists.map((row) => {
          const members = row.members.map((m) => {
            const token = `${row.ref}:${m}`;
            const out = _adminList[token] === null;
            return `<div class="c-member${out ? " c-member-out" : ""}"><span class="c-member-name">${escapeHtml(m)}</span>${
              out ? `<span class="c-src c-src-changed">${escapeHtml(t("admin.wl.removed"))}</span><button type="button" class="c-lnk" data-ref="${escapeHtml(token)}" onclick="adminListUndo(this.dataset.ref)">${escapeHtml(t("admin.undo"))}</button>`
                : `<button type="button" class="c-lnk c-lnk-danger" data-ref="${escapeHtml(token)}" onclick="adminListRemove(this.dataset.ref)">${escapeHtml(t("admin.wl.remove"))}</button>`}</div>`;
          });
          const adds = Object.keys(_adminList).filter((token) => _adminList[token] === true && adminSplit(token).key === row.ref).map((token) => `<div class="c-member">
              <span class="c-member-name">${escapeHtml(adminSplit(token).member)}</span><span class="c-src c-src-changed">${escapeHtml(t("admin.wl.added"))}</span>
              <button type="button" class="c-lnk" data-ref="${escapeHtml(token)}" onclick="adminListUndo(this.dataset.ref)">${escapeHtml(t("admin.undo"))}</button></div>`);
          const all = members.concat(adds);
          const placeholder = row.ref === "whitelist_domains" ? "admin.wl.domain_placeholder" : "admin.wl.email_placeholder";
          return `<div class="c-row c-set"><div class="c-set-main">
              <span class="c-set-title">${escapeHtml(t(row.title_key))}</span>
              <span class="c-row-sub">${escapeHtml(t(row.hint_key))}</span>
              <div class="c-set-list">${all.length ? all.join("") : `<p class="c-hint">${escapeHtml(t("admin.wl.empty"))}</p>`}</div>
              <div class="c-inline">
                <input id="admin-add-${escapeHtml(row.ref)}" class="c-input" type="text" autocomplete="off" autocapitalize="none" spellcheck="false"
                  aria-label="${escapeHtml(t(row.title_key))}" placeholder="${escapeHtml(t(placeholder))}" data-key="${escapeHtml(row.ref)}"
                  onkeydown="if (event.key === 'Enter') adminListAdd(this.dataset.key)">
                <button type="button" class="c-btn c-sec" data-key="${escapeHtml(row.ref)}" onclick="adminListAdd(this.dataset.key)">${escapeHtml(t("admin.wl.add"))}</button>
              </div>
            </div></div>`;
        }).join("");
        const n = adminListCount();
        const bar = n ? `<div class="c-apply-bar"><span class="c-apply-text">${escapeHtml(plural("admin.wl.pending", n))}</span>
            <span class="c-btns"><button type="button" class="c-btn c-sec" onclick="adminDiscardList()">${escapeHtml(t("admin.discard"))}</button>
            <button type="button" class="c-btn c-pri" onclick="adminReview('access')">${escapeHtml(t("admin.review_apply"))}</button></span></div>` : "";
        return `<h2 class="c-glabel">${escapeHtml(t(group))}</h2><div class="c-group">${blocks}${bar}</div>`;
      }

      // The member as the server stores it (lowercased, stripped), or "" with the reason shown.
      function adminListMember(key, raw) {
        let value = String(raw || "").trim().toLowerCase();
        if (key === "whitelist_domains" && value.startsWith("@")) value = value.slice(1);
        const email = /^[^@\s:]+@[^@\s:]+\.[^@\s:]*[^@\s:.]$/;
        const domain = /^[^@\s:]+\.[^@\s:]*[^@\s:.]$/;
        const ok = key === "whitelist_domains" ? domain.test(value) : email.test(value);
        if (!ok) {
          showToast(t(key === "whitelist_domains" ? "admin.wl.bad_domain" : "admin.wl.bad_email"), "error");
          return "";
        }
        return value;
      }

      function adminListAdd(key) {
        const row = adminRow(key);
        const input = document.getElementById(`admin-add-${key}`);
        if (!row || !input) return;
        const member = adminListMember(key, input.value);
        if (!member) return;
        const token = `${key}:${member}`;
        if (row.members.includes(member)) {
          if (_adminList[token] === null) delete _adminList[token];      // adding back what waits for removal
          else { showToast(t("admin.wl.dup"), "error"); return; }
        } else if (_adminList[token] === true) {
          showToast(t("admin.wl.dup"), "error");
          return;
        } else {
          _adminList[token] = true;
        }
        _adminPendingTarget = _adminTarget;
        renderAdmin();
        const again = document.getElementById(`admin-add-${key}`);
        if (again && again.focus) again.focus();
      }

      function adminListRemove(token) {
        _adminList[token] = null;
        _adminPendingTarget = _adminTarget;
        renderAdmin();
      }

      function adminListUndo(token) {
        delete _adminList[token];
        renderAdmin();
      }

      function adminDiscardList() {
        if (!adminListCount() || !confirm(t("admin.discard_confirm"))) return;
        _adminList = {};
        renderAdmin();
      }

      /* ── The review dialog: preview, apply, actions ────────────── */
      async function adminReview(kind) {
        const access = kind === "access";
        const changes = access
          ? Object.keys(_adminList).map((ref) => ({ ref, value: _adminList[ref] }))
          : Object.keys(_adminPending).map((ref) => ({ ref, value: _adminPending[ref].value }));
        if (!changes.length || !_adminTarget) return;
        _adminReview = { kind, target: access ? "system" : _adminTarget, changes, preview: null, error: "", resumed: false };
        await adminRunPreview("");
      }

      async function adminAction(action) {
        if (!_adminTarget || !ADMIN_ACTIONS.includes(action)) return;
        _adminReview = { kind: "action", target: _adminTarget, action, preview: null, error: "", resumed: false };
        await adminRunPreview("");
      }

      // The server computes the review (owner decision 4); the page renders it in the UI language.
      async function adminRunPreview(notice) {
        const rv = _adminReview;
        rv.preview = null;
        renderAdminReview(rv, notice, true);
        const r = rv.kind === "action"
          ? await adminPost(`${adminBase(rv.target)}/actions/${encodeURIComponent(rv.action)}/preview`, {})
          : await adminPost(`${adminBase(rv.target)}/preview`, { changes: rv.changes });
        if (_adminReview !== rv || !document.getElementById("admin-review-dialog")) return;   // closed meanwhile
        const body = r.data && typeof r.data === "object" ? r.data : null;
        // A refused preview answers {error, preview}: its lines say which change and why, and its refusal blocks Apply.
        const refused = body && !r.ok && body.preview && typeof body.preview === "object" ? body.preview : null;
        rv.preview = r.ok ? body : refused;
        if (rv.preview && Array.isArray(rv.preview.changes)) {
          rv.preview.changes = rv.preview.changes.map((c) => ({ ...c, ref: adminToken(c.ref) }));
        }
        rv.error = rv.preview ? "" : adminErrorText(r);
        renderAdminReview(rv, notice, false);
      }

      function renderAdminReview(rv, notice, loading) {
        const title = rv.kind === "action" ? t(`admin.action.${rv.action}.title`) : t("admin.review.title");
        let body = `<p class="c-hint">${escapeHtml(adminFill("admin.review.target", { t: adminTargetName(rv.target) }))}</p>`;
        if (notice) body += `<p class="c-msg c-msg-err" role="alert">${escapeHtml(notice)}</p>`;
        if (loading) body += `<p class="c-hint">${escapeHtml(t("admin.review.loading"))}</p>`;
        else if (!rv.preview) body += `<p class="c-msg c-msg-err" role="alert">${escapeHtml(rv.error)}</p>`;
        else body += rv.kind === "action" ? adminActionReviewHtml(rv) : rv.preview.changes.map((c) => adminChangeHtml(c, rv)).join("");
        const refusal = rv.preview && rv.preview.refusal;
        if (refusal) body += `<p class="c-msg c-msg-err" role="alert">${escapeHtml(adminErrorText({ status: 400, data: { refusal } }))}</p>`;
        const canApply = !loading && !!rv.preview && !refusal && !rv.busy;
        const danger = rv.kind === "action" && rv.action === "lock";
        const footer = `<button type="button" class="c-btn c-sec" onclick="closeAdminReview()">${escapeHtml(t("admin.review.cancel"))}</button>
          <button type="button" class="c-btn ${danger ? "c-dng" : "c-pri"}" id="admin-review-apply" onclick="adminApply()"${canApply ? "" : " disabled"}>${escapeHtml(t("admin.review.apply"))}</button>`;
        const content = `<div class="c-review">${body}</div>`;
        const dialog = document.getElementById("admin-review-dialog");
        if (dialog) {
          dialog.querySelector(".modal-title").textContent = title;
          dialog.querySelector(".modal-body").innerHTML = content;
          dialog.querySelector(".modal-footer").innerHTML = footer;
        } else {
          renderModal("admin-review", escapeHtml(title), content, footer);
        }
      }

      function closeAdminReview() {
        _adminReview = null;
        closeModal();
      }

      function adminLine(labelKey, valueHtml) {
        return `<div class="c-change-line"><span class="c-change-k">${escapeHtml(t(labelKey))}</span><span class="c-change-v">${valueHtml}</span></div>`;
      }

      function adminWhoHtml(affected) {
        const count = (affected && affected.count) || 0;
        if (!count) return escapeHtml(t("admin.review.who_none"));
        const ids = (affected && affected.user_ids) || [];
        const names = ids.slice(0, ADMIN_NAMES_SHOWN).map(adminUserName);
        const more = count - names.length;
        let text = plural("admin.review.who_n", count);
        if (names.length) text += `: ${names.join(", ")}`;
        if (more > 0) text += ` ${adminFill("admin.review.more", { n: more })}`;
        return escapeHtml(text);
      }

      // Each effect counts users, but a biography rebuild counts accounts.
      function adminEffectsHtml(effects) {
        const lines = (effects || []).filter((e) => e.effect && e.effect !== "none").map((e) => {
          const key = `admin.effect.${e.effect}`;
          const n = e.effect === "rebuild_biography" ? e.accounts || 0 : e.users || 0;
          return t(`${key}_other`) === `${key}_other` ? e.effect : plural(key, n);
        });
        return escapeHtml(lines.length ? lines.join("; ") : t("admin.review.no_effects"));
      }

      function adminChangeHtml(c, rv) {
        const { member } = adminSplit(c.ref);
        const proof = c.requires_proof ? `<div class="c-box"><span class="c-box-title">${escapeHtml(t("admin.review.proof_title"))}</span>${escapeHtml(t("admin.review.proof_note"))}</div>` : "";
        const invalid = c.invalid ? `<p class="c-msg c-msg-err">${escapeHtml(t(`admin.invalid.${c.invalid}`))}</p>` : "";
        if (rv.kind === "access") {
          const add = c.new === true || (c.new === undefined && c.stored_new === true);
          return `<div class="c-change"><span class="c-change-t">${escapeHtml(adminFill(add ? "admin.wl.change_add" : "admin.wl.change_remove", { m: member || "" }))}</span>
            ${adminLine("admin.review.list", escapeHtml(t(c.title_key)))}
            ${adminLine("admin.review.what", escapeHtml(t(add ? "admin.wl.add_note" : "admin.wl.remove_note")))}
            ${adminLine("admin.review.when", escapeHtml(t(`admin.applies.${c.applies_when || "immediately"}`)))}
            ${adminLine("admin.review.revert", escapeHtml(t(add ? "admin.wl.revert_add" : "admin.wl.revert_remove")))}
            ${invalid}${proof}</div>`;
        }
        const level = adminLevel(rv.target);
        const title = member ? `${t(c.title_key)} · ${member}` : t(c.title_key);
        const valueKey = adminSplit(c.ref).key;
        let change = `${escapeHtml(adminModelText(valueKey, c.old))} ${adminChip(c.source_old, level)} → ${escapeHtml(adminModelText(valueKey, c.new))} ${adminChip(c.source_new, level)}`;
        if (c.stored_old === c.stored_new && adminSet(c.stored_new)) change += ` <span class="c-row-sub">${escapeHtml(t("admin.review.keep_note"))}</span>`;
        const revert = c.revert && adminSet(c.revert.value)
          ? adminFill("admin.revert.set", { v: adminValueText(c.revert.value) }) : t("admin.revert.inherit");
        return `<div class="c-change"><span class="c-change-t">${escapeHtml(title)}</span>
          ${adminLine("admin.review.what", escapeHtml(t(c.hint_key)))}
          ${adminLine("admin.review.change", change)}
          ${adminLine("admin.review.who", adminWhoHtml(c.affected))}
          ${adminLine("admin.review.when", escapeHtml(t(`admin.applies.${c.applies_when}`)))}
          ${adminLine("admin.review.effects", adminEffectsHtml(c.effects))}
          ${adminLine("admin.review.revert", escapeHtml(revert))}
          ${invalid}${proof}</div>`;
      }

      function adminActionReviewHtml(rv) {
        const p = rv.preview;
        const a = rv.action;
        let lines = adminLine("admin.review.what", escapeHtml(t(`admin.action.${a}.what`)))
          + adminLine("admin.review.who", adminWhoHtml(p.affected))
          + adminLine("admin.review.when", escapeHtml(t("admin.applies.immediately")))
          + adminLine("admin.review.effects", adminEffectsHtml(p.effects));
        if (a === "unlock" && p.has_pin !== null && p.has_pin !== undefined) {
          lines += adminLine("admin.review.pin", escapeHtml(t(p.has_pin ? "admin.action.unlock_pin" : "admin.action.unlock_no_pin")));
        }
        lines += adminLine("admin.review.revert", escapeHtml(t(`admin.action.${a}.revert`)));
        return `<div class="c-change"><span class="c-change-t">${escapeHtml(t(`admin.action.${a}.title`))}</span>${lines}</div>`;
      }

      // Apply sends the preview's `expected`; a fresh proof is asked for when the server wants one, then sent again.
      async function adminApply() {
        const rv = _adminReview;
        if (!rv || !rv.preview || rv.preview.refusal || rv.busy) return;
        rv.busy = true;
        const apply = document.getElementById("admin-review-apply");
        if (apply) apply.disabled = true;
        const url = rv.kind === "action"
          ? `${adminBase(rv.target)}/actions/${encodeURIComponent(rv.action)}/apply`
          : `${adminBase(rv.target)}/apply`;
        const body = rv.kind === "action"
          ? { expected: rv.preview.expected || {} }
          : { changes: rv.changes, expected: rv.preview.expected || {} };
        let r = await adminPost(url, body);
        if (adminProofNeeded(r)) {
          if (await stepUpIfLocal()) {
            r = await adminPost(url, body);
          } else if (!rv.resumed) {
            // No passkey on this device: a Google sign-in, which comes back here and reviews the same set again.
            rememberAdminApply(rv);
            window.location.assign("/auth/login/google?next=" + encodeURIComponent(`/cabinet?${adminAddressQuery()}&resume=admin_apply`));
            return;
          }
        }
        rv.busy = false;
        if (_adminReview !== rv) return;
        if (adminProofNeeded(r)) { renderAdminReview(rv, t("admin.proof_failed"), false); return; }
        if (adminStale(r)) { await adminRunPreview(t("admin.refusal.stale")); return; }
        if (!r.ok || (r.data && r.data.applied === false)) { renderAdminReview(rv, adminErrorText(r), false); return; }
        _adminReview = null;
        closeModal();
        if (rv.kind === "settings") _adminPending = {};
        if (rv.kind === "access") _adminList = {};
        showToast(t("admin.applied"), "success");
        if (rv.kind === "action" && (rv.action === "lock" || rv.action === "unlock")) {
          await loadAdminLists();
          renderAdminEntry();
        }
        if (_adminTarget === rv.target) await loadAdminView();
      }

      // The change set waits in sessionStorage across the Google sign-in, never in a URL; storage can refuse.
      function rememberAdminApply(rv) {
        try {
          sessionStorage.setItem(ADMIN_RESUME_KEY, JSON.stringify({ kind: rv.kind, target: rv.target, changes: rv.changes || [], action: rv.action || "" }));
        } catch { /* the owner makes the change again */ }
      }

      // Back from the sign-in: the same set enters the pending set again and is reviewed afresh (a value may have
      // moved meanwhile); Apply then runs with the proof the sign-in gave, never leaving for Google a second time.
      async function adminResume() {
        let saved = null;
        try {
          const raw = sessionStorage.getItem(ADMIN_RESUME_KEY);
          sessionStorage.removeItem(ADMIN_RESUME_KEY);
          saved = raw ? JSON.parse(raw) : null;
        } catch { saved = null; }
        if (!saved || !ADMIN_REVIEW_KINDS.includes(saved.kind) || saved.target !== _adminTarget || !Array.isArray(saved.changes)) return;
        const changes = saved.changes.filter((c) => c && typeof c.ref === "string");
        if (saved.kind === "action") {
          if (!ADMIN_ACTIONS.includes(saved.action)) return;
          _adminReview = { kind: "action", target: saved.target, action: saved.action, preview: null, error: "", resumed: true };
        } else {
          if (!changes.length) return;
          for (const c of changes) {
            if (saved.kind === "access") _adminList[c.ref] = c.value === true ? true : null;
            else _adminPending[c.ref] = { value: adminSet(c.value) ? c.value : null, keep: true };
          }
          _adminPendingTarget = saved.target;
          renderAdmin();
          _adminReview = { kind: saved.kind, target: saved.target, changes, preview: null, error: "", resumed: true };
        }
        await adminRunPreview("");
      }
