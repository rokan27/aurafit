/* FitNetics Dedicated Admin Console Controller — Strict Server-Enforced RBAC */
(() => {
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  const TOKEN_KEY = "aurafit_session_token";
  let token = localStorage.getItem(TOKEN_KEY) || "";
  let viewerRole = "user";
  let mfaPendingToken = "";
  const charts = {};

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  let toastT = null;
  function toast(msg) {
    const el = $("#toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toastT);
    toastT = setTimeout(() => el.classList.add("hidden"), 3400);
  }

  async function api(path, opts = {}) {
    const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(path, { ...opts, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(data.error || `HTTP ${res.status}`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function applyTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    localStorage.setItem("aurafit_admin_theme", t);
    if (window.FitNeticsLogos) {
      let prefs = {};
      try { prefs = JSON.parse(localStorage.getItem("fitnetics_preferences_v5") || "{}"); } catch {}
      window.FitNeticsLogos.applyBrandLogos(prefs.logo_style || "sage", prefs.logo_mode || "auto", t);
    }
  }

  async function checkAccessAndBoot() {
    const savedT = localStorage.getItem("aurafit_admin_theme") || "light";
    applyTheme(savedT);
    if (!token) {
      $("#admin-auth-gate")?.classList.remove("hidden");
      $("#admin-shell")?.classList.add("hidden");
      return;
    }
    try {
      const me = await api("/api/auth/me");
      const ov = await api("/api/admin/overview");
      viewerRole = ov.viewer_role || me.user.role || "admin";
      enterConsole(me.user, ov);
    } catch (err) {
      $("#admin-shell")?.classList.add("hidden");
      $("#admin-auth-gate")?.classList.remove("hidden");
      if (err.status === 403) {
        $("#admin-denied-box")?.classList.remove("hidden");
        $("#admin-login-form")?.classList.add("hidden");
        if ($("#admin-denied-reason")) $("#admin-denied-reason").textContent = err.message;
      } else {
        token = "";
        localStorage.removeItem(TOKEN_KEY);
      }
    }
  }

  function enterConsole(user, initialOverview) {
    $("#admin-auth-gate")?.classList.add("hidden");
    $("#admin-shell")?.classList.remove("hidden");
    if ($("#adm-role-badge")) $("#adm-role-badge").textContent = viewerRole.toUpperCase();
    if ($("#adm-user-name")) $("#adm-user-name").textContent = user.name;
    if ($("#adm-user-email")) $("#adm-user-email").textContent = user.email;
    if ($("#adm-avatar")) $("#adm-avatar").textContent = (user.name || "A").charAt(0).toUpperCase();

    // Hide audit/system nav tabs ONLY visually for support while server enforces RBAC regardless
    const isAdmin = viewerRole === "admin" || viewerRole === "super_admin";
    const isSuper = viewerRole === "super_admin";
    $("#adm-nav-audit")?.classList.toggle("hidden", !isAdmin);
    $("#adm-nav-system")?.classList.toggle("hidden", !isSuper);
    $("#adm-mfa-status-pill").textContent = user.mfa_enabled ? "MFA ACTIVE" : "MFA OFF";
    $("#adm-mfa-disable-box")?.classList.toggle("hidden", !user.mfa_enabled);

    renderOverview(initialOverview);
    loadUsers();
    loadReleases();
    loadAnnouncements();
    if (isAdmin) loadAuditLogs();
    if (isSuper) loadSystemSettings();
  }

  function renderOverview(data) {
    const o = data.overview || {};
    const kpis = [
      ["Total Accounts", o.total_users],
      ["Registered Users", o.registered_users],
      ["DAU / WAU / MAU", `${o.dau} / ${o.wau} / ${o.mau}`],
      ["New (7 Days)", o.new_7d],
      ["Food Logs", o.total_food_logs],
      ["Saved Recipes", o.total_recipes],
      ["Suspended", o.suspended_users],
      ["Active Sessions", o.active_sessions],
    ];
    if ($("#adm-kpi-grid")) {
      $("#adm-kpi-grid").innerHTML = kpis
        .map(([k, v]) => `<div class="kpi-tile"><span class="muted">${k}</span><strong class="num">${v ?? 0}</strong></div>`)
        .join("");
    }
    if (typeof Chart === "undefined") return;

    const gSeries = data.growth_series || [];
    if (charts.growth) charts.growth.destroy();
    const gc = document.getElementById("adm-growth-chart");
    if (gc) {
      charts.growth = new Chart(gc, {
        type: "line",
        data: {
          labels: gSeries.map((x) => x.date.slice(5)),
          datasets: [
            { label: "New Signups", data: gSeries.map((x) => x.registrations), borderColor: "#4f46e5", tension: 0.3 },
            { label: "Food Entries", data: gSeries.map((x) => x.food_logs), borderColor: "#059669", tension: 0.3 },
          ],
        },
        options: { responsive: true, maintainAspectRatio: false },
      });
    }

    const feats = data.feature_usage || [];
    if (charts.feat) charts.feat.destroy();
    const fc = document.getElementById("adm-feature-chart");
    if (fc) {
      charts.feat = new Chart(fc, {
        type: "bar",
        data: {
          labels: feats.map((f) => f.feature),
          datasets: [{ label: "Total Records", data: feats.map((f) => f.count), backgroundColor: "#059669", borderRadius: 6 }],
        },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } },
      });
    }
  }

  async function loadUsers() {
    const q = $("#adm-u-search")?.value.trim() || "";
    const flt = $("#adm-u-filter")?.value || "all";
    const srt = $("#adm-u-sort")?.value || "newest";
    const res = await api(`/api/admin/users?q=${encodeURIComponent(q)}&filter=${encodeURIComponent(flt)}&sort=${encodeURIComponent(srt)}`);
    const users = res.users || [];
    if ($("#adm-users-count")) $("#adm-users-count").textContent = `${users.length} users`;
    const wrap = $("#adm-users-table");
    if (!wrap) return;
    if (!users.length) {
      wrap.innerHTML = `<div class="empty-state"><strong>No matching users</strong><span class="muted">Adjust filter criteria above.</span></div>`;
      return;
    }
    wrap.innerHTML = users
      .map((u) => {
        const stBadge = u.account_status === "suspended"
          ? `<span class="badge-pill danger">Suspended</span>`
          : `<span class="badge-pill">${esc(u.role)}</span>`;
        const verBadge = u.email_verified ? `<span class="ver-badge ver-verified">Verified</span>` : `<span class="badge-pill">Unverified</span>`;
        return `
          <div class="admin-user-card">
            <div class="admin-user-top">
              <div>
                <strong>#${u.id} ${esc(u.name)}</strong> ${u.is_guest ? `<span class="badge-pill">Guest 24h</span>` : ""}
                <div class="muted">${esc(u.email)}</div>
              </div>
              <div class="btn-group">${verBadge}${stBadge}<button type="button" class="btn btn-outline btn-xs" data-ud="${u.id}">Inspect &amp; Manage</button></div>
            </div>
            <div class="admin-meta-row num">
              <span>Joined: ${new Date(u.created_at).toLocaleDateString()}</span>
              <span>Active: ${u.last_active_at ? new Date(u.last_active_at).toLocaleDateString() : "--"}</span>
              <span>Foods: ${u.food_count}</span>
              <span>Recipes: ${u.recipe_count}</span>
              <span>Sessions: ${u.active_sessions} (${esc(u.platforms)})</span>
            </div>
          </div>`;
      })
      .join("");
    wrap.querySelectorAll("[data-ud]").forEach((b) => b.addEventListener("click", () => openUserDetail(Number(b.dataset.ud))));
  }

  async function openUserDetail(uid) {
    const data = await api(`/api/admin/users/${uid}`);
    const a = data.account;
    const n = data.nutrition || {};
    if ($("#adm-ud-title")) $("#adm-ud-title").textContent = `#${a.id} ${a.name} (${a.role})`;
    if ($("#adm-ud-sub")) $("#adm-ud-sub").textContent = `${a.email} · Status: ${a.account_status} · Joined: ${new Date(a.created_at).toLocaleString()}`;
    const isAdmin = viewerRole === "admin" || viewerRole === "super_admin";
    const isSuper = viewerRole === "super_admin";

    const sessionsHtml = (data.sessions || [])
      .map((s) => `<li class="num">${esc(s.device_name)} (${esc(s.platform)}) · Last seen ${new Date(s.last_seen).toLocaleString()}</li>`)
      .join("") || `<li class="muted">No active sessions</li>`;
    const loginsHtml = (data.login_events || [])
      .slice(0, 8)
      .map((l) => `<li class="num">[${esc(l.event_type)}] ${esc(l.ip_address)} · ${esc(l.details)} (${new Date(l.created_at).toLocaleString()})</li>`)
      .join("") || `<li class="muted">No recorded login events</li>`;

    $("#adm-ud-body").innerHTML = `
      <div class="insight-box">
        <h4>Account &amp; Nutrition Profile (Zero Credentials Exposed)</h4>
        <p class="num">Email Verified: <strong>${a.email_verified ? "Yes" : "No"}</strong> · MFA Enabled: <strong>${a.mfa_enabled ? "Yes" : "No"}</strong> · Failed Logins: <strong>${a.failed_login_attempts}</strong></p>
        <p class="num" style="margin-top:0.35rem;">Targets: <strong>${n.daily_calories || "--"} kcal</strong> · P ${n.protein_g || "--"}g · Diet: <strong>${esc(n.dietary_preference || "omnivore")}</strong> · Allergies: <strong>${esc(n.allergies || "None")}</strong></p>
      </div>
      <div class="report-detail-grid">
        <div class="insight-box"><h4>Active Device Sessions (${(data.sessions || []).length})</h4><ul class="action-list">${sessionsHtml}</ul></div>
        <div class="insight-box"><h4>Recent Auth Events</h4><ul class="action-list">${loginsHtml}</ul></div>
      </div>
      <div class="insight-box">
        <h4>Administrative Workflows</h4>
        <div class="btn-group">
          ${isAdmin && a.account_status === "active" ? `<button type="button" class="btn btn-outline btn-xs" id="ud-suspend">Suspend Account</button>` : ""}
          ${isAdmin && a.account_status === "suspended" ? `<button type="button" class="btn btn-primary btn-xs" id="ud-reactivate">Reactivate Account</button>` : ""}
          ${isAdmin && !a.is_guest ? `<button type="button" class="btn btn-outline btn-xs" id="ud-reset-pw">Initiate Password Reset</button>` : ""}
          ${isAdmin ? `<button type="button" class="btn btn-outline btn-xs" id="ud-revoke">Revoke Sessions</button>` : ""}
        </div>
        <div id="ud-reset-out" class="muted" style="margin-top:0.5rem;"></div>
        ${isSuper && !a.is_guest ? `
          <div class="divider"></div>
          <div class="search-bar-row" style="grid-template-columns:1fr auto;">
            <select id="ud-role-sel">
              <option value="user" ${a.role === "user" ? "selected" : ""}>Role: Normal User</option>
              <option value="support" ${a.role === "support" ? "selected" : ""}>Role: Support</option>
              <option value="admin" ${a.role === "admin" ? "selected" : ""}>Role: Admin</option>
              <option value="super_admin" ${a.role === "super_admin" ? "selected" : ""}>Role: Super Admin</option>
            </select>
            <button type="button" id="ud-save-role" class="btn btn-primary btn-xs">Update Role</button>
          </div>
          <div style="margin-top:0.65rem;">
            <button type="button" id="ud-delete" class="btn btn-ghost btn-xs" style="color:var(--danger);">Delete Account Permanently</button>
          </div>` : ""}
      </div>`;

    $("#ud-suspend")?.addEventListener("click", async () => {
      const reason = prompt("Reason for suspending account:", "Policy violation / review") || "Suspended";
      await api(`/api/admin/users/${uid}/suspend`, { method: "POST", body: JSON.stringify({ reason }) });
      toast("User suspended & sessions revoked");
      $("#adm-user-modal")?.classList.add("hidden");
      loadUsers(); loadAuditLogs();
    });
    $("#ud-reactivate")?.addEventListener("click", async () => {
      await api(`/api/admin/users/${uid}/reactivate`, { method: "POST" });
      toast("User reactivated");
      $("#adm-user-modal")?.classList.add("hidden");
      loadUsers(); loadAuditLogs();
    });
    $("#ud-revoke")?.addEventListener("click", async () => {
      const r = await api(`/api/admin/users/${uid}/revoke`, { method: "POST" });
      toast(`Revoked ${r.revoked} session(s)`);
      openUserDetail(uid); loadAuditLogs();
    });
    $("#ud-reset-pw")?.addEventListener("click", async () => {
      const r = await api(`/api/admin/users/${uid}/reset-password`, { method: "POST" });
      $("#ud-reset-out").innerHTML = `One-time reset token (expires in 30m): <code>${esc(r.reset_token)}</code>`;
      toast("Reset token generated & sessions revoked");
      loadAuditLogs();
    });
    $("#ud-save-role")?.addEventListener("click", async () => {
      await api(`/api/admin/users/${uid}/role`, { method: "POST", body: JSON.stringify({ role: $("#ud-role-sel").value }) });
      toast("Role updated");
      openUserDetail(uid); loadUsers(); loadAuditLogs();
    });
    $("#ud-delete")?.addEventListener("click", async () => {
      const typed = prompt(`Type "${a.email}" to confirm permanent audited deletion:`);
      if (typed !== a.email) return toast("Deletion cancelled — email mismatch");
      await api(`/api/admin/users/${uid}`, { method: "DELETE", body: JSON.stringify({ confirm_email: typed }) });
      toast("Account deleted cleanly");
      $("#adm-user-modal")?.classList.add("hidden");
      loadUsers(); loadAuditLogs();
    });
    $("#adm-user-modal")?.classList.remove("hidden");
  }

  async function loadReleases() {
    const res = await api("/api/admin/releases");
    const list = $("#adm-releases-list");
    if (!list) return;
    list.innerHTML = (res.releases || [])
      .map((r) => `
        <div class="food-result-item" style="align-items:flex-start;">
          <div>
            <strong>${esc(r.version_name)} (Build ${r.version_code})</strong>
            <span class="badge-pill">${esc(r.platform)} · ${esc(r.channel)}</span>
            ${r.is_mandatory ? `<span class="badge-pill danger">Mandatory</span>` : `<span class="badge-pill">${esc(r.status)}</span>`}
            <div class="muted">${esc(r.release_title)}</div>
            <div class="food-meta num">Adoption: ${r.checks_count || 0} checks · ${r.started_count || 0} started · ${r.completed_count || 0} completed</div>
          </div>
          ${viewerRole !== "support" ? `<button type="button" class="btn btn-outline btn-xs" data-rel-arch="${r.id}" data-cur-st="${r.status}">${r.status === "published" ? "Archive" : "Publish"}</button>` : ""}
        </div>`)
      .join("");
    list.querySelectorAll("[data-rel-arch]").forEach((b) => {
      b.addEventListener("click", async () => {
        const nextSt = b.dataset.curSt === "published" ? "archived" : "published";
        await api(`/api/admin/releases/${b.dataset.relArch}`, { method: "PATCH", body: JSON.stringify({ status: nextSt }) });
        toast(`Release ${nextSt}`);
        loadReleases();
      });
    });
  }

  async function loadAnnouncements() {
    const res = await api("/api/admin/announcements");
    const list = $("#adm-announcements-list");
    if (!list) return;
    list.innerHTML = (res.announcements || [])
      .map((a) => `
        <div class="food-result-item">
          <div>
            <strong>${esc(a.title)}</strong> <span class="badge-pill">${esc(a.category)} · ${esc(a.target_audience)}</span>
            <div class="muted">${esc(a.message)}</div>
            <div class="food-meta num">Status: ${esc(a.status)} · Read by ${a.read_count || 0} user(s) · ${new Date(a.created_at).toLocaleDateString()}</div>
          </div>
        </div>`)
      .join("");
  }

  async function loadAuditLogs() {
    try {
      const res = await api("/api/admin/audit-logs");
      const list = $("#adm-audit-list");
      if (!list) return;
      list.innerHTML = (res.logs || [])
        .map((l) => `
          <div class="food-result-item">
            <div>
              <strong>${esc(l.action)}</strong> &rarr; <span>${esc(l.target_label || String(l.target_user_id || ""))}</span>
              <div class="food-meta num">Actor: ${esc(l.actor_email)} (${esc(l.actor_role)}) · IP ${esc(l.ip_address)} · ${new Date(l.created_at).toLocaleString()}</div>
              <div class="muted num">${esc(l.metadata_json)}</div>
            </div>
          </div>`)
        .join("") || `<p class="muted">No audit logs recorded yet.</p>`;
    } catch {}
  }

  async function loadSystemSettings() {
    try {
      const res = await api("/api/admin/settings");
      const s = res.settings || {};
      if ($("#sys-allow-guest")) $("#sys-allow-guest").checked = s.allow_guest_mode !== false;
      if ($("#sys-max-fail")) $("#sys-max-fail").value = s.max_failed_logins || 5;
      if ($("#sys-lock-mins")) $("#sys-lock-mins").value = s.lockout_minutes || 10;
      if ($("#sys-maint-banner")) $("#sys-maint-banner").value = s.maintenance_banner || "";
    } catch {}
  }

  document.addEventListener("DOMContentLoaded", () => {
    $$("[data-adm-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const t = btn.dataset.admTab;
        $$("[data-adm-tab]").forEach((b) => b.classList.toggle("active", b === btn));
        $$(".view-section").forEach((s) => s.classList.toggle("active", s.id === `adm-tab-${t}`));
      });
    });

    $("#adm-theme-btn")?.addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next);
    });
    $("#admin-switch-acct-btn")?.addEventListener("click", () => {
      token = "";
      localStorage.removeItem(TOKEN_KEY);
      $("#admin-denied-box")?.classList.add("hidden");
      $("#admin-login-form")?.classList.remove("hidden");
    });
    $("#adm-logout-btn")?.addEventListener("click", async () => {
      try { await api("/api/auth/logout", { method: "POST" }); } catch {}
      token = "";
      localStorage.removeItem(TOKEN_KEY);
      checkAccessAndBoot();
    });
    $("#adm-ud-close")?.addEventListener("click", () => $("#adm-user-modal")?.classList.add("hidden"));
    $("#adm-refresh-all-btn")?.addEventListener("click", checkAccessAndBoot);

    $("#admin-login-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errEl = $("#adm-login-error");
      errEl?.classList.add("hidden");
      try {
        if (mfaPendingToken) {
          const mRes = await api("/api/auth/mfa/verify-login", {
            method: "POST",
            body: JSON.stringify({ mfa_session_token: mfaPendingToken, totp_code: $("#adm-totp")?.value.trim() }),
          });
          mfaPendingToken = "";
          token = mRes.token;
          localStorage.setItem(TOKEN_KEY, token);
          checkAccessAndBoot();
          return;
        }
        const res = await api("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({ email: $("#adm-email")?.value.trim(), password: $("#adm-password")?.value, platform: "web" }),
        });
        if (res.mfa_required) {
          mfaPendingToken = res.mfa_session_token;
          $("#adm-mfa-wrap")?.classList.remove("hidden");
          toast("Enter 6-digit MFA code to finish sign-in");
          return;
        }
        token = res.token;
        localStorage.setItem(TOKEN_KEY, token);
        checkAccessAndBoot();
      } catch (err) {
        if (errEl) { errEl.textContent = err.message; errEl.classList.remove("hidden"); }
      }
    });

    ["#adm-u-search", "#adm-u-filter", "#adm-u-sort"].forEach((s) => $(s)?.addEventListener("input", loadUsers));
    ["#adm-u-filter", "#adm-u-sort"].forEach((s) => $(s)?.addEventListener("change", loadUsers));

    $("#adm-release-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/admin/releases", {
          method: "POST",
          body: JSON.stringify({
            version_name: $("#rel-ver").value.trim(),
            version_code: Number($("#rel-code").value),
            platform: $("#rel-platform").value,
            channel: $("#rel-channel").value,
            release_title: $("#rel-title").value.trim(),
            min_supported_version: $("#rel-min-ver").value.trim(),
            download_url: $("#rel-url").value.trim(),
            sha256_checksum: $("#rel-sha").value.trim(),
            release_notes: $("#rel-notes").value.trim(),
            is_mandatory: $("#rel-mandatory").checked,
            publish_announcement: $("#rel-announce").checked,
          }),
        });
        toast("Release published cleanly");
        loadReleases(); loadAnnouncements(); loadAuditLogs();
      } catch (err) { toast(err.message); }
    });

    $("#adm-announce-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/admin/announcements", {
          method: "POST",
          body: JSON.stringify({
            title: $("#ann-title").value.trim(),
            category: $("#ann-cat").value,
            target_audience: $("#ann-aud").value,
            scheduled_for: $("#ann-sched").value.trim(),
            message: $("#ann-msg").value.trim(),
          }),
        });
        $("#ann-title").value = ""; $("#ann-msg").value = "";
        toast("Announcement created");
        loadAnnouncements(); loadAuditLogs();
      } catch (err) { toast(err.message); }
    });

    $("#adm-sys-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/admin/settings", {
          method: "PUT",
          body: JSON.stringify({
            allow_guest_mode: $("#sys-allow-guest").checked,
            max_failed_logins: Number($("#sys-max-fail").value),
            lockout_minutes: Number($("#sys-lock-mins").value),
            maintenance_banner: $("#sys-maint-banner").value.trim(),
          }),
        });
        toast("System settings saved");
        loadAuditLogs();
      } catch (err) { toast(err.message); }
    });

    $("#adm-mfa-setup-btn")?.addEventListener("click", async () => {
      const r = await api("/api/auth/mfa/setup", { method: "POST" });
      $("#adm-mfa-secret-code").textContent = r.secret;
      $("#adm-mfa-uri").textContent = r.otpauth_uri;
      $("#adm-mfa-setup-box")?.classList.remove("hidden");
    });
    $("#adm-mfa-enable-btn")?.addEventListener("click", async () => {
      try {
        await api("/api/auth/mfa/enable", { method: "POST", body: JSON.stringify({ code: $("#adm-mfa-confirm-code").value.trim() }) });
        toast("Two-Factor Authentication Activated!");
        $("#adm-mfa-setup-box")?.classList.add("hidden");
        checkAccessAndBoot();
      } catch (err) { toast(err.message); }
    });
    $("#adm-mfa-disable-btn")?.addEventListener("click", async () => {
      try {
        await api("/api/auth/mfa/disable", { method: "POST", body: JSON.stringify({ password: $("#adm-mfa-disable-pw").value }) });
        toast("MFA Disabled");
        checkAccessAndBoot();
      } catch (err) { toast(err.message); }
    });

    checkAccessAndBoot();
  });
})();
