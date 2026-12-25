/* FitNetics v5.0 Frontend Controller — DayMark UI, 4 Palettes, Wrapped Stories, Share Cards & Sync */

(() => {
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  const TOKEN_KEY = "aurafit_session_token";
  const PREFS_CACHE_KEY = "fitnetics_preferences_v5";
  const CLIENT_APP_VERSION = "5.1.0";
  const CLIENT_APP_BUILD = 20;

  const UNIT_GRAMS = {
    g: 1,
    kg: 1000,
    ml: 1,
    l: 1000,
    oz: 28.3495,
    tbsp: 15,
    tsp: 5,
    cup: 200,
    katori: 150,
    glass: 250,
  };

  const DEFAULT_PREFS = {
    theme_mode: "system",
    color_palette: "sage",
    logo_style: "sage",
    logo_mode: "auto",
    sidebar_collapsed: false,
    compact_mode: false,
    show_equation_bar: true,
    show_favorites_strip: true,
    show_hero_deck: true,
    show_vibe_strip: true,
    show_tools_grid: true,
    unit_system: "metric",
    calorie_display: "remaining",
    macro_display_mode: "grams",
    fasting_enabled: true,
    hydration_reminders: false,
    online_search_enabled: true,
    show_verification_badges: true,
  };

  const state = {
    token: localStorage.getItem(TOKEN_KEY) || "",
    user: null,
    selectedDate: new Date().toISOString().slice(0, 10),
    rangeDays: 14,
    activeView: "today",
    authMode: "login",
    dashboard: null,
    prefs: { ...DEFAULT_PREFS },
    foodResults: [],
    recipeResults: [],
    recipeDraft: [],
    editingRecipeId: null,
    recipeImageData: "",
    recipeSummaryMode: "per_serving",
    savedRecipes: [],
    portionItem: null,
    portionLogId: null,
    pendingMfaToken: "",
    avatarData: "",
    notifications: [],
    unreadCount: 0,
    sparkMetric: "calories",
    wrappedSlide: 0,
  };

  const VIEW_META = {
    today: ["Dashboard", "Daily calorie balance, macros, meal diary & global food search"],
    nutrition: ["Nutrition Breakdown", "Calories, 23 micronutrients, upper limits & barcode scanner"],
    recipes: ["Recipe Builder", "Create multi-ingredient recipes with live unit & per-serving math"],
    watch: ["Fitness & Smartwatch", "Wearable telemetry, gym PRs, body measurements & challenges"],
    report: ["Reports & Grocery", "Deterministic analytics engine & tailored weekly prep plans"],
    settings: ["Settings", "Appearance, interface toggles, units, profile security & sync"],
  };

  // -------------------------
  // Utilities & Preferences
  // -------------------------

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  let toastTimer = null;
  function showToast(msg) {
    const el = $("#toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 3200);
  }

  function loadCachedPrefs() {
    try {
      const raw = JSON.parse(localStorage.getItem(PREFS_CACHE_KEY) || localStorage.getItem("aurafit_preferences_v4") || "{}");
      if (raw && typeof raw === "object") {
        state.prefs = { ...DEFAULT_PREFS, ...raw };
      }
    } catch {}
  }

  function resolveTheme(mode) {
    if (mode === "dark") return "dark";
    if (mode === "light") return "light";
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function applyPreferencesToUI(reRenderDashboard = false) {
    const p = state.prefs;
    localStorage.setItem(PREFS_CACHE_KEY, JSON.stringify(p));

    const palette = ["paper", "cream", "oled", "sage"].includes(p.color_palette) ? p.color_palette : "sage";
    const effectiveTheme = palette === "oled" ? "dark" : resolveTheme(p.theme_mode);
    document.documentElement.setAttribute("data-palette", palette);
    document.documentElement.setAttribute("data-theme", effectiveTheme);

    const logoStyle = ["sage", "paper", "cream", "oled"].includes(p.logo_style) ? p.logo_style : "sage";
    const logoMode = ["auto", "light", "dark"].includes(p.logo_mode) ? p.logo_mode : "auto";
    if (window.FitNeticsLogos) {
      window.FitNeticsLogos.applyBrandLogos(logoStyle, logoMode, effectiveTheme);
    }

    if (window.AuraFitNative?.setStatusBarTheme) {
      window.AuraFitNative.setStatusBarTheme(effectiveTheme === "dark");
    }
    if ($("#theme-quick-label")) {
      $("#theme-quick-label").textContent = p.theme_mode === "dark" ? "Dark" : p.theme_mode === "light" ? "Light" : "Auto";
    }

    document.body.classList.toggle("sidebar-collapsed", Boolean(p.sidebar_collapsed));
    document.body.classList.toggle("compact-mode", Boolean(p.compact_mode));

    $("#calorie-equation-card")?.classList.toggle("hidden", !p.show_equation_bar);
    $("#favorites-strip")?.classList.toggle("hidden", !p.show_favorites_strip);
    $("#fit-hero-deck")?.classList.toggle("hidden", !p.show_hero_deck);
    $("#vibe-bar-wrap")?.classList.toggle("hidden", !p.show_vibe_strip);
    $("#trend-spark-card")?.classList.toggle("hidden", !p.show_vibe_strip);
    $("#tools-launcher-section")?.classList.toggle("hidden", !p.show_tools_grid);
    $("#fasting-card-block")?.classList.toggle("hidden", !p.fasting_enabled);

    // Sync Settings form & Palette Sheet controls
    $$("[data-pref-palette]").forEach((b) => b.classList.toggle("active", b.dataset.prefPalette === palette));
    $$("[data-pref-theme]").forEach((b) => b.classList.toggle("active", b.dataset.prefTheme === p.theme_mode));
    $$("[data-logo-style]").forEach((b) => b.classList.toggle("active", b.dataset.logoStyle === logoStyle));
    $$("[data-logo-mode]").forEach((b) => b.classList.toggle("active", b.dataset.logoMode === logoMode));
    $$("[data-pref-units]").forEach((b) => b.classList.toggle("active", b.dataset.prefUnits === p.unit_system));
    $$("[data-pref-calmode]").forEach((b) => b.classList.toggle("active", b.dataset.prefCalmode === p.calorie_display));
    $$("[data-pref-macromode]").forEach((b) => b.classList.toggle("active", b.dataset.prefMacromode === p.macro_display_mode));

    if ($("#pref-show-hero")) $("#pref-show-hero").checked = p.show_hero_deck !== false;
    if ($("#pref-show-vibe")) $("#pref-show-vibe").checked = p.show_vibe_strip !== false;
    if ($("#pref-show-tools")) $("#pref-show-tools").checked = p.show_tools_grid !== false;
    if ($("#pref-sidebar-collapsed")) $("#pref-sidebar-collapsed").checked = Boolean(p.sidebar_collapsed);
    if ($("#pref-compact-mode")) $("#pref-compact-mode").checked = Boolean(p.compact_mode);
    if ($("#pref-show-equation")) $("#pref-show-equation").checked = Boolean(p.show_equation_bar);
    if ($("#pref-show-favorites")) $("#pref-show-favorites").checked = Boolean(p.show_favorites_strip);
    if ($("#pref-fasting-enabled")) $("#pref-fasting-enabled").checked = Boolean(p.fasting_enabled);
    if ($("#pref-reminders")) $("#pref-reminders").checked = Boolean(p.hydration_reminders);
    if ($("#pref-online-search")) $("#pref-online-search").checked = Boolean(p.online_search_enabled);
    if ($("#pref-verification-badges")) $("#pref-verification-badges").checked = Boolean(p.show_verification_badges);

    // Update water quick-add button labels for metric vs imperial
    const isImp = p.unit_system === "imperial";
    if ($("#water-add-250")) $("#water-add-250").textContent = isImp ? "+8 fl oz" : "+250ml";
    if ($("#water-add-500")) $("#water-add-500").textContent = isImp ? "+16 fl oz" : "+500ml";
    if ($("#weight-chart-title")) $("#weight-chart-title").textContent = isImp ? "Weight Progression (lb)" : "Weight Progression (kg)";
    if ($("#bm-heading")) $("#bm-heading").textContent = isImp ? "Log Body Measurements (in)" : "Log Body Measurements (cm)";

    if (reRenderDashboard && state.dashboard) {
      renderDashboard(state.dashboard);
    }
  }

  async function persistPreferences(patch) {
    state.prefs = { ...state.prefs, ...patch };
    applyPreferencesToUI(true);
    if (!state.token) return;
    try {
      const res = await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ preferences: patch }),
      });
      if (res?.preferences) {
        state.prefs = { ...DEFAULT_PREFS, ...res.preferences };
        applyPreferencesToUI(false);
      }
      if (state.dashboard?.profile) {
        state.dashboard.profile.preferences = state.prefs;
        state.dashboard.profile.units = state.prefs.unit_system;
        AuraCharts.renderAllCharts(state.dashboard.timeline || [], state.dashboard.profile);
      }
    } catch (err) {
      showToast(err.message || "Could not save setting");
    }
  }

  function fmtWeight(kg) {
    const val = Number(kg || 0);
    if (state.prefs.unit_system === "imperial") {
      return `${(val * 2.20462).toFixed(1)} lb`;
    }
    return `${val.toFixed(1)} kg`;
  }

  function fmtVolume(ml) {
    const val = Number(ml || 0);
    if (state.prefs.unit_system === "imperial") {
      return `${(val / 29.5735).toFixed(0)} fl oz`;
    }
    return `${Math.round(val)} ml`;
  }

  async function api(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    if (state.token) headers["Authorization"] = `Bearer ${state.token}`;
    if (location.protocol === "file:" && typeof window.auraFitOfflineFetch === "function") {
      return window.auraFitOfflineFetch(path, options, headers);
    }
    const resp = await fetch(path, { ...options, headers });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      if (resp.status === 401 && path !== "/api/auth/login" && path !== "/api/auth/register") {
        handleSignOutLocal();
      }
      throw new Error(data.error || `Request failed (${resp.status})`);
    }
    return data;
  }

  function emptyStateHtml(title, subtitle, actionHtml = "") {
    return `
      <div class="empty-state">
        <strong>${escapeHtml(title)}</strong>
        <span class="muted">${escapeHtml(subtitle)}</span>
        ${actionHtml}
      </div>`;
  }

  // -------------------------
  // Auth & Session Boot
  // -------------------------

  function handleSignOutLocal() {
    localStorage.removeItem(TOKEN_KEY);
    state.token = "";
    state.user = null;
    state.dashboard = null;
    $("#app-shell")?.classList.add("hidden");
    $("#mobile-nav")?.classList.add("hidden");
    $("#auth-view")?.classList.remove("hidden");
  }

  function setAuthMode(mode) {
    state.authMode = mode;
    state.pendingMfaToken = "";
    $("#auth-mfa-wrap")?.classList.add("hidden");
    if ($("#auth-mfa-code")) $("#auth-mfa-code").value = "";
    $$("[data-auth-mode]").forEach((b) => b.classList.toggle("active", b.dataset.authMode === mode));
    $("#auth-name-wrap")?.classList.toggle("hidden", mode === "login");
    if ($("#auth-submit-btn")) {
      $("#auth-submit-btn").textContent = mode === "login" ? "Sign In to FitNetics" : "Create Free Account";
    }
    $("#auth-error")?.classList.add("hidden");
  }

  function applyAvatarToElement(el, name, avatarData) {
    if (!el) return;
    if (avatarData && String(avatarData).startsWith("data:image/")) {
      el.innerHTML = `<img src="${escapeHtml(avatarData)}" alt="${escapeHtml(name || "User")}" />`;
    } else {
      el.textContent = (name || "User").charAt(0).toUpperCase();
    }
  }

  function renderSecurityStatus(user) {
    const verified = Boolean(user?.email_verified);
    const mfaOn = Boolean(user?.mfa_enabled);
    if ($("#sec-email-status")) {
      $("#sec-email-status").textContent = user?.is_guest ? "Guest session (upgrade first)" : verified ? "Verified" : "Unverified";
    }
    if ($("#sec-verify-req-btn")) {
      $("#sec-verify-req-btn").classList.toggle("hidden", verified || Boolean(user?.is_guest));
    }
    if ($("#sec-mfa-status")) {
      $("#sec-mfa-status").textContent = user?.is_guest ? "Available after upgrade" : mfaOn ? "Enabled (TOTP)" : "Disabled";
    }
    if ($("#sec-mfa-toggle-btn")) {
      $("#sec-mfa-toggle-btn").textContent = mfaOn ? "Disable 2FA" : "Setup 2FA";
      $("#sec-mfa-toggle-btn").disabled = Boolean(user?.is_guest);
    }
  }

  async function initSession() {
    if (!state.token) {
      $("#auth-view")?.classList.remove("hidden");
      return;
    }
    try {
      const me = await api("/api/auth/me");
      enterApp(me.user, me.profile);
    } catch {
      handleSignOutLocal();
    }
  }

  function enterApp(user, profile) {
    state.user = user;
    state.pendingMfaToken = "";
    $("#auth-view")?.classList.add("hidden");
    $("#app-shell")?.classList.remove("hidden");
    if (window.innerWidth <= 768) {
      $("#mobile-nav")?.classList.remove("hidden");
    } else {
      $("#mobile-nav")?.classList.toggle("hidden", window.innerWidth > 1024);
    }

    if (profile?.preferences) {
      state.prefs = { ...DEFAULT_PREFS, ...profile.preferences };
      applyPreferencesToUI(false);
    }

    const name = user?.name || "User";
    state.avatarData = profile?.avatar_data || "";
    if ($("#sidebar-user-name")) $("#sidebar-user-name").textContent = name;
    applyAvatarToElement($("#sidebar-user-avatar"), name, state.avatarData);
    applyAvatarToElement($("#hero-avatar"), name, state.avatarData);
    $("#guest-upgrade-banner")?.classList.toggle("hidden", !user?.is_guest);
    $("#nav-admin-link")?.classList.toggle("hidden", !user?.is_admin || Boolean(user?.is_guest));
    renderSecurityStatus(user);

    if ($("#date-picker")) $("#date-picker").value = state.selectedDate;
    loadDashboard();
    loadRecipes();
    loadNotifications();
    checkForAppUpdates(false);

    if (profile && profile.onboarding_completed === false) {
      openOnboardingModal(profile);
    }
  }

  function bindAuth() {
    $$("[data-auth-mode]").forEach((btn) => {
      btn.addEventListener("click", () => setAuthMode(btn.dataset.authMode));
    });
    $("#auth-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errEl = $("#auth-error");
      errEl?.classList.add("hidden");
      try {
        if (state.pendingMfaToken) {
          const code = $("#auth-mfa-code")?.value.trim();
          const res = await api("/api/auth/mfa/verify-login", {
            method: "POST",
            body: JSON.stringify({ mfa_session_token: state.pendingMfaToken, code }),
          });
          state.token = res.token;
          localStorage.setItem(TOKEN_KEY, res.token);
          enterApp(res.user, res.profile);
          return;
        }

        const endpoint = state.authMode === "register" ? "/api/auth/register" : "/api/auth/login";
        const res = await api(endpoint, {
          method: "POST",
          body: JSON.stringify({
            name: $("#auth-name")?.value.trim(),
            email: $("#auth-email")?.value.trim(),
            password: $("#auth-password")?.value,
          }),
        });
        if (res.mfa_required && res.mfa_session_token) {
          state.pendingMfaToken = res.mfa_session_token;
          $("#auth-mfa-wrap")?.classList.remove("hidden");
          if ($("#auth-submit-btn")) $("#auth-submit-btn").textContent = "Verify 2FA & Sign In";
          $("#auth-mfa-code")?.focus();
          return;
        }
        state.token = res.token;
        localStorage.setItem(TOKEN_KEY, res.token);
        enterApp(res.user, res.profile);
      } catch (err) {
        if (errEl) {
          errEl.textContent = err.message;
          errEl.classList.remove("hidden");
        }
      }
    });

    $("#toggle-reset-panel-btn")?.addEventListener("click", () => {
      $("#auth-reset-panel")?.classList.toggle("hidden");
    });
    $("#request-reset-btn")?.addEventListener("click", async () => {
      const email = $("#reset-email-input")?.value.trim();
      if (!email) return showToast("Enter your registered email first");
      try {
        const res = await api("/api/auth/request-reset", { method: "POST", body: JSON.stringify({ email }) });
        const hintEl = $("#reset-token-hint");
        if (hintEl) {
          hintEl.textContent = res.reset_token ? `Reset token: ${res.reset_token}` : (res.message || "If registered, check your reset instructions.");
          hintEl.classList.remove("hidden");
        }
        if (res.reset_token && $("#reset-token-input")) $("#reset-token-input").value = res.reset_token;
        showToast(res.message || "Reset requested");
      } catch (err) {
        showToast(err.message);
      }
    });
    $("#confirm-reset-btn")?.addEventListener("click", async () => {
      const token = $("#reset-token-input")?.value.trim();
      const new_password = $("#reset-newpw-input")?.value;
      try {
        const res = await api("/api/auth/confirm-reset", { method: "POST", body: JSON.stringify({ token, new_password }) });
        showToast(res.message || "Password updated — sign in now");
        $("#auth-reset-panel")?.classList.add("hidden");
      } catch (err) {
        showToast(err.message);
      }
    });

    $("#guest-btn")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/auth/guest", { method: "POST" });
        state.token = res.token;
        localStorage.setItem(TOKEN_KEY, res.token);
        enterApp(res.user, res.profile);
        showToast("Temporary Guest session started");
      } catch (err) {
        showToast(err.message);
      }
    });

    $("#guest-upgrade-open-btn")?.addEventListener("click", () => {
      $("#upgrade-guest-modal")?.classList.remove("hidden");
    });
    $("#upgrade-close-btn")?.addEventListener("click", () => $("#upgrade-guest-modal")?.classList.add("hidden"));
    $("#upgrade-cancel-btn")?.addEventListener("click", () => $("#upgrade-guest-modal")?.classList.add("hidden"));
    $("#upgrade-guest-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errEl = $("#upgrade-error");
      errEl?.classList.add("hidden");
      try {
        const res = await api("/api/auth/upgrade-guest", {
          method: "POST",
          body: JSON.stringify({
            name: $("#upg-name")?.value.trim(),
            email: $("#upg-email")?.value.trim(),
            password: $("#upg-password")?.value,
          }),
        });
        state.user = res.user;
        $("#guest-upgrade-banner")?.classList.add("hidden");
        $("#upgrade-guest-modal")?.classList.add("hidden");
        if ($("#sidebar-user-name")) $("#sidebar-user-name").textContent = res.user.name;
        showToast("Account upgraded cleanly — all data preserved!");
        loadDashboard();
      } catch (err) {
        if (errEl) {
          errEl.textContent = err.message;
          errEl.classList.remove("hidden");
        }
      }
    });

    $("#logout-btn")?.addEventListener("click", async () => {
      try { await api("/api/auth/logout", { method: "POST" }); } catch {}
      handleSignOutLocal();
    });
  }

  // -------------------------
  // Navigation & Drawer
  // -------------------------

  function closeMobileDrawer() {
    $("#app-sidebar")?.classList.remove("drawer-open");
    $("#sidebar-backdrop")?.classList.add("hidden");
  }

  function switchView(view) {
    if (!VIEW_META[view]) view = "today";
    state.activeView = view;
    closeMobileDrawer();
    $$(".view-section").forEach((s) => s.classList.toggle("active", s.id === `view-${view}`));
    $$(".nav-item, .mnav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    const [title, subtitle] = VIEW_META[view];
    if ($("#view-title")) $("#view-title").textContent = title;
    if ($("#view-subtitle")) $("#view-subtitle").textContent = subtitle;

    if (view === "recipes") {
      loadRecipeIngredients($("#recipe-ing-search")?.value.trim() || "");
      loadRecipes();
    } else if (view === "watch") {
      loadWorkouts();
      loadMeasurements();
      loadChallenges();
    } else if (view === "report") {
      loadReportHistory();
    } else if (view === "settings") {
      loadLanInfo();
      renderSecurityStatus(state.user);
      checkForAppUpdates(false);
    }
  }

  // -------------------------
  // Dashboard & Meals Rendering
  // -------------------------

  let fastingTick = null;

  async function loadDashboard(silent = false) {
    if (!state.token) return;
    try {
      const data = await api(`/api/dashboard?date=${encodeURIComponent(state.selectedDate)}&range=${state.rangeDays}`);
      state.dashboard = data;
      if (data.profile?.preferences) {
        state.prefs = { ...DEFAULT_PREFS, ...data.profile.preferences };
        applyPreferencesToUI(false);
      }
      renderDashboard(data);
    } catch (err) {
      if (!silent) showToast(err.message);
    }
  }

  function animateNumericText(el, nextNum, fmtFn) {
    if (!el) return;
    const prevNum = Number(el.dataset.animVal);
    el.dataset.animVal = String(nextNum);
    if (!Number.isFinite(prevNum) || prevNum === nextNum || window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches) {
      el.textContent = fmtFn ? fmtFn(nextNum) : String(nextNum);
      return;
    }
    const start = performance.now();
    const dur = 360;
    const step = (now) => {
      const t = Math.min(1, (now - start) / dur);
      const ease = 1 - Math.pow(1 - t, 3);
      const cur = Math.round(prevNum + (nextNum - prevNum) * ease);
      el.textContent = fmtFn ? fmtFn(cur) : String(cur);
      if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  function renderDashboard(data) {
    const p = data.profile;
    const t = data.totals;
    const w = data.wearable;
    const burned = w.active_calories || 0;
    const consumed = t.calories || 0;
    const remaining = p.daily_calories + burned - consumed;

    // Equation & Calorie Ring
    if ($("#eq-goal")) $("#eq-goal").textContent = p.daily_calories;
    animateNumericText($("#eq-food"), consumed, (v) => String(v));
    animateNumericText($("#eq-exercise"), burned, (v) => String(v));
    if ($("#eq-remaining")) {
      animateNumericText($("#eq-remaining"), remaining, (v) => `${v} kcal`);
      $("#eq-remaining").style.color = remaining < 0 ? "var(--danger)" : "var(--accent)";
    }

    if ($("#cal-card-heading")) {
      $("#cal-card-heading").textContent = state.prefs.calorie_display === "consumed" ? "Calories Consumed" : "Remaining Calories";
    }
    if ($("#streak-pill")) $("#streak-pill").textContent = `${data.streak_days || 0}-day streak`;
    animateNumericText($("#cal-consumed"), consumed, (v) => `${v} kcal`);
    if ($("#cal-burned")) $("#cal-burned").textContent = `+${burned} kcal`;
    if ($("#cal-target")) $("#cal-target").textContent = `${p.daily_calories} kcal`;
    AuraCharts.renderCalorieRing($("#calorie-ring"), remaining, p.daily_calories, consumed, burned, state.prefs.calorie_display);

    // Macros (grams vs %)
    const fmtMacro = (val, target) => {
      const pct = Math.min(100, Math.round((val / Math.max(1, target)) * 100));
      if (state.prefs.macro_display_mode === "percent") {
        return `${pct}% (${val}g)`;
      }
      return `${val} / ${target} g`;
    };
    if ($("#fiber-label")) $("#fiber-label").textContent = `Fiber: ${t.fiber_g || 0}g · Sugar: ${t.sugar_g || 0}g`;
    if ($("#macro-p-label")) $("#macro-p-label").textContent = fmtMacro(t.protein_g || 0, p.protein_g);
    if ($("#macro-p-bar")) $("#macro-p-bar").style.width = `${Math.min(100, Math.round(((t.protein_g || 0) / Math.max(1, p.protein_g)) * 100))}%`;
    if ($("#macro-c-label")) $("#macro-c-label").textContent = fmtMacro(t.carbs_g || 0, p.carbs_g);
    if ($("#macro-c-bar")) $("#macro-c-bar").style.width = `${Math.min(100, Math.round(((t.carbs_g || 0) / Math.max(1, p.carbs_g)) * 100))}%`;
    if ($("#macro-f-label")) $("#macro-f-label").textContent = fmtMacro(t.fat_g || 0, p.fat_g);
    if ($("#macro-f-bar")) $("#macro-f-bar").style.width = `${Math.min(100, Math.round(((t.fat_g || 0) / Math.max(1, p.fat_g)) * 100))}%`;

    // Water & Watch Summary
    const waterNow = data.metrics?.water_ml || 0;
    if ($("#water-label")) $("#water-label").textContent = `${fmtVolume(waterNow)} / ${fmtVolume(p.water_ml_target)}`;
    if ($("#dash-steps")) $("#dash-steps").textContent = (w.steps || 0).toLocaleString();
    if ($("#dash-hr")) $("#dash-hr").textContent = w.avg_hr ? `${w.avg_hr} bpm` : "-- bpm";
    if ($("#dash-sleep")) $("#dash-sleep").textContent = `${w.sleep_hours || 0}h`;
    if ($("#sidebar-user-goal")) $("#sidebar-user-goal").textContent = `${p.daily_calories} kcal · BMI ${p.bmi}`;

    // DayMark Hero Cards, Vibe Pills & 7-Day Sparkline
    const firstName = (state.user?.name || "User").split(" ")[0];
    if ($("#hero-greeting-title")) $("#hero-greeting-title").textContent = `Welcome back, ${firstName}`;
    if ($("#hero-greeting-meta")) {
      const alg = p.allergies ? ` · Allergies flagged: ${p.allergies}` : "";
      $("#hero-greeting-meta").textContent = `${String(p.dietary_preference || "omnivore").replace(/_/g, " ")} plan · ${p.daily_calories} kcal goal · ${remaining >= 0 ? `${remaining} left` : `${Math.abs(remaining)} over`}${alg}`;
    }
    if ($("#hero-card-kcal-title")) {
      const targetVal = state.prefs.calorie_display === "consumed" ? consumed : Math.abs(remaining);
      const tailTxt = state.prefs.calorie_display === "consumed" ? "kcal eaten" : (remaining >= 0 ? "kcal left" : "kcal over");
      animateNumericText($("#hero-card-kcal-title"), targetVal, (v) => `${v.toLocaleString()} ${tailTxt}`);
    }
    if ($("#hero-card-kcal-sub")) {
      $("#hero-card-kcal-sub").textContent = `${consumed} logged · ${t.protein_g || 0}g protein · ${(data.foods || []).length} items`;
    }
    if ($("#hero-card-watch-title")) {
      $("#hero-card-watch-title").textContent = `${(w.steps || 0).toLocaleString()} steps · ${fmtVolume(waterNow)}`;
    }
    if ($("#hero-card-watch-sub")) {
      $("#hero-card-watch-sub").textContent = `${burned} kcal burned · ${data.streak_days || 0}-day streak · BMI ${p.bmi}`;
    }
    const activeVibe = (data.metrics?.mood || "locked_in").toLowerCase();
    $$(".vibe-pill").forEach((b) => b.classList.toggle("active", b.dataset.vibe === activeVibe));

    renderTrendSparkline(data);

    state.avatarData = p.avatar_data || "";
    applyAvatarToElement($("#hero-avatar"), state.user?.name || "User", state.avatarData);
    applyAvatarToElement($("#sidebar-user-avatar"), state.user?.name || "User", state.avatarData);

    // Coach Tip
    const pGap = Math.max(0, Math.round(p.protein_g - (t.protein_g || 0)));
    if ($("#coach-message")) {
      $("#coach-message").textContent = consumed === 0
        ? "Search Indian or international dishes above, or log a saved recipe to start today."
        : pGap > 15
          ? `Tip: ${pGap}g protein remaining today — add Paneer, Eggs, Tofu, or a Saved Recipe.`
          : "Strong balance today! Check Daily Nutrient Watch below for vitamins and minerals.";
    }

    // Fasting clock
    updateFastingDisplay(p);

    // Quick Strips: Recent Searches, Favorites, Frequent Foods
    renderQuickStrips(data);

    // Meals
    renderMealsList(data.foods || []);

    // Micronutrients Watch & Breakdown
    renderMicronutrients(data.micronutrients || [], data.exceeded_limits || []);
    renderNutritionSection(data);

    // Watch / Charts / Heatmap
    renderWatchTab(data);

    // Populate Settings Form & Devices
    populateProfileSettings(data);

    // Default search results on first load
    if (!state.foodResults.length && $("#food-search-input")?.value === "") {
      runFoodSearch(false);
    }
  }

  function updateFastingDisplay(profile) {
    clearInterval(fastingTick);
    const lbl = $("#fasting-label");
    const txt = $("#fasting-timer-text");
    const btn = $("#fasting-toggle-btn");
    if (!lbl || !txt || !btn) return;
    const goalHrs = profile.fasting_goal_hours || 16;
    lbl.textContent = `Fasting Window (${goalHrs}:${24 - goalHrs})`;
    const startIso = profile.fasting_start_iso;
    if (!startIso) {
      txt.textContent = "Eating Window";
      btn.textContent = "Start Fast";
      return;
    }
    btn.textContent = "End Fast";
    const paint = () => {
      const elapsedSec = Math.max(0, Math.floor((Date.now() - Date.parse(startIso)) / 1000));
      const h = Math.floor(elapsedSec / 3600);
      const m = Math.floor((elapsedSec % 3600) / 60);
      txt.textContent = `${h}h ${m}m / ${goalHrs}h`;
    };
    paint();
    fastingTick = setInterval(paint, 30000);
  }

  function renderQuickStrips(data) {
    const recEl = $("#recent-searches-strip");
    if (recEl) {
      const recents = data.recent_searches || [];
      recEl.innerHTML = recents.length
        ? `<span class="muted" style="align-self:center;font-size:0.75rem;">Recent:</span>` +
          recents.map((q) => `<button type="button" class="fav-chip" data-recent-q="${escapeHtml(q)}">${escapeHtml(q)}</button>`).join("")
        : "";
      recEl.querySelectorAll("[data-recent-q]").forEach((btn) => {
        btn.addEventListener("click", () => {
          $("#food-search-input").value = btn.dataset.recentQ;
          runFoodSearch(true);
        });
      });
    }

    const favEl = $("#favorites-strip");
    if (favEl) {
      const favs = data.favorites || [];
      favEl.innerHTML = favs.length
        ? favs.map((f, i) => `<button type="button" class="fav-chip" data-fav-idx="${i}">★ ${escapeHtml(f.food_name)} (${f.calories})</button>`).join("")
        : "";
      favEl.querySelectorAll("[data-fav-idx]").forEach((btn) => {
        btn.addEventListener("click", () => openPortionModal(data.favorites[Number(btn.dataset.favIdx)], null));
      });
    }

    const freqEl = $("#frequent-foods-strip");
    if (freqEl) {
      const freq = data.frequent_foods || [];
      freqEl.innerHTML = freq.length
        ? `<span class="muted" style="align-self:center;font-size:0.75rem;">Frequent:</span>` +
          freq.slice(0, 5).map((f, i) => `<button type="button" class="fav-chip" data-freq-idx="${i}">+ ${escapeHtml(f.food_name)} (${f.calories})</button>`).join("")
        : "";
      freqEl.querySelectorAll("[data-freq-idx]").forEach((btn) => {
        btn.addEventListener("click", () => openPortionModal(data.frequent_foods[Number(btn.dataset.freqIdx)], null));
      });
    }
  }

  function renderMealsList(foods) {
    const container = $("#meal-groups-container");
    if (!container) return;
    if ($("#meal-count-label")) $("#meal-count-label").textContent = `${foods.length} item${foods.length === 1 ? "" : "s"}`;

    const slots = [
      { id: "breakfast", title: "Breakfast" },
      { id: "lunch", title: "Lunch" },
      { id: "dinner", title: "Dinner" },
      { id: "snack", title: "Snacks" },
    ];
    container.innerHTML = slots
      .map((slot) => {
        const items = foods.filter((f) => f.meal_type === slot.id);
        const kcalSum = items.reduce((a, b) => a + (b.calories || 0), 0);
        return `
          <div class="meal-slot-card">
            <div class="meal-slot-head">
              <strong>${slot.title} <span class="muted num">(${kcalSum} kcal)</span></strong>
              <button type="button" class="btn btn-ghost btn-xs" data-focus-meal="${slot.id}">+ Add</button>
            </div>
            ${
              items.length
                ? items
                    .map(
                      (item) => `
                  <div class="meal-log-row">
                    <div style="min-width:0;">
                      <strong>${escapeHtml(item.food_name)}</strong>
                      <div class="food-meta num">${escapeHtml(item.serving)} · ${item.calories} kcal · P ${item.protein_g}g · C ${item.carbs_g}g · F ${item.fat_g}g · Fib ${item.fiber_g || 0}g</div>
                    </div>
                    <div class="btn-group">
                      <button type="button" class="btn btn-ghost btn-xs" data-edit-log="${item.id}" title="Adjust portion">Edit</button>
                      <button type="button" class="btn btn-ghost btn-xs" data-fav-log="${item.id}" title="Toggle favorite">${item.is_favorite ? "★" : "☆"}</button>
                      <button type="button" class="btn btn-ghost btn-xs" data-del-log="${item.id}" title="Remove">&times;</button>
                    </div>
                  </div>`
                    )
                    .join("")
                : `<p class="muted" style="font-size:0.8rem;">No ${slot.title.toLowerCase()} logged yet.</p>`
            }
          </div>`;
      })
      .join("");

    container.querySelectorAll("[data-focus-meal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if ($("#meal-type-select")) $("#meal-type-select").value = btn.dataset.focusMeal;
        $("#food-search-input")?.focus();
      });
    });
    container.querySelectorAll("[data-edit-log]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const log = foods.find((x) => x.id === Number(btn.dataset.editLog));
        if (log) openPortionModal(log, log);
      });
    });
    container.querySelectorAll("[data-fav-log]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/food-logs/${btn.dataset.favLog}/favorite`, { method: "POST" });
        loadDashboard(true);
      });
    });
    container.querySelectorAll("[data-del-log]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/food-logs/${btn.dataset.delLog}`, { method: "DELETE" });
        showToast("Meal item removed");
        loadDashboard();
      });
    });
  }

  // -------------------------
  // Global + Indian Food Search & Suggestions
  // -------------------------

  let activeRegion = "all";
  let suggestTimer = null;

  async function loadSearchSuggestions(q) {
    const box = $("#search-suggestions-box");
    if (!box) return;
    if (!q || q.length < 2) {
      box.classList.add("hidden");
      box.innerHTML = "";
      return;
    }
    try {
      const res = await api(`/api/foods/suggestions?q=${encodeURIComponent(q)}`);
      const items = res.suggestions || [];
      if (!items.length) {
        box.classList.add("hidden");
        return;
      }
      box.innerHTML = items
        .map(
          (s) => `
          <button type="button" class="suggestion-row" data-sug-name="${escapeHtml(s.name)}">
            <span><strong>${escapeHtml(s.name)}</strong> <span class="muted">· ${escapeHtml(s.serving)}</span></span>
            <span class="muted num">${s.calories} kcal · ${escapeHtml(s.cuisine)}</span>
          </button>`
        )
        .join("");
      box.classList.remove("hidden");
      box.querySelectorAll("[data-sug-name]").forEach((btn) => {
        btn.addEventListener("click", () => {
          $("#food-search-input").value = btn.dataset.sugName;
          box.classList.add("hidden");
          runFoodSearch(true);
        });
      });
    } catch {
      box.classList.add("hidden");
    }
  }

  async function runFoodSearch(includeOnline = true) {
    const resultsEl = $("#food-search-results");
    if (!resultsEl) return;
    $("#search-suggestions-box")?.classList.add("hidden");

    const q = $("#food-search-input")?.value.trim() || "";
    const cuisine = $("#food-cuisine-filter")?.value || "all";
    const foodGroup = $("#food-group-filter")?.value || "all";
    const sortBy = $("#food-sort-select")?.value || "relevance";

    if (q.length >= 2) {
      resultsEl.innerHTML = `<p class="muted">Searching global &amp; regional databases...</p>`;
    }

    const params = new URLSearchParams({
      q,
      cuisine,
      region: activeRegion,
      food_group: foodGroup,
      sort: sortBy,
      provider: "world",
      save_recent: includeOnline ? "1" : "0",
      online: includeOnline && q.length >= 2 && state.prefs.online_search_enabled ? "1" : "0",
      remaining_kcal: String(Math.max(150, (state.dashboard?.profile?.daily_calories || 2200) - (state.dashboard?.totals?.calories || 0))),
    });

    try {
      const res = await api(`/api/foods/search?${params.toString()}`);
      const items = res.results || [];
      state.foodResults = items;
      if (!items.length) {
        resultsEl.innerHTML = emptyStateHtml(
          "No matching foods found",
          "Try another keyword, ingredient, or add a Custom Food above.",
          `<button type="button" class="btn btn-outline btn-xs" id="empty-custom-trigger">+ Create Custom Food</button>`
        );
        $("#empty-custom-trigger")?.addEventListener("click", () => $("#custom-food-panel")?.classList.remove("hidden"));
        return;
      }

      resultsEl.innerHTML = items
        .map((item, idx) => {
          const verType = item.verification === "usda_reference" ? "ver-usda" : item.verification === "external_off" ? "ver-off" : "ver-verified";
          const verBadge = state.prefs.show_verification_badges
            ? `<span class="ver-badge ${verType}">${escapeHtml(item.verification_label || (item.verified ? "Verified Curated" : "Open Food Facts"))}</span>`
            : "";
          const algList = Array.isArray(item.allergen_warnings) && item.allergen_warnings.length
            ? `<span class="allergy-badge">Allergen: ${escapeHtml(item.allergen_warnings.join(", "))}</span>`
            : "";
          return `
            <div class="food-result-item">
              <div style="min-width:0;">
                <div class="food-title-row">
                  <strong>${escapeHtml(item.name)}</strong>
                  ${verBadge}
                  ${algList}
                </div>
                <div class="food-meta num">
                  ${escapeHtml(item.serving)} · <strong>${item.calories} kcal</strong> · P ${item.protein_g}g · C ${item.carbs_g}g · F ${item.fat_g}g · Fib ${item.fiber_g || 0}g · Sug ${item.sugar_g || 0}g
                </div>
              </div>
              <button type="button" class="btn btn-primary btn-xs" data-log-food-idx="${idx}">+ Log</button>
            </div>`;
        })
        .join("");

      resultsEl.querySelectorAll("[data-log-food-idx]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const item = state.foodResults[Number(btn.dataset.logFoodIdx)];
          if (item) openPortionModal(item, null);
        });
      });

      if (q.length >= 2 && state.dashboard) {
        api("/api/foods/recent").then((r) => {
          state.dashboard.recent_searches = r.recent_searches || [];
          renderQuickStrips(state.dashboard);
        }).catch(() => {});
      }
    } catch (err) {
      resultsEl.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
    }
  }

  // -------------------------
  // Portion Scaler Modal (Custom Weights & Units)
  // -------------------------

  function detectFoodBaseGrams(item) {
    if (item.serving_grams && item.serving_grams > 0) return Number(item.serving_grams);
    const m = String(item.serving || "").match(/(\d+(?:\.\d+)?)\s*(?:g|ml)\b/i);
    return m ? Number(m[1]) : 100;
  }

  function openPortionModal(item, existingLog = null) {
    state.portionItem = item;
    state.portionLogId = existingLog ? existingLog.id : null;
    const baseG = detectFoodBaseGrams(item);
    const title = item.food_name || item.name;
    if ($("#portion-modal-title")) $("#portion-modal-title").textContent = title;
    if ($("#portion-base-info")) $("#portion-base-info").textContent = `Reference: ${item.serving || `${baseG}g`} (${item.calories} kcal)`;
    if ($("#portion-meal-select")) $("#portion-meal-select").value = existingLog?.meal_type || item.meal_type || $("#meal-type-select")?.value || "lunch";

    const isLiquid = /ml|milk|lassi|chaas|coffee|tea|chai|juice|water|soup|shake/i.test(`${title} ${item.serving || ""}`);
    if ($("#portion-unit-select")) {
      $("#portion-unit-select").value = existingLog ? "serving" : (isLiquid ? "ml" : "g");
    }
    if ($("#portion-amount-input")) {
      $("#portion-amount-input").value = existingLog ? "1" : String(baseG);
    }

    const presets = isLiquid
      ? [["100ml", 100, "ml"], ["200ml", 200, "ml"], ["250ml Glass", 250, "ml"], ["500ml", 500, "ml"], ["1 L", 1, "l"]]
      : [["50g", 50, "g"], ["100g", 100, "g"], ["150g", 150, "g"], ["200g", 200, "g"], ["1 Serving", 1, "serving"], ["2 Servings", 2, "serving"]];
    if ($("#portion-presets")) {
      $("#portion-presets").innerHTML = presets
        .map(([lbl, amt, u]) => `<button type="button" class="region-pill" data-p-amt="${amt}" data-p-unit="${u}">${lbl}</button>`)
        .join("");
      $("#portion-presets").querySelectorAll("[data-p-amt]").forEach((b) => {
        b.addEventListener("click", () => {
          $("#portion-amount-input").value = b.dataset.pAmt;
          $("#portion-unit-select").value = b.dataset.pUnit;
          refreshPortionPreview();
        });
      });
    }
    if ($("#portion-confirm-btn")) $("#portion-confirm-btn").textContent = existingLog ? "Update Entry" : "Add to Diary";
    refreshPortionPreview();
    $("#portion-modal")?.classList.remove("hidden");
  }

  function computePortionScale() {
    const item = state.portionItem;
    if (!item) return { scale: 1, label: "1 serving" };
    const amt = Math.max(0.05, Number($("#portion-amount-input")?.value || 1));
    const unit = $("#portion-unit-select")?.value || "serving";
    const baseG = detectFoodBaseGrams(item);
    let scale = 1;
    if (unit === "serving") {
      scale = amt;
    } else if (UNIT_GRAMS[unit]) {
      scale = (amt * UNIT_GRAMS[unit]) / Math.max(1, baseG);
    }
    const label = unit === "serving" ? `${amt} serving${amt === 1 ? "" : "s"}` : `${amt} ${unit}`;
    return { scale, label };
  }

  function refreshPortionPreview() {
    const item = state.portionItem;
    const grid = $("#portion-preview-grid");
    if (!item || !grid) return;
    const { scale } = computePortionScale();
    const s = (k, d = 1) => Number((Number(item[k] || 0) * scale).toFixed(d));
    grid.innerHTML = [
      ["Calories", `${Math.round(Number(item.calories || 0) * scale)} kcal`],
      ["Protein", `${s("protein_g")}g`],
      ["Carbs", `${s("carbs_g")}g`],
      ["Fat", `${s("fat_g")}g`],
      ["Fiber", `${s("fiber_g")}g`],
      ["Sugar", `${s("sugar_g")}g`],
      ["Sodium", `${s("sodium_mg", 0)}mg`],
      ["Calcium", `${s("calcium_mg", 0)}mg`],
      ["Iron", `${s("iron_mg")}mg`],
    ]
      .map(([lbl, val]) => `<div class="nutr-mini-stat"><span>${lbl}</span><br/><strong>${val}</strong></div>`)
      .join("");
  }

  async function confirmPortionModal() {
    const item = state.portionItem;
    if (!item) return;
    const { scale, label } = computePortionScale();
    const meal_type = $("#portion-meal-select")?.value || "lunch";

    try {
      if (state.portionLogId) {
        await api(`/api/food-logs/${state.portionLogId}`, {
          method: "PATCH",
          body: JSON.stringify({ scale, serving: label, meal_type }),
        });
        showToast("Updated portion");
      } else {
        const MICRO_KEYS = [
          "vitamin_a_mcg","vitamin_c_mg","vitamin_d_mcg","vitamin_e_mg","vitamin_k_mcg",
          "vitamin_b1_mg","vitamin_b2_mg","vitamin_b3_mg","vitamin_b6_mg","vitamin_b9_mcg",
          "vitamin_b12_mcg","iron_mg","calcium_mg","magnesium_mg","zinc_mg","potassium_mg",
          "sodium_mg","phosphorus_mg","selenium_mcg","sugar_g","caffeine_mg","cholesterol_mg","saturated_fat_g"
        ];
        const body = {
          log_date: state.selectedDate,
          meal_type,
          food_name: item.food_name || item.name,
          serving: label,
          calories: Math.round(Number(item.calories || 0) * scale),
          protein_g: Number((Number(item.protein_g || 0) * scale).toFixed(1)),
          carbs_g: Number((Number(item.carbs_g || 0) * scale).toFixed(1)),
          fat_g: Number((Number(item.fat_g || 0) * scale).toFixed(1)),
          fiber_g: Number((Number(item.fiber_g || 0) * scale).toFixed(1)),
          source: item.source || "search",
        };
        MICRO_KEYS.forEach((k) => {
          body[k] = Number((Number(item[k] || 0) * scale).toFixed(2));
        });
        await api("/api/food-logs", { method: "POST", body: JSON.stringify(body) });
        showToast(`Logged ${body.food_name} (${label})`);
      }
      $("#portion-modal")?.classList.add("hidden");
      loadDashboard();
    } catch (err) {
      showToast(err.message);
    }
  }

  // -------------------------
  // Micronutrient Watch & MFP Breakdown
  // -------------------------

  let mfpPeriod = "day";
  let nutrFilter = "all";

  function renderMicronutrients(items, exceeded) {
    const badge = $("#limit-status-badge");
    const alertBox = $("#excess-alerts-box");
    const grid = $("#micronutrients-grid");
    if (!badge || !alertBox || !grid) return;

    if (exceeded.length) {
      badge.textContent = `${exceeded.length} Limit Exceeded`;
      badge.classList.add("danger");
      alertBox.classList.remove("hidden");
      alertBox.innerHTML = exceeded
        .map((ex) => {
          const sources = (ex.top_sources || []).map((s) => `${escapeHtml(s.food_name)} (${s.amount} ${ex.unit})`).join(", ");
          return `<div class="excess-alert-row"><div><strong>${escapeHtml(ex.label)}: ${ex.value} / ${ex.limit} ${escapeHtml(ex.unit)}</strong><div class="muted">${sources ? `Sources: ${sources}` : "Above daily limit"}</div></div><span class="excess-tag num">+${ex.excess} ${escapeHtml(ex.unit)} over</span></div>`;
        })
        .join("");
    } else {
      badge.textContent = "Within Limits";
      badge.classList.remove("danger");
      alertBox.classList.add("hidden");
    }

    const keys = new Set(["vitamin_c_mg", "vitamin_d_mcg", "vitamin_b12_mcg", "iron_mg", "calcium_mg", "caffeine_mg", "sodium_mg", "sugar_g"]);
    grid.innerHTML = items
      .filter((m) => keys.has(m.key))
      .map(
        (m) => `
        <div class="micro-tile ${m.status === "over" ? "is-over" : ""}">
          <div class="micro-tile-top"><strong>${escapeHtml(m.label)}</strong><span class="num">${m.pct}%</span></div>
          <div class="muted num">${m.value} / ${m.target} ${escapeHtml(m.unit)}</div>
          <div class="progress-track"><div class="micro-fill ${m.status === "over" ? "over" : m.status === "low" ? "low" : ""}" style="width:${Math.min(100, m.pct)}%"></div></div>
        </div>`
      )
      .join("");
  }

  function renderNutritionSection(data) {
    const profile = data.profile;
    const isWeek = mfpPeriod === "week";
    const activeTotals = isWeek && data.week_totals ? data.week_totals : data.totals;
    const activeMeals = isWeek && data.meal_calories?.week ? data.meal_calories.week : (data.meal_calories?.day || {});
    const items = data.micronutrients || [];
    const exceeded = data.exceeded_limits || [];
    const boosters = data.nutrient_recommendations || [];

    if ($("#mfp-cal-chart-title")) $("#mfp-cal-chart-title").textContent = isWeek ? "7-Day Calorie Trend" : "Calories by Meal";
    if ($("#mfp-cal-period-label")) $("#mfp-cal-period-label").textContent = isWeek ? "7-Day Average" : data.selected_date;
    if ($("#mfp-cal-goal-pill")) $("#mfp-cal-goal-pill").textContent = `Goal: ${profile.daily_calories} kcal`;

    const totalMealCal = Math.max(1, (activeMeals.breakfast || 0) + (activeMeals.lunch || 0) + (activeMeals.dinner || 0) + (activeMeals.snack || 0));
    const mealDefs = [
      { key: "breakfast", label: "Breakfast", color: "#3b82f6" },
      { key: "lunch", label: "Lunch", color: "#059669" },
      { key: "dinner", label: "Dinner", color: "#d97706" },
      { key: "snack", label: "Snacks", color: "#4f46e5" },
    ];
    if ($("#mfp-meal-rows")) {
      $("#mfp-meal-rows").innerHTML = mealDefs
        .map((m) => {
          const val = activeMeals[m.key] || 0;
          const pct = Math.round((val / totalMealCal) * 100);
          return `<div class="mfp-meal-row"><div class="mfp-meal-left"><span class="swatch-dot" style="background:${m.color}"></span><strong>${m.label}</strong></div><span class="num">${pct}% &middot; <strong>${val} kcal</strong></span></div>`;
        })
        .join("");
    }
    if ($("#mfp-total-cal")) $("#mfp-total-cal").textContent = `${activeTotals.calories || 0} kcal`;
    const burn = isWeek ? 0 : (data.wearable?.active_calories || 0);
    if ($("#mfp-net-cal")) $("#mfp-net-cal").textContent = `${(activeTotals.calories || 0) - burn} kcal`;
    if ($("#mfp-goal-cal")) $("#mfp-goal-cal").textContent = `${profile.daily_calories} kcal`;
    AuraCharts.renderMfpCaloriesChart(activeMeals, mfpPeriod, data.timeline || [], profile.daily_calories);

    // Nutrients Table
    const minGoals = items.filter((m) => m.kind === "min" && m.key !== "fiber_g");
    const metCount = minGoals.filter((m) => m.pct >= 50).length;
    if ($("#nutr-adequacy-badge")) $("#nutr-adequacy-badge").textContent = `${metCount} / ${minGoals.length} >= 50% RDA`;
    if ($("#nutr-excess-detail")) {
      if (exceeded.length && !isWeek) {
        $("#nutr-excess-detail").innerHTML = $("#excess-alerts-box")?.innerHTML || "";
        $("#nutr-excess-detail").classList.remove("hidden");
      } else {
        $("#nutr-excess-detail").classList.add("hidden");
      }
    }

    const macroRows = [
      { key: "protein_g", label: "Protein", unit: "g", groupTag: "macros", target: profile.protein_g, kind: "min", value: activeTotals.protein_g || 0, contributors: [] },
      { key: "carbs_g", label: "Carbohydrates", unit: "g", groupTag: "macros", target: profile.carbs_g, kind: "max", value: activeTotals.carbs_g || 0, contributors: [] },
      { key: "fat_g", label: "Total Fat", unit: "g", groupTag: "macros", target: profile.fat_g, kind: "max", value: activeTotals.fat_g || 0, contributors: [] },
    ];
    const allRows = [
      ...macroRows,
      ...items.map((m) => ({
        ...m,
        groupTag: ["fiber_g", "sugar_g", "saturated_fat_g", "cholesterol_mg"].includes(m.key)
          ? "macros"
          : (m.category === "vitamin" ? "vitamins" : "minerals"),
        value: isWeek ? (activeTotals[m.key] ?? 0) : m.value,
      })),
    ].map((r) => {
      const diff = Number((r.target - r.value).toFixed(1));
      const isOver = r.kind === "max" && r.value > r.target;
      const pct = Math.round((r.value / Math.max(0.1, r.target)) * 100);
      return { ...r, diff, isOver, pct };
    });

    const filteredRows = allRows.filter((r) => {
      if (nutrFilter === "all") return true;
      if (nutrFilter === "over") return r.isOver;
      if (nutrFilter === "low") return r.kind === "min" && r.pct < 50;
      return r.groupTag === nutrFilter;
    });

    const tableEl = $("#mfp-nutrients-table");
    if (tableEl) {
      tableEl.innerHTML = filteredRows.length
        ? filteredRows
            .map((r, i) => {
              const leftClass = r.isOver ? "mfp-left-over" : r.kind === "min" && r.pct >= 80 ? "mfp-left-ok" : "muted";
              const fillClass = r.isOver ? "over" : r.kind === "min" && r.pct < 40 ? "low" : "";
              const sources = (r.contributors || []).map((c) => `${escapeHtml(c.food_name)} (${c.amount} ${r.unit})`).join(", ");
              return `
                <div>
                  <button type="button" class="mfp-row-btn" data-mfp-expand="${i}">
                    <div class="mfp-row-cols num">
                      <strong>${escapeHtml(r.label)}</strong>
                      <span>${r.value} ${escapeHtml(r.unit)}</span>
                      <span class="muted">${r.target} ${escapeHtml(r.unit)}</span>
                      <span class="${leftClass}">${r.diff} ${escapeHtml(r.unit)}</span>
                    </div>
                    <div class="progress-track"><div class="micro-fill ${fillClass}" style="width:${Math.min(100, r.pct)}%"></div></div>
                  </button>
                  <div class="mfp-row-sources hidden" id="mfp-src-${i}">
                    ${sources ? `Top sources: ${sources}` : "No logged contributors for this nutrient today."}
                  </div>
                </div>`;
            })
            .join("")
        : emptyStateHtml("No matching nutrients", "Change the filter above to view other nutrients.");

      tableEl.querySelectorAll("[data-mfp-expand]").forEach((b) => {
        b.addEventListener("click", () => $(`#mfp-src-${b.dataset.mfpExpand}`)?.classList.toggle("hidden"));
      });
    }

    const boostersEl = $("#nutrition-boosters");
    if (boostersEl) {
      boostersEl.innerHTML = boosters.length
        ? boosters
            .map(
              (b, idx) => `
              <div class="food-result-item">
                <div><strong>${escapeHtml(b.name)}</strong><div class="food-meta">${escapeHtml((b.boosts || []).join(" · "))} · ${b.calories} kcal</div></div>
                <button type="button" class="btn btn-outline btn-xs" data-boost-idx="${idx}">+ Log</button>
              </div>`
            )
            .join("")
        : `<p class="muted">Vitamins and minerals are balanced today.</p>`;
      boostersEl.querySelectorAll("[data-boost-idx]").forEach((b) => {
        b.addEventListener("click", () => openPortionModal(boosters[Number(b.dataset.boostIdx)], null));
      });
    }

    // Macros Comparison Table
    const cG = activeTotals.carbs_g || 0;
    const fG = activeTotals.fat_g || 0;
    const pG = activeTotals.protein_g || 0;
    const totK = Math.max(1, cG * 4 + fG * 9 + pG * 4);
    const gTotK = Math.max(1, profile.carbs_g * 4 + profile.fat_g * 9 + profile.protein_g * 4);
    if ($("#mfp-macros-table")) {
      $("#mfp-macros-table").innerHTML = [
        ["Carbohydrates", `${cG}g`, Math.round((cG * 400) / totK), Math.round((profile.carbs_g * 400) / gTotK), "#d97706"],
        ["Healthy Fats", `${fG}g`, Math.round((fG * 900) / totK), Math.round((profile.fat_g * 900) / gTotK), "#dc2626"],
        ["Protein", `${pG}g`, Math.round((pG * 400) / totK), Math.round((profile.protein_g * 400) / gTotK), "#059669"],
      ]
        .map(
          ([lbl, g, act, goal, col]) => `
          <div class="mfp-row-btn" style="cursor:default;">
            <div class="mfp-row-cols num">
              <strong style="color:${col}">${lbl}</strong><span>${g}</span><span><strong>${act}%</strong></span><span class="muted">${goal}%</span>
            </div>
            <div class="progress-track"><div class="micro-fill" style="width:${Math.min(100, act)}%;background:${col}"></div></div>
          </div>`
        )
        .join("");
    }
    AuraCharts.renderMfpMacrosChart(cG, fG, pG);
  }

  // -------------------------
  // Barcode Camera Scanner
  // -------------------------

  let camStream = null;
  let camTimer = null;
  let zxingReader = null;
  let nutrFacing = "environment";

  function stopBarcodeScanner() {
    clearInterval(camTimer);
    if (zxingReader) { try { zxingReader.reset(); } catch {} }
    if (camStream) { camStream.getTracks().forEach((t) => t.stop()); camStream = null; }
    if ($("#nutr-cam-toggle-btn")) $("#nutr-cam-toggle-btn").textContent = "Start Camera";
    $("#barcode-cam-panel")?.classList.add("hidden");
  }

  function loadZxingLibrary() {
    if (typeof ZXing !== "undefined" && ZXing.BrowserMultiFormatReader) return Promise.resolve(true);
    return new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = location.protocol === "file:" ? "./static/vendor/zxing.min.js" : "/static/vendor/zxing.min.js";
      s.onload = () => resolve(true);
      s.onerror = () => resolve(false);
      document.head.appendChild(s);
    });
  }

  async function startBarcodeStream(videoEl, statusEl) {
    if (camStream) {
      stopBarcodeScanner();
      if (statusEl) statusEl.textContent = "Camera stopped.";
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      if (statusEl) statusEl.textContent = "Camera unavailable — use Lookup or Scan Image.";
      return;
    }
    try {
      camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: nutrFacing } });
      videoEl.srcObject = camStream;
      await videoEl.play().catch(() => {});
      if ($("#nutr-cam-toggle-btn")) $("#nutr-cam-toggle-btn").textContent = "Stop Camera";
      if ("BarcodeDetector" in window) {
        const det = new BarcodeDetector({ formats: ["ean_13", "ean_8", "upc_a", "upc_e", "code_128"] });
        if (statusEl) statusEl.textContent = "Scanning live — point camera at barcode.";
        camTimer = setInterval(async () => {
          if (!camStream || videoEl.readyState < 2) return;
          try {
            const codes = await det.detect(videoEl);
            if (codes.length && codes[0].rawValue) {
              stopBarcodeScanner();
              lookupBarcode(codes[0].rawValue);
            }
          } catch {}
        }, 450);
      } else {
        await loadZxingLibrary();
        if (typeof ZXing !== "undefined" && ZXing.BrowserMultiFormatReader) {
          if (statusEl) statusEl.textContent = "Scanning with ZXing...";
          zxingReader = new ZXing.BrowserMultiFormatReader();
          zxingReader.decodeFromVideoElement(videoEl, (res) => {
            if (res?.text) {
              stopBarcodeScanner();
              lookupBarcode(res.text);
            }
          });
        }
      }
    } catch (err) {
      if (statusEl) statusEl.textContent = `Camera blocked: ${err.message}. Enter barcode manually.`;
    }
  }

  async function lookupBarcode(codeInput) {
    const code = (codeInput || $("#nutr-barcode-input")?.value || $("#food-search-input")?.value || "").trim();
    if (!code) return showToast("Enter a barcode number (e.g. 8901262010016)");
    try {
      const res = await api(`/api/foods/barcode/${encodeURIComponent(code)}`);
      const f = res.food;
      const card = $("#barcode-preview-card");
      if (card) {
        card.classList.remove("hidden");
        card.innerHTML = `
          <div class="card-head">
            <div><strong>${escapeHtml(f.name)}</strong><div class="muted">${escapeHtml(f.serving)} · Barcode ${escapeHtml(code)}</div></div>
            <button type="button" class="btn btn-primary btn-xs" id="barcode-log-found-btn">+ Log Food</button>
          </div>
          <div class="nutr-preview-grid num">
            <div class="nutr-mini-stat"><strong>${f.calories} kcal</strong></div>
            <div class="nutr-mini-stat">Protein <strong>${f.protein_g}g</strong></div>
            <div class="nutr-mini-stat">Carbs <strong>${f.carbs_g}g</strong></div>
            <div class="nutr-mini-stat">Fat <strong>${f.fat_g}g</strong></div>
            <div class="nutr-mini-stat">Fiber <strong>${f.fiber_g || 0}g</strong></div>
            <div class="nutr-mini-stat">Sugar <strong>${f.sugar_g || 0}g</strong></div>
          </div>`;
        $("#barcode-log-found-btn")?.addEventListener("click", () => openPortionModal(f, null));
      } else {
        openPortionModal(f, null);
      }
      showToast(`Found: ${f.name}`);
    } catch (err) {
      showToast(err.message || "Barcode not found — try adding Custom Food.");
    }
  }

  // -------------------------
  // Recipe Builder Workspace (Real Calculations, Unit Scaling, Full CRUD)
  // -------------------------

  function calcIngScale(ing) {
    const amt = Math.max(0, Number(ing.amount ?? ing.qty ?? 1));
    const unit = String(ing.unit || "serving").toLowerCase();
    const baseG = Math.max(1, Number(ing.base_grams || ing.serving_grams || 100));
    if (["piece", "pieces", "pc", "pcs", "serving", "servings", "unit", "pack"].includes(unit)) return amt;
    if (UNIT_GRAMS[unit]) return (amt * UNIT_GRAMS[unit]) / baseG;
    return amt;
  }

  function addIngredientToDraft(item) {
    const baseG = detectFoodBaseGrams(item);
    const defaultLiquid = /ml|l\b|milk|oil|water/i.test(`${item.name} ${item.serving || ""}`);
    state.recipeDraft.push({
      ...item,
      base_grams: baseG,
      amount: baseG,
      unit: defaultLiquid ? "ml" : "g",
    });
    renderRecipeDraft();
    showToast(`Added ${item.name} to recipe`);
  }

  function computeRecipeLiveTotals() {
    const servings = Math.max(1, Number($("#recipe-servings-input")?.value || 1));
    const keys = [
      "calories", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g",
      "sodium_mg", "calcium_mg", "iron_mg", "magnesium_mg", "zinc_mg", "potassium_mg", "vitamin_c_mg",
    ];
    const total = {};
    keys.forEach((k) => { total[k] = 0; });
    state.recipeDraft.forEach((ing) => {
      const sc = calcIngScale(ing);
      keys.forEach((k) => {
        total[k] += Number(ing[k] || 0) * sc;
      });
    });
    const per = {};
    keys.forEach((k) => {
      per[k] = total[k] / servings;
    });
    return { total, per, servings };
  }

  function renderRecipeDraft() {
    const listEl = $("#recipe-draft-list");
    const summaryEl = $("#recipe-live-summary");
    if ($("#recipe-ing-count")) $("#recipe-ing-count").textContent = String(state.recipeDraft.length);
    if (!listEl || !summaryEl) return;

    if (!state.recipeDraft.length) {
      listEl.innerHTML = emptyStateHtml(
        "No ingredients added yet",
        "Search Rice, Paneer, Onion, Tomato, Oil, or Chia Seeds above to assemble your recipe."
      );
      summaryEl.innerHTML = emptyStateHtml("Add ingredients to calculate", "Calories, macros, fiber, sugar & micronutrients update automatically.");
      return;
    }

    const UNIT_OPTIONS = ["g", "kg", "ml", "l", "cup", "tbsp", "tsp", "katori", "glass", "oz", "piece", "serving"];
    listEl.innerHTML = state.recipeDraft
      .map((ing, idx) => {
        const sc = calcIngScale(ing);
        const kcal = Math.round(Number(ing.calories || 0) * sc);
        const p = (Number(ing.protein_g || 0) * sc).toFixed(1);
        const c = (Number(ing.carbs_g || 0) * sc).toFixed(1);
        const f = (Number(ing.fat_g || 0) * sc).toFixed(1);
        const opts = UNIT_OPTIONS.map((u) => `<option value="${u}" ${u === (ing.unit || "g") ? "selected" : ""}>${u}</option>`).join("");
        return `
          <div class="recipe-ing-row">
            <div style="min-width:0;">
              <strong>${escapeHtml(ing.name)}</strong>
              <div class="food-meta num">${kcal} kcal · P ${p}g · C ${c}g · F ${f}g · Base ${ing.base_grams}g</div>
            </div>
            <input type="number" step="1" min="0.1" value="${ing.amount}" data-ing-amt="${idx}" aria-label="Amount" />
            <select data-ing-unit="${idx}" aria-label="Unit">${opts}</select>
            <button type="button" class="btn btn-ghost btn-xs" data-ing-del="${idx}" title="Remove">&times;</button>
          </div>`;
      })
      .join("");

    listEl.querySelectorAll("[data-ing-amt]").forEach((inp) => {
      inp.addEventListener("input", () => {
        state.recipeDraft[Number(inp.dataset.ingAmt)].amount = Math.max(0.1, Number(inp.value || 0.1));
        updateRecipeLiveSummaryOnly();
        const row = inp.closest(".recipe-ing-row");
        const ing = state.recipeDraft[Number(inp.dataset.ingAmt)];
        const sc = calcIngScale(ing);
        const meta = row?.querySelector(".food-meta");
        if (meta) {
          meta.textContent = `${Math.round(Number(ing.calories || 0) * sc)} kcal · P ${(Number(ing.protein_g || 0) * sc).toFixed(1)}g · C ${(Number(ing.carbs_g || 0) * sc).toFixed(1)}g · F ${(Number(ing.fat_g || 0) * sc).toFixed(1)}g · Base ${ing.base_grams}g`;
        }
      });
    });
    listEl.querySelectorAll("[data-ing-unit]").forEach((sel) => {
      sel.addEventListener("change", () => {
        state.recipeDraft[Number(sel.dataset.ingUnit)].unit = sel.value;
        renderRecipeDraft();
      });
    });
    listEl.querySelectorAll("[data-ing-del]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.recipeDraft.splice(Number(btn.dataset.ingDel), 1);
        renderRecipeDraft();
      });
    });

    updateRecipeLiveSummaryOnly();
  }

  function updateRecipeLiveSummaryOnly() {
    const summaryEl = $("#recipe-live-summary");
    if (!summaryEl || !state.recipeDraft.length) return;
    const { total, per, servings } = computeRecipeLiveTotals();
    const mult = Math.max(0.25, Number($("#recipe-preview-mult")?.value || 1));
    const isTotal = state.recipeSummaryMode === "total";
    const src = isTotal ? total : per;
    const k = isTotal ? 1 : mult;
    const labelSuffix = isTotal ? `Total (${servings} servings)` : `${mult} serving${mult === 1 ? "" : "s"} (of ${servings})`;

    summaryEl.innerHTML = `
      <div class="recipe-kcal-banner num">
        <div><span class="muted">${labelSuffix}</span><br/><strong>${Math.round(src.calories * k)} kcal</strong></div>
        <span class="badge-pill">${servings} serv batch</span>
      </div>
      <div class="nutr-preview-grid num">
        <div class="nutr-mini-stat">Protein<br/><strong>${(src.protein_g * k).toFixed(1)}g</strong></div>
        <div class="nutr-mini-stat">Carbs<br/><strong>${(src.carbs_g * k).toFixed(1)}g</strong></div>
        <div class="nutr-mini-stat">Fat<br/><strong>${(src.fat_g * k).toFixed(1)}g</strong></div>
        <div class="nutr-mini-stat">Fiber<br/><strong>${(src.fiber_g * k).toFixed(1)}g</strong></div>
        <div class="nutr-mini-stat">Sugar<br/><strong>${(src.sugar_g * k).toFixed(1)}g</strong></div>
        <div class="nutr-mini-stat">Sodium<br/><strong>${Math.round(src.sodium_mg * k)}mg</strong></div>
        <div class="nutr-mini-stat">Iron<br/><strong>${(src.iron_mg * k).toFixed(1)}mg</strong></div>
        <div class="nutr-mini-stat">Calcium<br/><strong>${Math.round(src.calcium_mg * k)}mg</strong></div>
        <div class="nutr-mini-stat">Magnesium<br/><strong>${Math.round(src.magnesium_mg * k)}mg</strong></div>
      </div>`;
  }

  async function loadRecipeIngredients(query) {
    const wrap = $("#recipe-ing-results");
    if (!wrap) return;
    const params = new URLSearchParams({
      q: query || "",
      cuisine: "all",
      food_group: query ? "all" : "ingredients",
      sort: "relevance",
      online: query && query.length >= 2 && state.prefs.online_search_enabled ? "1" : "0",
    });
    try {
      const res = await api(`/api/foods/search?${params.toString()}`);
      state.recipeResults = res.results || [];
      if (!state.recipeResults.length) {
        wrap.innerHTML = emptyStateHtml("No matching ingredients", "Try searching a simpler word or click '+ Custom Ingredient'.");
        return;
      }
      wrap.innerHTML = state.recipeResults
        .slice(0, 12)
        .map(
          (item, idx) => `
          <div class="food-result-item">
            <div style="min-width:0;">
              <strong>${escapeHtml(item.name)}</strong>
              <div class="food-meta num">${escapeHtml(item.serving)} · ${item.calories} kcal · P ${item.protein_g}g · C ${item.carbs_g}g · F ${item.fat_g}g · Fib ${item.fiber_g || 0}g</div>
            </div>
            <button type="button" class="btn btn-outline btn-xs" data-rec-add="${idx}">+ Add</button>
          </div>`
        )
        .join("");
      wrap.querySelectorAll("[data-rec-add]").forEach((btn) => {
        btn.addEventListener("click", () => addIngredientToDraft(state.recipeResults[Number(btn.dataset.recAdd)]));
      });
    } catch (err) {
      wrap.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
    }
  }

  function resetRecipeBuilderForm() {
    state.editingRecipeId = null;
    state.recipeDraft = [];
    state.recipeImageData = "";
    if ($("#recipe-editor-mode-title")) $("#recipe-editor-mode-title").textContent = "Create New Recipe";
    if ($("#recipe-edit-id-badge")) $("#recipe-edit-id-badge").textContent = "New Draft";
    if ($("#save-recipe-btn")) $("#save-recipe-btn").textContent = "Save Recipe";
    if ($("#recipe-name-input")) $("#recipe-name-input").value = "";
    if ($("#recipe-desc-input")) $("#recipe-desc-input").value = "";
    if ($("#recipe-instructions-input")) $("#recipe-instructions-input").value = "";
    if ($("#recipe-servings-input")) $("#recipe-servings-input").value = "2";
    if ($("#recipe-prep-input")) $("#recipe-prep-input").value = "10";
    if ($("#recipe-cook-input")) $("#recipe-cook-input").value = "15";
    $("#recipe-image-preview")?.classList.add("hidden");
    $("#recipe-image-clear-btn")?.classList.add("hidden");
    renderRecipeDraft();
  }

  function populateRecipeForEdit(r) {
    state.editingRecipeId = r.id;
    state.recipeImageData = r.image_data || "";
    state.recipeDraft = (r.ingredients || []).map((ing) => ({
      ...ing,
      base_grams: ing.base_grams || detectFoodBaseGrams(ing),
      amount: ing.amount ?? ing.qty ?? 1,
      unit: ing.unit || "serving",
    }));
    if ($("#recipe-editor-mode-title")) $("#recipe-editor-mode-title").textContent = `Editing: ${r.recipe_name}`;
    if ($("#recipe-edit-id-badge")) $("#recipe-edit-id-badge").textContent = `Recipe #${r.id}`;
    if ($("#save-recipe-btn")) $("#save-recipe-btn").textContent = "Update Recipe";
    if ($("#recipe-name-input")) $("#recipe-name-input").value = r.recipe_name || "";
    if ($("#recipe-desc-input")) $("#recipe-desc-input").value = r.description || "";
    if ($("#recipe-cuisine-select")) $("#recipe-cuisine-select").value = r.cuisine || "indian";
    if ($("#recipe-meal-select")) $("#recipe-meal-select").value = r.meal_type || "lunch";
    if ($("#recipe-servings-input")) $("#recipe-servings-input").value = String(r.servings || 1);
    if ($("#recipe-prep-input")) $("#recipe-prep-input").value = String(r.prep_minutes ?? 10);
    if ($("#recipe-cook-input")) $("#recipe-cook-input").value = String(r.cook_minutes ?? 15);
    if ($("#recipe-instructions-input")) $("#recipe-instructions-input").value = r.instructions || "";
    if (r.image_data && $("#recipe-image-preview")) {
      $("#recipe-image-preview").src = r.image_data;
      $("#recipe-image-preview").classList.remove("hidden");
      $("#recipe-image-clear-btn")?.classList.remove("hidden");
    } else {
      $("#recipe-image-preview")?.classList.add("hidden");
      $("#recipe-image-clear-btn")?.classList.add("hidden");
    }
    renderRecipeDraft();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function saveRecipe(logAfter = false) {
    const recipe_name = $("#recipe-name-input")?.value.trim() || "";
    const servings = Math.max(1, Number($("#recipe-servings-input")?.value || 1));
    if (!recipe_name || !state.recipeDraft.length) {
      return showToast("Enter a recipe name and add at least 1 ingredient");
    }
    const payload = {
      recipe_name,
      description: $("#recipe-desc-input")?.value.trim() || "",
      cuisine: $("#recipe-cuisine-select")?.value || "indian",
      meal_type: $("#recipe-meal-select")?.value || "lunch",
      prep_minutes: Math.max(0, Number($("#recipe-prep-input")?.value || 0)),
      cook_minutes: Math.max(0, Number($("#recipe-cook-input")?.value || 0)),
      servings,
      instructions: $("#recipe-instructions-input")?.value.trim() || "",
      image_data: state.recipeImageData || "",
      ingredients: state.recipeDraft,
    };

    try {
      const url = state.editingRecipeId ? `/api/recipes/${state.editingRecipeId}` : "/api/recipes";
      const method = state.editingRecipeId ? "PUT" : "POST";
      const res = await api(url, { method, body: JSON.stringify(payload) });
      showToast(state.editingRecipeId ? `Updated ${recipe_name}` : `Saved recipe: ${recipe_name}`);
      resetRecipeBuilderForm();
      await loadRecipes();
      if (logAfter && res.recipe?.id) {
        await api(`/api/recipes/${res.recipe.id}/log`, {
          method: "POST",
          body: JSON.stringify({
            log_date: state.selectedDate,
            meal_type: payload.meal_type || $("#meal-type-select")?.value || "lunch",
            servings_consumed: 1,
          }),
        });
        showToast("Logged 1 serving to Today's Diary");
        loadDashboard();
      }
    } catch (err) {
      showToast(err.message);
    }
  }

  let activeDetailRecipe = null;

  function openRecipeDetailModal(r) {
    activeDetailRecipe = r;
    const per = r.per_serving || {};
    const tot = r.total_nutrition || {};
    if ($("#rdm-title")) $("#rdm-title").textContent = r.recipe_name;
    if ($("#rdm-meta")) {
      $("#rdm-meta").textContent = `${(r.cuisine || "global").toUpperCase()} · ${r.servings} servings · Prep ${r.prep_minutes || 0}m / Cook ${r.cook_minutes || 0}m · Logged ${r.times_logged || 0} times`;
    }
    if ($("#rdm-meal-select")) $("#rdm-meal-select").value = r.meal_type || "lunch";
    if ($("#rdm-servings-consumed")) $("#rdm-servings-consumed").value = "1";
    const ingHtml = (r.ingredients || [])
      .map((i) => `<li class="num">${escapeHtml(i.name)} — <strong>${escapeHtml(String(i.amount ?? i.qty ?? 1))} ${escapeHtml(i.unit || "")}</strong> (${i.scaled_calories ?? i.calories} kcal)</li>`)
      .join("");
    if ($("#rdm-body")) {
      $("#rdm-body").innerHTML = `
        ${r.description ? `<p class="muted">${escapeHtml(r.description)}</p>` : ""}
        <div class="nutr-preview-grid num">
          <div class="nutr-mini-stat">Per Serving<br/><strong>${per.calories || 0} kcal</strong></div>
          <div class="nutr-mini-stat">Protein<br/><strong>${per.protein_g || 0}g</strong></div>
          <div class="nutr-mini-stat">Carbs<br/><strong>${per.carbs_g || 0}g</strong></div>
          <div class="nutr-mini-stat">Fat<br/><strong>${per.fat_g || 0}g</strong></div>
          <div class="nutr-mini-stat">Fiber<br/><strong>${per.fiber_g || 0}g</strong></div>
          <div class="nutr-mini-stat">Whole Batch<br/><strong>${tot.calories || Math.round((per.calories || 0) * r.servings)} kcal</strong></div>
        </div>
        <div class="insight-box"><h4>Ingredients</h4><ul class="action-list">${ingHtml}</ul></div>
        ${r.instructions ? `<div class="insight-box"><h4>Instructions</h4><p style="white-space:pre-line;">${escapeHtml(r.instructions)}</p></div>` : ""}`;
    }
    $("#recipe-detail-modal")?.classList.remove("hidden");
  }

  async function loadRecipes() {
    const q = $("#saved-recipes-search")?.value.trim() || "";
    const cuisine = $("#saved-recipes-cuisine-filter")?.value || "all";
    try {
      const res = await api(`/api/recipes?q=${encodeURIComponent(q)}&cuisine=${encodeURIComponent(cuisine)}`);
      const recipes = res.recipes || [];
      state.savedRecipes = recipes;

      // Update Dashboard Saved Recipes quick strip
      const strip = $("#saved-recipes-strip");
      if (strip) {
        strip.innerHTML = recipes.length
          ? `<span class="muted" style="align-self:center;font-size:0.75rem;">Recipes:</span>` +
            recipes.slice(0, 6).map((r) => `<button type="button" class="fav-chip" data-strip-recipe="${r.id}">${escapeHtml(r.recipe_name)} (${r.per_serving?.calories || 0} kcal)</button>`).join("")
          : "";
        strip.querySelectorAll("[data-strip-recipe]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const found = recipes.find((x) => x.id === Number(btn.dataset.stripRecipe));
            if (found) openRecipeDetailModal(found);
          });
        });
      }

      const grid = $("#saved-recipes-list");
      if (!grid) return;
      if (!recipes.length) {
        grid.innerHTML = emptyStateHtml("No saved recipes match", "Build a custom ingredient recipe above and click Save Recipe.");
        return;
      }
      grid.innerHTML = recipes
        .map((r) => {
          const per = r.per_serving || {};
          return `
            <div class="recipe-card">
              <div class="recipe-card-top">
                ${r.image_data ? `<img src="${r.image_data}" class="recipe-thumb" alt="${escapeHtml(r.recipe_name)}" />` : ""}
                <div style="flex:1;min-width:0;">
                  <div class="card-head" style="margin-bottom:0.25rem;">
                    <strong>${escapeHtml(r.recipe_name)}</strong>
                    <span class="badge-pill">${escapeHtml(r.cuisine || "indian")} · ${r.servings} serv</span>
                  </div>
                  ${r.description ? `<p class="muted">${escapeHtml(r.description)}</p>` : ""}
                </div>
              </div>
              <div class="food-meta num">
                Per serving: <strong>${per.calories || 0} kcal</strong> · P ${per.protein_g || 0}g · C ${per.carbs_g || 0}g · F ${per.fat_g || 0}g · Fib ${per.fiber_g || 0}g · Sug ${per.sugar_g || 0}g
              </div>
              <div class="muted num">Prep ${r.prep_minutes || 0}m · Cook ${r.cook_minutes || 0}m · ${(r.ingredients || []).length} ingredients · Logged ${r.times_logged || 0}x</div>
              <div class="btn-group">
                <button type="button" class="btn btn-primary btn-xs" data-rec-detail="${r.id}">Details &amp; Log</button>
                <button type="button" class="btn btn-outline btn-xs" data-rec-edit="${r.id}">Edit</button>
                <button type="button" class="btn btn-outline btn-xs" data-rec-dup="${r.id}">Duplicate</button>
                <button type="button" class="btn btn-ghost btn-xs" data-rec-del="${r.id}">Delete</button>
              </div>
            </div>`;
        })
        .join("");

      grid.querySelectorAll("[data-rec-detail]").forEach((b) => {
        b.addEventListener("click", () => openRecipeDetailModal(recipes.find((x) => x.id === Number(b.dataset.recDetail))));
      });
      grid.querySelectorAll("[data-rec-edit]").forEach((b) => {
        b.addEventListener("click", () => populateRecipeForEdit(recipes.find((x) => x.id === Number(b.dataset.recEdit))));
      });
      grid.querySelectorAll("[data-rec-dup]").forEach((b) => {
        b.addEventListener("click", async () => {
          await api(`/api/recipes/${b.dataset.recDup}/duplicate`, { method: "POST" });
          showToast("Recipe duplicated");
          loadRecipes();
        });
      });
      grid.querySelectorAll("[data-rec-del]").forEach((b) => {
        b.addEventListener("click", async () => {
          if (!confirm("Delete this saved recipe?")) return;
          await api(`/api/recipes/${b.dataset.recDel}`, { method: "DELETE" });
          showToast("Recipe deleted");
          loadRecipes();
        });
      });
    } catch {}
  }

  // -------------------------
  // Fitness, Watch, Gym, Body, Challenges
  // -------------------------

  function renderWatchTab(data) {
    const w = data.wearable;
    const p = data.profile;
    if ($("#watch-device-label")) $("#watch-device-label").textContent = w.device_name || "No wearable synced yet";
    if ($("#watch-steps-kpi")) $("#watch-steps-kpi").textContent = (w.steps || 0).toLocaleString();
    if ($("#watch-kcal-kpi")) $("#watch-kcal-kpi").textContent = `${w.active_calories || 0} kcal`;
    if ($("#watch-hr-kpi")) $("#watch-hr-kpi").textContent = `${w.avg_hr || "--"} / ${w.resting_hr || "--"} bpm`;
    if ($("#watch-sleep-kpi")) $("#watch-sleep-kpi").textContent = `${w.sleep_hours || 0}h · ${w.workout_minutes || 0}m`;
    if ($("#weight-goal-chip")) $("#weight-goal-chip").textContent = `Target: ${fmtWeight(p.target_weight_kg)}`;

    if ($("#w-steps")) $("#w-steps").value = w.steps || "";
    if ($("#w-kcal")) $("#w-kcal").value = w.active_calories || "";
    if ($("#w-hr")) $("#w-hr").value = w.avg_hr || "";
    if ($("#w-sleep")) $("#w-sleep").value = w.sleep_hours || "";
    if ($("#w-min")) $("#w-min").value = w.workout_minutes || "";

    AuraCharts.renderAllCharts(data.timeline || [], p);

    const hm = $("#heatmap-grid");
    if (hm) {
      hm.innerHTML = (data.heatmap || [])
        .map((c) => `<div class="hm-cell l${c.level}" title="${c.date}: ${c.calories} kcal, ${c.steps} steps"></div>`)
        .join("");
    }
  }

  async function pairBleHeartRateWatch() {
    if (!navigator.bluetooth) {
      return showToast("Web Bluetooth requires Chrome/Edge over HTTPS or localhost — use Simulate Watch Sync.");
    }
    try {
      const device = await navigator.bluetooth.requestDevice({ filters: [{ services: ["heart_rate"] }] });
      const server = await device.gatt.connect();
      const service = await server.getPrimaryService("heart_rate");
      const char = await service.getCharacteristic("heart_rate_measurement");
      await char.startNotifications();
      showToast(`Paired with ${device.name || "BLE Watch"}`);
      char.addEventListener("characteristicvaluechanged", async (ev) => {
        const v = ev.target.value;
        const hr = (v.getUint8(0) & 0x01) ? v.getUint16(1, true) : v.getUint8(1);
        const cur = state.dashboard?.wearable || {};
        await api("/api/wearable", {
          method: "PUT",
          body: JSON.stringify({ ...cur, log_date: state.selectedDate, avg_hr: hr, device_name: `${device.name || "BLE Watch"} (Live)` }),
        });
        loadDashboard(true);
      });
    } catch (err) {
      showToast(`BLE pairing: ${err.message}`);
    }
  }

  async function loadWorkouts() {
    try {
      const res = await api(`/api/workouts?date=${encodeURIComponent(state.selectedDate)}`);
      const prs = res.prs || [];
      if ($("#gym-pr-count")) $("#gym-pr-count").textContent = `${prs.length} PRs`;
      if ($("#gym-prs-grid")) {
        $("#gym-prs-grid").innerHTML = prs.length
          ? prs.map((p) => `<div class="pr-card"><div class="card-head" style="margin-bottom:0.2rem;"><strong>${escapeHtml(p.exercise_name)}</strong><span class="streak-pill num">${fmtWeight(p.max_weight_kg)}</span></div><div class="muted num">Est 1RM: ${fmtWeight(p.best_1rm_kg)} · Best Vol: ${Math.round(p.best_volume_kg)} kg</div></div>`).join("")
          : emptyStateHtml("No PRs recorded yet", "Log gym exercises on the left to calculate 1RM and records.");
      }
      const dayVol = (res.day_logs || []).reduce((a, b) => a + (b.volume_kg || 0), 0);
      if ($("#gym-day-volume")) $("#gym-day-volume").textContent = `${Math.round(dayVol).toLocaleString()} kg (${state.selectedDate})`;
      const histEl = $("#gym-history-list");
      if (histEl) {
        const hist = res.history || [];
        histEl.innerHTML = hist.length
          ? hist.map((w) => `<div class="food-result-item"><div><strong>${escapeHtml(w.exercise_name)}</strong> <span class="badge-pill">${escapeHtml(w.muscle_group)}</span><div class="food-meta num">${w.log_date} · ${w.sets}&times;${w.reps} @ ${fmtWeight(w.weight_kg)} · Est 1RM ${fmtWeight(w.est_1rm_kg)}</div></div><button type="button" class="btn btn-ghost btn-xs" data-del-w="${w.id}">&times;</button></div>`).join("")
          : emptyStateHtml("No workouts logged yet", "Add sets and weight above to build workout history.");
        histEl.querySelectorAll("[data-del-w]").forEach((b) => {
          b.addEventListener("click", async () => { await api(`/api/workouts/${b.dataset.delW}`, { method: "DELETE" }); loadWorkouts(); });
        });
      }
    } catch {}
  }

  async function loadMeasurements() {
    try {
      const res = await api("/api/measurements");
      const lat = res.latest;
      if ($("#bm-whtr-badge")) $("#bm-whtr-badge").textContent = res.waist_to_height_ratio ? `WHtR ${res.waist_to_height_ratio}` : "WHtR --";
      if ($("#bm-kpis")) {
        const u = state.prefs.unit_system === "imperial" ? "in" : "cm";
        const conv = (v) => v == null ? "--" : (state.prefs.unit_system === "imperial" ? (v / 2.54).toFixed(1) : v);
        $("#bm-kpis").innerHTML = lat
          ? `<div class="kpi-tile"><span class="muted">Waist</span><strong class="num">${conv(lat.waist_cm)} ${u}</strong></div>
             <div class="kpi-tile"><span class="muted">Body Fat</span><strong class="num accent">${lat.body_fat_pct ?? "--"}%</strong></div>
             <div class="kpi-tile"><span class="muted">Chest</span><strong class="num">${conv(lat.chest_cm)} ${u}</strong></div>
             <div class="kpi-tile"><span class="muted">Arms</span><strong class="num">${conv(lat.arms_cm)} ${u}</strong></div>`
          : emptyStateHtml("No measurements logged", "Save waist, neck & chest measurements on the left.");
      }
      if ($("#bm-history-list")) {
        const list = res.measurements || [];
        $("#bm-history-list").innerHTML = list.length
          ? list.map((m) => `<div class="food-result-item"><div><strong>${m.log_date}</strong><div class="food-meta num">Waist ${m.waist_cm ?? "--"} cm · Chest ${m.chest_cm ?? "--"} cm · Arms ${m.arms_cm ?? "--"} cm · BF ${m.body_fat_pct ?? "--"}%</div></div><button type="button" class="btn btn-ghost btn-xs" data-del-bm="${m.id}">&times;</button></div>`).join("")
          : `<p class="muted">No measurement history yet.</p>`;
        $("#bm-history-list").querySelectorAll("[data-del-bm]").forEach((b) => {
          b.addEventListener("click", async () => { await api(`/api/measurements/${b.dataset.delBm}`, { method: "DELETE" }); loadMeasurements(); });
        });
      }
    } catch {}
  }

  async function loadChallenges() {
    try {
      const res = await api("/api/challenges");
      const wrap = $("#challenges-list");
      if (!wrap) return;
      wrap.innerHTML = (res.challenges || [])
        .map((ch) => {
          const unit = ch.metric === "steps" ? "steps" : ch.metric === "volume" ? "kg" : "logs";
          return `
            <article class="card">
              <div class="card-head">
                <div><h3>${escapeHtml(ch.title)}</h3><span class="muted num">Target ${ch.target_value.toLocaleString()} ${unit} · Code <code>${escapeHtml(ch.invite_code)}</code></span></div>
                ${ch.joined ? `<span class="badge-pill">Joined</span>` : `<button type="button" class="btn btn-primary btn-xs" data-join-ch="${ch.id}">Join</button>`}
              </div>
              <div class="stack-sm">
                ${(ch.leaderboard || []).map((row) => `<div class="leaderboard-row ${row.is_me ? "is-me" : ""}"><div class="leaderboard-top"><span>#${row.rank} <strong>${escapeHtml(row.name)}${row.is_me ? " (You)" : ""}</strong></span><span class="num">${row.score.toLocaleString()} ${unit} (${row.pct}%)</span></div><div class="progress-track"><div class="micro-fill" style="width:${row.pct}%"></div></div></div>`).join("")}
              </div>
            </article>`;
        })
        .join("");
      wrap.querySelectorAll("[data-join-ch]").forEach((b) => {
        b.addEventListener("click", async () => {
          await api("/api/challenges/join", { method: "POST", body: JSON.stringify({ challenge_id: Number(b.dataset.joinCh) }) });
          showToast("Joined challenge");
          loadChallenges();
        });
      });
    } catch {}
  }

  // -------------------------
  // Analytics Reports & Grocery Planner
  // -------------------------

  async function generateReport() {
    const btn = $("#generate-report-btn");
    if (btn) { btn.disabled = true; btn.textContent = "Generating..."; }
    try {
      const res = await api("/api/reports/generate", {
        method: "POST",
        body: JSON.stringify({ period_days: Number($("#report-days-select")?.value || 7) }),
      });
      renderReportCard(res);
      loadReportHistory();
      showToast("Analytics report ready");
    } catch (err) {
      showToast(err.message);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "Generate Report"; }
    }
  }

  function renderReportCard(entry) {
    const out = $("#report-output");
    if (!out || !entry?.report) return;
    const r = entry.report;
    const freqHtml = (r.frequent_foods || [])
      .map((f) => `<span class="badge-pill num">${escapeHtml(f.food_name)} (${f.times}x)</span>`)
      .join(" ");
    out.innerHTML = `
      <article class="card report-score-card">
        <span class="eyebrow">Wellness Score</span>
        <div class="score-circle num">${r.wellness_score ?? "--"}</div>
        <h3>${escapeHtml(r.headline || "Nutrition & Activity Summary")}</h3>
        <span class="badge-pill">${escapeHtml(entry.engine || "Deterministic Analytics")}</span>
        <span class="muted">${entry.period_days}-day window</span>
      </article>
      <article class="card">
        <div>
          <h3>Executive Summary</h3>
          <p class="muted" style="margin-top:0.35rem;">${escapeHtml(r.summary || "")}</p>
          ${r.data_quality ? `<p class="muted" style="margin-top:0.25rem;"><strong>Data Completeness:</strong> ${escapeHtml(r.data_quality)}</p>` : ""}
        </div>
        <div class="report-detail-grid">
          <div class="insight-box"><h4>Calorie &amp; Macro Balance</h4><p>${escapeHtml(r.macro_analysis?.calorie_balance || "")}</p><p style="margin-top:0.3rem;">${escapeHtml(r.macro_analysis?.protein_status || "")}</p></div>
          <div class="insight-box"><h4>Wearable &amp; Recovery</h4><p>${escapeHtml(r.wearable_insights?.activity || "")}</p><p style="margin-top:0.3rem;">${escapeHtml(r.wearable_insights?.recovery || "")}</p></div>
        </div>
        <div class="insight-box">
          <h4>Micronutrients &amp; Upper-Limit Watch</h4>
          <p><strong>Over Limit:</strong> ${escapeHtml((r.micronutrient_alerts?.over_limit || ["None"]).join(" "))}</p>
          <p style="margin-top:0.3rem;"><strong>Low / Gaps:</strong> ${escapeHtml((r.micronutrient_alerts?.low_nutrients || ["None"]).join(", "))}</p>
        </div>
        ${freqHtml ? `<div style="margin-top:0.65rem;"><strong>Most Logged Foods:</strong> <div class="favorites-strip" style="margin-top:0.35rem;">${freqHtml}</div></div>` : ""}
        <div class="insight-box" style="margin-top:0.65rem;">
          <h4>Action Plan</h4>
          <ul class="action-list">${(r.action_items || []).map((a) => `<li>${escapeHtml(a)}</li>`).join("")}</ul>
          <p style="margin-top:0.45rem;"><strong>Next Week Focus:</strong> ${escapeHtml(r.next_week_focus || "")}</p>
        </div>
      </article>`;
  }

  async function loadReportHistory() {
    const list = $("#report-history-list");
    if (!list) return;
    try {
      const res = await api("/api/reports/history");
      const reps = res.reports || [];
      if (!reps.length) {
        list.innerHTML = `<p class="muted">No analytics reports generated yet. Click "Generate Report" above.</p>`;
        return;
      }
      if (!$("#report-output")?.innerHTML.trim()) renderReportCard(reps[0]);
      list.innerHTML = reps
        .map((r, i) => `<div class="history-item" data-rep-i="${i}"><div><strong>${escapeHtml(r.report?.headline || "Report")}</strong><div class="muted">${r.period_days} days · ${escapeHtml(r.engine || "")}</div></div><span class="streak-pill num">${r.report?.wellness_score ?? "--"}/100</span></div>`)
        .join("");
      list.querySelectorAll("[data-rep-i]").forEach((el) => {
        el.addEventListener("click", () => renderReportCard(reps[Number(el.dataset.repI)]));
      });
    } catch {}
  }

  async function generateGroceryPlan() {
    const btn = $("#generate-grocery-btn");
    if (btn) { btn.disabled = true; btn.textContent = "Generating..."; }
    try {
      const res = await api("/api/reports/grocery-plan", {
        method: "POST",
        body: JSON.stringify({ diet_pref: $("#grocery-diet-select")?.value || "balanced" }),
      });
      const p = res.plan;
      $("#grocery-output").innerHTML = `
        <div class="card-head"><div><strong>${escapeHtml(p.plan_title)}</strong><div class="muted num">${escapeHtml(p.daily_targets_summary || "")}</div></div></div>
        <div class="grocery-grid">
          ${(p.categories || []).map((c) => `<div class="insight-box"><h4>${escapeHtml(c.name)}</h4><div class="stack-sm">${(c.items || []).map((it) => `<label class="grocery-check"><input type="checkbox" /> <span>${escapeHtml(it)}</span></label>`).join("")}</div></div>`).join("")}
        </div>
        <div class="insight-box"><h4>Weekly Prep Tips</h4><ul class="action-list">${(p.meal_prep_ideas || []).map((m) => `<li>${escapeHtml(m)}</li>`).join("")}</ul></div>`;
    } catch (err) {
      showToast(err.message);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "Generate List"; }
    }
  }

  // -------------------------
  // Settings, Profile, Sync & Updates
  // -------------------------

  function populateProfileSettings(data) {
    const p = data.profile;
    if ($("#prof-name")) $("#prof-name").value = state.user?.name || "";
    if ($("#prof-age")) $("#prof-age").value = p.age;
    if ($("#prof-gender")) $("#prof-gender").value = p.gender;
    if ($("#prof-height")) $("#prof-height").value = p.height_cm;
    if ($("#prof-weight")) $("#prof-weight").value = p.weight_kg;
    if ($("#prof-target-weight")) $("#prof-target-weight").value = p.target_weight_kg;
    if ($("#prof-activity")) $("#prof-activity").value = p.activity_level;
    if ($("#prof-goal")) $("#prof-goal").value = p.goal;
    if ($("#prof-steps")) $("#prof-steps").value = p.steps_target;
    if ($("#prof-water")) $("#prof-water").value = p.water_ml_target;
    if ($("#prof-kcal")) $("#prof-kcal").value = p.daily_calories;
    if ($("#prof-protein")) $("#prof-protein").value = p.protein_g;
    if ($("#prof-carbs")) $("#prof-carbs").value = p.carbs_g;
    if ($("#prof-fat")) $("#prof-fat").value = p.fat_g;
    if ($("#prof-fasting-hours")) $("#prof-fasting-hours").value = p.fasting_goal_hours || 16;
    if ($("#prof-diet")) $("#prof-diet").value = p.dietary_preference || "omnivore";
    if ($("#prof-allergies")) $("#prof-allergies").value = p.allergies || "";
    if ($("#prof-consent-analytics")) $("#prof-consent-analytics").checked = p.consent_analytics !== false;
    if ($("#prof-consent-notifs")) $("#prof-consent-notifs").checked = p.consent_notifications !== false;

    state.avatarData = p.avatar_data || "";
    if ($("#prof-avatar-preview")) {
      $("#prof-avatar-preview").src = state.avatarData;
      $("#prof-avatar-preview").classList.toggle("hidden", !state.avatarData);
    }
    $("#prof-avatar-clear")?.classList.toggle("hidden", !state.avatarData);

    const devEl = $("#devices-list");
    if (devEl) {
      const devs = data.devices || [];
      if ($("#sync-status-text")) $("#sync-status-text").textContent = `Synced (${devs.length} dev)`;
      devEl.innerHTML = devs.length
        ? devs.map((d) => `<div class="food-result-item"><div><strong>${escapeHtml(d.device_name)}</strong>${d.is_current ? ` <span class="badge-pill">Current</span>` : ""}<div class="food-meta">${escapeHtml(d.platform)} · ${new Date(d.last_seen).toLocaleString()}</div></div></div>`).join("")
        : `<p class="muted">Active local session</p>`;
    }
  }

  async function saveProfileSettings(recalc) {
    try {
      await api("/api/profile", {
        method: "PUT",
        body: JSON.stringify({
          name: $("#prof-name")?.value.trim(),
          age: Number($("#prof-age")?.value || 21),
          gender: $("#prof-gender")?.value || "male",
          height_cm: Number($("#prof-height")?.value || 170),
          weight_kg: Number($("#prof-weight")?.value || 70),
          target_weight_kg: Number($("#prof-target-weight")?.value || 68),
          activity_level: $("#prof-activity")?.value || "moderate",
          goal: $("#prof-goal")?.value || "lean_lose",
          steps_target: Number($("#prof-steps")?.value || 9000),
          water_ml_target: Number($("#prof-water")?.value || 2500),
          daily_calories: Number($("#prof-kcal")?.value || 2200),
          protein_g: Number($("#prof-protein")?.value || 140),
          carbs_g: Number($("#prof-carbs")?.value || 240),
          fat_g: Number($("#prof-fat")?.value || 65),
          fasting_goal_hours: Number($("#prof-fasting-hours")?.value || 16),
          dietary_preference: $("#prof-diet")?.value || "omnivore",
          allergies: $("#prof-allergies")?.value.trim() || "",
          avatar_data: state.avatarData || "",
          consent_analytics: $("#prof-consent-analytics")?.checked !== false,
          consent_notifications: $("#prof-consent-notifs")?.checked !== false,
          recalculate: recalc,
        }),
      });
      if ($("#prof-name")?.value.trim() && state.user) {
        state.user.name = $("#prof-name").value.trim();
        if ($("#sidebar-user-name")) $("#sidebar-user-name").textContent = state.user.name;
        applyAvatarToElement($("#sidebar-user-avatar"), state.user.name, state.avatarData);
        applyAvatarToElement($("#hero-avatar"), state.user.name, state.avatarData);
      }
      showToast(recalc ? "Targets recalculated and saved" : "Custom macro targets saved");
      loadDashboard();
    } catch (err) {
      showToast(err.message);
    }
  }

  async function loadLanInfo() {
    try {
      const info = await api("/api/network-info");
      if ($("#lan-url-label")) $("#lan-url-label").textContent = info.lan_url;
    } catch {}
  }

  // -------------------------
  // Onboarding Wizard & App Updates
  // -------------------------

  let obStep = 1;
  let obGoal = "lean_lose";

  function updateOnboardingPreview() {
    const age = Math.max(12, Number($("#ob-age")?.value || 21));
    const gender = $("#ob-gender")?.value || "male";
    const h = Math.max(100, Number($("#ob-height")?.value || 172));
    const w = Math.max(30, Number($("#ob-weight")?.value || 70));
    const act = $("#ob-activity")?.value || "moderate";
    const hm = h / 100;
    const bmi = w / (hm * hm);
    const cat = bmi < 18.5 ? "Underweight" : bmi < 25 ? "Normal" : bmi < 30 ? "Overweight" : "Obese";
    if ($("#ob-bmi-value")) $("#ob-bmi-value").textContent = bmi.toFixed(1);
    if ($("#ob-bmi-category")) $("#ob-bmi-category").textContent = cat;
    if ($("#ob-bmi-range")) $("#ob-bmi-range").innerHTML = `<strong>${(18.5 * hm * hm).toFixed(1)} – ${(24.9 * hm * hm).toFixed(1)} kg</strong>`;
    if ($("#ob-bmi-marker")) $("#ob-bmi-marker").style.left = `${Math.max(4, Math.min(96, ((bmi - 14) / 22) * 100))}%`;

    const mult = { sedentary: 1.2, light: 1.375, moderate: 1.55, active: 1.725, athlete: 1.9 }[act] || 1.55;
    const off = { lose: -450, lean_lose: -250, maintain: 0, gain: 300 }[obGoal] || 0;
    const bmr = 10 * w + 6.25 * h - 5 * age + (gender === "male" ? 5 : gender === "female" ? -161 : -78);
    const kcal = Math.max(1200, Math.round(bmr * mult + off));
    const pG = Math.max(60, Math.round(w * (obGoal === "maintain" ? 1.6 : 1.9)));
    const fG = Math.max(35, Math.round((kcal * 0.27) / 9));
    const cG = Math.round(Math.max(200, kcal - (pG * 4 + fG * 9)) / 4);
    if ($("#ob-preview-kcal")) $("#ob-preview-kcal").textContent = `${kcal.toLocaleString()} kcal`;
    if ($("#ob-preview-bmi-note")) $("#ob-preview-bmi-note").textContent = `BMI ${bmi.toFixed(1)} (${cat})`;
    if ($("#ob-preview-macros")) {
      $("#ob-preview-macros").innerHTML = [["Protein", `${pG}g`], ["Carbs", `${cG}g`], ["Fat", `${fG}g`], ["Water", `${((w * 35) / 1000).toFixed(1)} L`]]
        .map(([k, v]) => `<div class="micro-tile"><span class="muted">${k}</span><strong>${v}</strong></div>`)
        .join("");
    }
  }

  function renderOnboardingStep() {
    [1, 2, 3].forEach((s) => $(`#ob-step-${s}`)?.classList.toggle("hidden", s !== obStep));
    const lbls = ["Step 1 of 3 · Welcome & Goal", "Step 2 of 3 · Body Metrics & BMI", "Step 3 of 3 · Review Plan"];
    if ($("#ob-step-pill")) $("#ob-step-pill").textContent = lbls[obStep - 1];
    if ($("#ob-progress-fill")) $("#ob-progress-fill").style.width = `${obStep * 33 + (obStep === 3 ? 1 : 0)}%`;
    $("#ob-back-btn")?.classList.toggle("hidden", obStep === 1);
    $("#ob-next-btn")?.classList.toggle("hidden", obStep === 3);
    $("#ob-finish-btn")?.classList.toggle("hidden", obStep !== 3);
    updateOnboardingPreview();
  }

  function openOnboardingModal(p = null) {
    if (p) {
      obGoal = p.goal || "lean_lose";
      if ($("#ob-age")) $("#ob-age").value = p.age || 21;
      if ($("#ob-gender")) $("#ob-gender").value = p.gender || "male";
      if ($("#ob-height")) $("#ob-height").value = p.height_cm || 172;
      if ($("#ob-weight")) $("#ob-weight").value = p.weight_kg || 70;
      if ($("#ob-target-weight")) $("#ob-target-weight").value = p.target_weight_kg || 68;
      if ($("#ob-diet")) $("#ob-diet").value = p.dietary_preference || "omnivore";
      if ($("#ob-allergies")) $("#ob-allergies").value = p.allergies || "";
    }
    $$("[data-ob-goal]").forEach((b) => b.classList.toggle("active", b.dataset.obGoal === obGoal));
    obStep = 1;
    renderOnboardingStep();
    $("#onboarding-modal")?.classList.remove("hidden");
  }

  async function loadNotifications() {
    if (!state.token) return;
    try {
      const res = await api("/api/notifications");
      state.notifications = res.notifications || [];
      state.unreadCount = Number(res.unread_count || 0);
      const maint = (res.maintenance_banner || "").trim();
      if ($("#maintenance-banner") && $("#maintenance-banner-text")) {
        $("#maintenance-banner-text").textContent = maint;
        $("#maintenance-banner").classList.toggle("hidden", !maint);
      }
      if ($("#notif-unread-badge")) {
        $("#notif-unread-badge").textContent = String(state.unreadCount);
        $("#notif-unread-badge").classList.toggle("hidden", state.unreadCount === 0);
      }
      if ($("#notif-panel-count")) $("#notif-panel-count").textContent = `${state.unreadCount} unread`;
      const list = $("#notif-list");
      if (list) {
        list.innerHTML = state.notifications.length
          ? state.notifications.map((n) => `
            <button type="button" class="notif-item ${n.is_read ? "" : "unread"}" data-notif-id="${n.id}">
              <strong>${escapeHtml(n.title)} ${n.is_read ? "" : "•"}</strong>
              <p>${escapeHtml(n.message || n.body || "")}</p>
            </button>`).join("")
          : `<p class="muted">No announcements right now.</p>`;
        list.querySelectorAll("[data-notif-id]").forEach((btn) => {
          btn.addEventListener("click", async () => {
            const nid = Number(btn.dataset.notifId);
            try { await api(`/api/notifications/${nid}/read`, { method: "POST" }); } catch {}
            loadNotifications();
          });
        });
      }
    } catch {}
  }

  let latestUpdate = null;
  async function checkForAppUpdates(manual = false) {
    const isAndroid = Boolean(window.AuraFitNative);
    const channel = window.AuraFitNative?.getDistributionChannel
      ? window.AuraFitNative.getDistributionChannel()
      : (isAndroid ? "direct_apk" : "web");
    const info = {
      version: window.AuraFitNative?.getAppVersion ? window.AuraFitNative.getAppVersion() : CLIENT_APP_VERSION,
      build: window.AuraFitNative?.getAppVersionCode ? Number(window.AuraFitNative.getAppVersionCode()) : CLIENT_APP_BUILD,
      abi: window.AuraFitNative?.getDeviceAbi ? window.AuraFitNative.getDeviceAbi() : "web",
      platform: isAndroid ? "android" : "web",
      channel,
    };
    if ($("#app-version-pill")) $("#app-version-pill").textContent = `v${info.version} (${info.abi})`;
    try {
      const data = await api(
        `/api/app/update-check?current_version=${encodeURIComponent(info.version)}&current_build=${info.build}&platform=${encodeURIComponent(info.platform)}&channel=${encodeURIComponent(info.channel)}`
      );
      latestUpdate = data;
      if (data.update_available) {
        if ($("#update-status-text")) $("#update-status-text").textContent = `Update v${data.latest_version} available`;
        $("#download-update-btn")?.classList.remove("hidden");
        $("#update-available-banner")?.classList.remove("hidden");
        if ($("#banner-update-title")) $("#banner-update-title").textContent = data.release_title || `FitNetics v${data.latest_version} Available`;
        if ($("#banner-update-notes")) $("#banner-update-notes").textContent = (data.release_notes || "").split("\n")[0] || "Tap Update for improvements.";

        const dismissKey = `aurafit_upd_dismiss_${data.latest_version}`;
        if (manual || data.is_mandatory || !sessionStorage.getItem(dismissKey)) {
          openUpdateModal(data);
        }
        if (manual) showToast(`Update v${data.latest_version} available`);
      } else {
        if ($("#update-status-text")) $("#update-status-text").textContent = data.offline ? "Offline — check later." : `Up to date (v${info.version})`;
        $("#download-update-btn")?.classList.add("hidden");
        $("#update-available-banner")?.classList.add("hidden");
        if (manual) showToast(`FitNetics v${info.version} is up to date`);
      }
    } catch {}
  }

  function renderTrendSparkline(data) {
    if (!data) return;
    const p = data.profile;
    const t = data.totals;
    const w = data.wearable;
    if ($("#sp-val-cal")) $("#sp-val-cal").textContent = `${t.calories || 0} kcal`;
    if ($("#sp-val-burn")) $("#sp-val-burn").textContent = `${w.active_calories || 0} kcal`;
    if ($("#sp-val-steps")) $("#sp-val-steps").textContent = (w.steps || 0).toLocaleString();
    if ($("#sp-val-weight")) $("#sp-val-weight").textContent = fmtWeight(data.metrics?.weight_kg || p.weight_kg);

    const tl = (data.timeline || []).slice(-7);
    const key = state.sparkMetric === "burn" ? "active_calories" : state.sparkMetric === "steps" ? "steps" : state.sparkMetric === "weight" ? "weight_kg" : "calories_in";
    const unitTag = state.sparkMetric === "steps" ? "steps" : state.sparkMetric === "weight" ? (state.prefs.unit_system === "imperial" ? "lb" : "kg") : "kcal";
    const vals = tl.map((d) => Number(d[key] || 0));
    const selIdx = tl.findIndex((d) => d.date === state.selectedDate);
    const activeIdx = selIdx >= 0 ? selIdx : Math.max(0, tl.length - 1);
    const setReadout = (idx, v, dt) => {
      if ($("#spark-hover-readout")) {
        const displayV = state.sparkMetric === "weight" && state.prefs.unit_system === "imperial" ? (v * 2.20462).toFixed(1) : v;
        $("#spark-hover-readout").textContent = `${dt || state.selectedDate} · ${displayV} ${unitTag}`;
      }
    };
    if (tl[activeIdx]) setReadout(activeIdx, vals[activeIdx] || 0, tl[activeIdx].date);
    if (AuraCharts.renderMiniSparkline) {
      AuraCharts.renderMiniSparkline(
        $("#mini-sparkline-box"),
        vals,
        activeIdx,
        tl.map((d) => d.date),
        (i, v, dt) => setReadout(i, v, dt),
        (i, dt) => {
          if (!dt) return;
          state.selectedDate = dt;
          if ($("#date-picker")) $("#date-picker").value = dt;
          loadDashboard();
        }
      );
    }
    const dayEl = $("#spark-weekdays");
    if (dayEl && tl.length) {
      const letters = ["S", "M", "T", "W", "T", "F", "S"];
      dayEl.innerHTML = tl.map((d) => {
        const dt = new Date(`${d.date}T00:00:00`);
        const ch = letters[dt.getDay()] || "?";
        return `<button type="button" class="spark-day-btn ${d.date === state.selectedDate ? "active" : ""}" data-spark-date="${d.date}" title="${d.date}">${ch}</button>`;
      }).join("");
      dayEl.querySelectorAll("[data-spark-date]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.selectedDate = btn.dataset.sparkDate;
          if ($("#date-picker")) $("#date-picker").value = state.selectedDate;
          loadDashboard();
        });
      });
    }
    $$("[data-spark-metric]").forEach((b) => b.classList.toggle("active", b.dataset.sparkMetric === state.sparkMetric));
  }

  function buildWrappedSlides() {
    const d = state.dashboard || {};
    const tl = (d.timeline || []).slice(-7);
    const daysLogged = tl.filter((x) => (x.calories_in || 0) > 0).length;
    const avgCal = daysLogged ? Math.round(tl.reduce((s, x) => s + (x.calories_in || 0), 0) / daysLogged) : 0;
    const totSteps = tl.reduce((s, x) => s + (x.steps || 0), 0);
    const topFood = (d.frequent_foods || [])[0]?.food_name || (d.foods || [])[0]?.food_name || "Curated Balanced Meals";
    const p = d.profile || {};
    return [
      { eyebrow: "7-Day Energy Consistency", big: `${daysLogged} / 7 Days`, body: `You averaged ${avgCal.toLocaleString()} kcal on tracked days against a ${p.daily_calories || 2200} kcal target, maintaining a ${d.streak_days || 0}-day streak.` },
      { eyebrow: "Protein & Hydration Flow", big: `${d.totals?.protein_g || 0}g Protein`, body: `Today's hydration stands at ${fmtVolume(d.metrics?.water_ml || 0)} toward your ${fmtVolume(p.water_ml_target || 2500)} daily goal.` },
      { eyebrow: "Most Frequent Pick", big: topFood, body: `Total steps logged across your past 7 days: ${totSteps.toLocaleString()} steps.` },
      { eyebrow: "FitNetics Momentum", big: `${(d.metrics?.mood || "locked_in").replace(/_/g, " ").toUpperCase()}`, body: `Current weight is ${fmtWeight(d.metrics?.weight_kg || p.weight_kg || 70)} (BMI ${p.bmi || "--"}). Keep logging steadily!` },
    ];
  }

  function renderWrappedSlide() {
    const slides = buildWrappedSlides();
    state.wrappedSlide = Math.max(0, Math.min(slides.length - 1, state.wrappedSlide));
    const s = slides[state.wrappedSlide];
    if ($("#wrapped-slide-counter")) $("#wrapped-slide-counter").textContent = `Slide ${state.wrappedSlide + 1} of ${slides.length}`;
    if ($("#wrapped-slide-stage")) {
      $("#wrapped-slide-stage").innerHTML = `
        <span class="eyebrow" style="color:inherit;opacity:0.75;">${escapeHtml(s.eyebrow)}</span>
        <div class="wrapped-big">${escapeHtml(s.big)}</div>
        <p style="opacity:0.9;font-size:0.92rem;">${escapeHtml(s.body)}</p>`;
    }
    if ($("#wrapped-prev-btn")) $("#wrapped-prev-btn").disabled = state.wrappedSlide === 0;
    if ($("#wrapped-next-btn")) $("#wrapped-next-btn").textContent = state.wrappedSlide === slides.length - 1 ? "Done" : "Next Slide";
  }

  function openShareCardModal() {
    const d = state.dashboard;
    if (!d) return;
    const p = d.profile;
    const t = d.totals;
    const w = d.wearable;
    const vibe = (d.metrics?.mood || "locked_in").replace(/_/g, " ");
    const preview = $("#share-card-preview");
    if (preview) {
      preview.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <span class="eyebrow" style="color:inherit;opacity:0.75;">FitNetics Snapshot · ${escapeHtml(state.selectedDate)}</span>
          <span class="badge-pill" style="background:rgba(255,255,255,0.16);color:inherit;border-color:transparent;">Vibe: ${escapeHtml(vibe)}</span>
        </div>
        <div class="wrapped-big num">${t.calories || 0} kcal</div>
        <div class="share-stats-row num">
          <div class="share-stat-box"><small style="opacity:0.75;">Protein</small><div><strong>${t.protein_g || 0}g</strong></div></div>
          <div class="share-stat-box"><small style="opacity:0.75;">Steps</small><div><strong>${(w.steps || 0).toLocaleString()}</strong></div></div>
          <div class="share-stat-box"><small style="opacity:0.75;">Water</small><div><strong>${fmtVolume(d.metrics?.water_ml || 0)}</strong></div></div>
        </div>
        <small style="opacity:0.75;">${escapeHtml(state.user?.name || "Athlete")} · Goal ${p.daily_calories} kcal · ${d.streak_days || 0}-day streak</small>`;
    }
    $("#share-card-modal")?.classList.remove("hidden");
  }

  function downloadShareCardPng() {
    const d = state.dashboard;
    if (!d) return;
    const canvas = document.createElement("canvas");
    canvas.width = 900;
    canvas.height = 1100;
    const ctx = canvas.getContext("2d");
    const cs = getComputedStyle(document.documentElement);
    const bg = cs.getPropertyValue("--hero-dark-bg").trim() || "#18261e";
    const fg = cs.getPropertyValue("--hero-dark-fg").trim() || "#ffffff";
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = fg;
    ctx.font = "600 28px Georgia, serif";
    ctx.fillText("FitNetics Daily Snapshot", 64, 96);
    ctx.font = "400 22px Inter, sans-serif";
    ctx.globalAlpha = 0.78;
    ctx.fillText(`${state.user?.name || "Athlete"}  ·  ${state.selectedDate}  ·  ${(d.metrics?.mood || "locked_in").replace(/_/g, " ")}`, 64, 138);
    ctx.globalAlpha = 1;
    ctx.font = "700 84px Georgia, serif";
    ctx.fillText(`${d.totals?.calories || 0} kcal`, 64, 290);
    ctx.font = "500 26px Inter, sans-serif";
    ctx.fillText(`Goal ${d.profile?.daily_calories || 2200} kcal · Protein ${d.totals?.protein_g || 0}g · Carbs ${d.totals?.carbs_g || 0}g · Fat ${d.totals?.fat_g || 0}g`, 64, 360);
    ctx.fillText(`Steps ${(d.wearable?.steps || 0).toLocaleString()} · Water ${fmtVolume(d.metrics?.water_ml || 0)} · Streak ${d.streak_days || 0} days`, 64, 420);
    const a = document.createElement("a");
    a.href = canvas.toDataURL("image/png");
    a.download = `fitnetics-story-${state.selectedDate}.png`;
    a.click();
    showToast("Downloaded story PNG");
  }

  function openUpdateModal(data) {
    if (!data) return;
    if ($("#upd-channel-pill")) $("#upd-channel-pill").textContent = data.channel === "play_store" ? "Google Play Update" : "FitNetics Update";
    if ($("#upd-modal-title")) $("#upd-modal-title").textContent = data.release_title || `FitNetics v${data.latest_version} Available`;
    if ($("#upd-cur-ver")) $("#upd-cur-ver").textContent = `v${data.current_version}`;
    if ($("#upd-new-ver")) $("#upd-new-ver").textContent = `v${data.latest_version}`;
    if ($("#upd-notes")) $("#upd-notes").textContent = data.release_notes || "Performance, security & UX improvements.";
    const mand = Boolean(data.is_mandatory);
    $("#upd-mandatory-pill")?.classList.toggle("hidden", !mand);
    $("#upd-mandatory-msg")?.classList.toggle("hidden", !mand);
    $("#upd-later-btn")?.classList.toggle("hidden", mand);
    $("#update-modal")?.classList.remove("hidden");
  }

  function triggerSupportedUpdate() {
    if (!latestUpdate) return;
    api("/api/app/update-event", {
      method: "POST",
      body: JSON.stringify({
        release_id: latestUpdate.release_id,
        client_version: latestUpdate.current_version,
        platform: latestUpdate.platform,
        event_type: "started",
      }),
    }).catch(() => {});

    if (latestUpdate.channel === "play_store" && window.AuraFitNative?.startPlayStoreUpdate) {
      window.AuraFitNative.startPlayStoreUpdate(Boolean(latestUpdate.is_mandatory));
      return;
    }
    const assets = latestUpdate.assets || {};
    const abi = window.AuraFitNative?.getDeviceAbi ? window.AuraFitNative.getDeviceAbi() : "";
    const abiKey = abi.replace(/-/g, "_");
    const url = assets[abiKey] || assets.universal || latestUpdate.release_url || "https://github.com/rokan27/aurafit/releases/latest";
    if (window.AuraFitNative?.downloadAndInstallUpdate) {
      window.AuraFitNative.downloadAndInstallUpdate(url, latestUpdate.sha256_checksum || "");
      return;
    }
    window.open(url, "_blank", "noopener");
  }

  // -------------------------
  // Global Event Binding
  // -------------------------

  let deferredPwaPrompt = null;
  function initPWA() {
    if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    window.addEventListener("beforeinstallprompt", (e) => {
      e.preventDefault();
      deferredPwaPrompt = e;
    });
    $("#pwa-install-btn")?.addEventListener("click", async () => {
      if (deferredPwaPrompt) {
        deferredPwaPrompt.prompt();
        await deferredPwaPrompt.userChoice;
        deferredPwaPrompt = null;
      } else {
        showToast("Use your browser's Add to Home Screen / Install menu for app mode.");
      }
    });
  }

  function bindAppEvents() {
    // Sidebar Collapse & Mobile Drawer
    $("#sidebar-collapse-btn")?.addEventListener("click", () => {
      persistPreferences({ sidebar_collapsed: !state.prefs.sidebar_collapsed });
    });
    $("#mobile-drawer-btn")?.addEventListener("click", () => {
      $("#app-sidebar")?.classList.add("drawer-open");
      $("#sidebar-backdrop")?.classList.remove("hidden");
    });
    $("#sidebar-backdrop")?.addEventListener("click", closeMobileDrawer);

    // Quick theme toggles & DayMark Palette Hub Sheet
    const cycleThemeMode = () => {
      const order = ["light", "dark", "system"];
      const next = order[(order.indexOf(state.prefs.theme_mode) + 1) % order.length];
      persistPreferences({ theme_mode: next, color_palette: state.prefs.color_palette === "oled" && next === "light" ? "paper" : state.prefs.color_palette });
      showToast(`Brightness: ${next}`);
    };
    $("#theme-toggle-btn")?.addEventListener("click", cycleThemeMode);
    $("#topbar-theme-btn")?.addEventListener("click", cycleThemeMode);

    $("#palette-sheet-btn")?.addEventListener("click", () => $("#palette-modal")?.classList.remove("hidden"));
    $("#mnav-palette-btn")?.addEventListener("click", () => $("#palette-modal")?.classList.remove("hidden"));
    $("#palette-close-btn")?.addEventListener("click", () => $("#palette-modal")?.classList.add("hidden"));
    $("#hub-wrapped-btn")?.addEventListener("click", () => {
      $("#palette-modal")?.classList.add("hidden");
      state.wrappedSlide = 0;
      renderWrappedSlide();
      $("#wrapped-modal")?.classList.remove("hidden");
    });
    $("#open-wrapped-btn")?.addEventListener("click", () => {
      state.wrappedSlide = 0;
      renderWrappedSlide();
      $("#wrapped-modal")?.classList.remove("hidden");
    });
    $("#wrapped-close-btn")?.addEventListener("click", () => $("#wrapped-modal")?.classList.add("hidden"));
    $("#wrapped-prev-btn")?.addEventListener("click", () => { state.wrappedSlide -= 1; renderWrappedSlide(); });
    $("#wrapped-next-btn")?.addEventListener("click", () => {
      if (state.wrappedSlide >= 3) $("#wrapped-modal")?.classList.add("hidden");
      else { state.wrappedSlide += 1; renderWrappedSlide(); }
    });
    $("#hub-share-btn")?.addEventListener("click", () => { $("#palette-modal")?.classList.add("hidden"); openShareCardModal(); });
    $("#open-share-card-btn")?.addEventListener("click", openShareCardModal);
    $("#share-card-close-btn")?.addEventListener("click", () => $("#share-card-modal")?.classList.add("hidden"));
    $("#share-download-btn")?.addEventListener("click", downloadShareCardPng);
    $("#share-copy-btn")?.addEventListener("click", async () => {
      const d = state.dashboard;
      if (!d) return;
      const txt = `FitNetics (${state.selectedDate}): ${d.totals?.calories || 0} / ${d.profile?.daily_calories || 2200} kcal · Protein ${d.totals?.protein_g || 0}g · Steps ${d.wearable?.steps || 0} · Water ${fmtVolume(d.metrics?.water_ml || 0)}`;
      if (navigator.clipboard) await navigator.clipboard.writeText(txt);
      showToast("Summary copied");
    });
    $("#hub-customize-btn")?.addEventListener("click", () => {
      $("#palette-modal")?.classList.add("hidden");
      switchView("settings");
    });
    $("#hub-settings-btn")?.addEventListener("click", () => {
      $("#palette-modal")?.classList.add("hidden");
      switchView("settings");
    });
    $("#hero-log-jump-btn")?.addEventListener("click", () => {
      $("#food-search-input")?.focus();
      $("#food-search-input")?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    $("#tool-log-food-btn")?.addEventListener("click", () => $("#hero-log-jump-btn")?.click());
    $("#tool-scan-btn")?.addEventListener("click", () => $("#barcode-scan-btn")?.click());

    // Vibe Selector & Sparkline Metrics
    $$(".vibe-pill").forEach((b) => {
      b.addEventListener("click", async () => {
        $$(".vibe-pill").forEach((x) => {
          x.classList.toggle("active", x === b);
          x.classList.remove("pulse-bump");
        });
        void b.offsetWidth;
        b.classList.add("pulse-bump");
        await api("/api/metrics", { method: "PUT", body: JSON.stringify({ log_date: state.selectedDate, mood: b.dataset.vibe }) });
        if (state.dashboard?.metrics) state.dashboard.metrics.mood = b.dataset.vibe;
        showToast(`Today's vibe: ${b.textContent}`);
      });
    });
    $$("[data-spark-metric]").forEach((b) => {
      b.addEventListener("click", () => {
        state.sparkMetric = b.dataset.sparkMetric;
        renderTrendSparkline(state.dashboard);
      });
    });
    if (window.matchMedia) {
      window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
        if (state.prefs.theme_mode === "system") applyPreferencesToUI(true);
      });
    }

    // Navigation Views
    $$("[data-view]").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });

    // Date controls
    $("#date-picker")?.addEventListener("change", (e) => {
      state.selectedDate = e.target.value;
      loadDashboard();
    });
    const shiftDate = (delta) => {
      const d = new Date(state.selectedDate + "T00:00:00");
      d.setDate(d.getDate() + delta);
      state.selectedDate = d.toISOString().slice(0, 10);
      if ($("#date-picker")) $("#date-picker").value = state.selectedDate;
      loadDashboard();
    };
    $("#date-prev-btn")?.addEventListener("click", () => shiftDate(-1));
    $("#date-next-btn")?.addEventListener("click", () => shiftDate(1));

    $("#copy-yesterday-btn")?.addEventListener("click", async () => {
      const r = await api("/api/food-logs/copy-yesterday", { method: "POST", body: JSON.stringify({ log_date: state.selectedDate }) });
      showToast(`Copied ${r.copied || 0} meals from yesterday`);
      loadDashboard();
    });

    // Quick tools dropdown & Notification bell
    $("#quick-tools-trigger")?.addEventListener("click", (e) => {
      e.stopPropagation();
      $("#notif-drawer")?.classList.add("hidden");
      $("#quick-tools-menu")?.classList.toggle("hidden");
    });
    $("#notif-bell-btn")?.addEventListener("click", (e) => {
      e.stopPropagation();
      $("#quick-tools-menu")?.classList.add("hidden");
      $("#notif-drawer")?.classList.toggle("hidden");
    });
    $$("[data-quick-meal]").forEach((b) => {
      b.addEventListener("click", () => {
        if ($("#meal-type-select")) $("#meal-type-select").value = b.dataset.quickMeal;
        $("#food-search-input")?.focus();
        $("#food-search-input")?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".dropdown-wrap")) {
        $("#quick-tools-menu")?.classList.add("hidden");
        $("#notif-drawer")?.classList.add("hidden");
      }
      if (!e.target.closest(".search-input-wrap")) $("#search-suggestions-box")?.classList.add("hidden");
    });

    // Water & Fasting
    $$("[data-water-add]").forEach((b) => {
      b.addEventListener("click", async () => {
        const lbl = $("#water-label");
        if (lbl) {
          lbl.classList.remove("pulse-bump");
          void lbl.offsetWidth;
          lbl.classList.add("pulse-bump");
        }
        await api("/api/metrics", { method: "PUT", body: JSON.stringify({ log_date: state.selectedDate, add_water_ml: Number(b.dataset.waterAdd) }) });
        loadDashboard(true);
      });
    });
    $("[data-water-reset]")?.addEventListener("click", async () => {
      await api("/api/metrics", { method: "PUT", body: JSON.stringify({ log_date: state.selectedDate, water_ml: 0 }) });
      loadDashboard(true);
    });
    $("#fasting-toggle-btn")?.addEventListener("click", async () => {
      const active = Boolean(state.dashboard?.profile?.fasting_start_iso);
      await api("/api/fasting", { method: "POST", body: JSON.stringify({ action: active ? "stop" : "start" }) });
      loadDashboard(true);
    });

    // Food Search & Filters
    $("#food-search-input")?.addEventListener("input", (e) => {
      clearTimeout(suggestTimer);
      const q = e.target.value.trim();
      suggestTimer = setTimeout(() => {
        loadSearchSuggestions(q);
        if (q.length === 0 || q.length >= 2) runFoodSearch(false);
      }, 220);
    });
    $("#food-search-input")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); runFoodSearch(true); }
    });
    $("#food-search-btn")?.addEventListener("click", () => runFoodSearch(true));
    ["#food-cuisine-filter", "#food-group-filter", "#food-sort-select"].forEach((s) => {
      $(s)?.addEventListener("change", () => runFoodSearch(true));
    });
    $$(".region-pill").forEach((b) => {
      b.addEventListener("click", () => {
        activeRegion = b.dataset.region;
        $$(".region-pill").forEach((p) => p.classList.toggle("active", p === b));
        runFoodSearch(false);
      });
    });

    // Custom Food Creator
    $("#toggle-custom-food-btn")?.addEventListener("click", () => {
      $("#custom-food-panel")?.classList.toggle("hidden");
      $("#quick-tools-menu")?.classList.add("hidden");
    });
    $("#save-custom-food-btn")?.addEventListener("click", async () => {
      const food_name = $("#custom-name")?.value.trim();
      const calories = Number($("#custom-kcal")?.value || 0);
      if (!food_name) return showToast("Enter a food name");
      await api("/api/food-logs", {
        method: "POST",
        body: JSON.stringify({
          log_date: state.selectedDate,
          meal_type: $("#meal-type-select")?.value || "lunch",
          food_name,
          serving: $("#custom-serving")?.value.trim() || "1 serving",
          calories,
          protein_g: Number($("#custom-p")?.value || 0),
          carbs_g: Number($("#custom-c")?.value || 0),
          fat_g: Number($("#custom-f")?.value || 0),
          fiber_g: Number($("#custom-fiber")?.value || 0),
          sugar_g: Number($("#custom-sugar")?.value || 0),
          sodium_mg: Number($("#custom-sod")?.value || 0),
          vitamin_c_mg: Number($("#custom-vitc")?.value || 0),
          vitamin_d_mcg: Number($("#custom-vitd")?.value || 0),
          vitamin_b12_mcg: Number($("#custom-b12")?.value || 0),
          iron_mg: Number($("#custom-iron")?.value || 0),
          calcium_mg: Number($("#custom-calc")?.value || 0),
          potassium_mg: Number($("#custom-pot")?.value || 0),
          caffeine_mg: Number($("#custom-caf")?.value || 0),
          cholesterol_mg: Number($("#custom-chol")?.value || 0),
          source: "user_custom",
        }),
      });
      $("#custom-food-panel")?.classList.add("hidden");
      showToast(`Added ${food_name}`);
      loadDashboard();
    });

    // Barcode Scanner
    $("#barcode-btn")?.addEventListener("click", () => {
      $("#barcode-cam-panel")?.classList.remove("hidden");
      startBarcodeStream($("#barcode-video"), $("#barcode-cam-status"));
    });
    $("#close-barcode-btn")?.addEventListener("click", stopBarcodeScanner);
    $("#nutr-cam-toggle-btn")?.addEventListener("click", () => startBarcodeStream($("#nutr-barcode-video"), $("#nutr-cam-status")));
    $("#nutr-barcode-lookup-btn")?.addEventListener("click", () => lookupBarcode());
    $("#barcode-image-input")?.addEventListener("change", async (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      const url = URL.createObjectURL(f);
      try {
        await loadZxingLibrary();
        if (typeof ZXing !== "undefined" && ZXing.BrowserMultiFormatReader) {
          const r = await new ZXing.BrowserMultiFormatReader().decodeFromImageUrl(url);
          if (r?.text) { lookupBarcode(r.text); return; }
        }
        showToast("Could not detect barcode in image — try entering digits manually.");
      } catch {
        showToast("No barcode detected in image");
      } finally {
        URL.revokeObjectURL(url);
      }
    });

    // Portion Modal
    $("#portion-close-btn")?.addEventListener("click", () => $("#portion-modal")?.classList.add("hidden"));
    $("#portion-cancel-btn")?.addEventListener("click", () => $("#portion-modal")?.classList.add("hidden"));
    $("#portion-amount-input")?.addEventListener("input", refreshPortionPreview);
    $("#portion-unit-select")?.addEventListener("change", refreshPortionPreview);
    $("#portion-confirm-btn")?.addEventListener("click", confirmPortionModal);

    // Nutrition Subtabs
    $$("[data-nutr-subtab]").forEach((b) => {
      b.addEventListener("click", () => {
        const sub = b.dataset.nutrSubtab;
        $$("[data-nutr-subtab]").forEach((x) => x.classList.toggle("active", x === b));
        ["calories", "nutrients", "macros", "scanner"].forEach((k) => $(`#nutr-pane-${k}`)?.classList.toggle("hidden", k !== sub));
      });
    });
    $$("[data-mfp-period]").forEach((b) => {
      b.addEventListener("click", () => {
        mfpPeriod = b.dataset.mfpPeriod;
        $$("[data-mfp-period]").forEach((x) => x.classList.toggle("active", x === b));
        if (state.dashboard) renderNutritionSection(state.dashboard);
      });
    });
    $("#nutr-filter-select")?.addEventListener("change", (e) => {
      nutrFilter = e.target.value;
      if (state.dashboard) renderNutritionSection(state.dashboard);
    });

    // Recipe Builder Events
    $("#recipe-new-reset-btn")?.addEventListener("click", resetRecipeBuilderForm);
    $("#recipe-ing-search-btn")?.addEventListener("click", () => loadRecipeIngredients($("#recipe-ing-search")?.value.trim() || ""));
    $("#recipe-ing-search")?.addEventListener("input", (e) => loadRecipeIngredients(e.target.value.trim()));
    $("#recipe-servings-input")?.addEventListener("input", updateRecipeLiveSummaryOnly);
    $("#recipe-preview-mult")?.addEventListener("input", updateRecipeLiveSummaryOnly);
    $$("[data-rec-view-mode]").forEach((b) => {
      b.addEventListener("click", () => {
        state.recipeSummaryMode = b.dataset.recViewMode;
        $$("[data-rec-view-mode]").forEach((x) => x.classList.toggle("active", x === b));
        updateRecipeLiveSummaryOnly();
      });
    });
    $("#toggle-custom-ing-btn")?.addEventListener("click", () => $("#custom-ing-panel")?.classList.toggle("hidden"));
    $("#add-custom-ing-btn")?.addEventListener("click", () => {
      const name = $("#cing-name")?.value.trim();
      if (!name) return showToast("Enter ingredient name");
      const base_grams = Math.max(1, Number($("#cing-grams")?.value || 100));
      addIngredientToDraft({
        name,
        serving: `${base_grams}g`,
        serving_grams: base_grams,
        calories: Number($("#cing-kcal")?.value || 0),
        protein_g: Number($("#cing-p")?.value || 0),
        carbs_g: Number($("#cing-c")?.value || 0),
        fat_g: Number($("#cing-f")?.value || 0),
        fiber_g: Number($("#cing-fib")?.value || 0),
        sugar_g: Number($("#cing-sug")?.value || 0),
      });
      $("#custom-ing-panel")?.classList.add("hidden");
    });
    $("#recipe-image-input")?.addEventListener("change", (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        const img = new Image();
        img.onload = () => {
          const canvas = document.createElement("canvas");
          const sc = Math.min(1, 600 / Math.max(img.width, img.height));
          canvas.width = Math.round(img.width * sc);
          canvas.height = Math.round(img.height * sc);
          canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
          state.recipeImageData = canvas.toDataURL("image/jpeg", 0.76);
          if ($("#recipe-image-preview")) {
            $("#recipe-image-preview").src = state.recipeImageData;
            $("#recipe-image-preview").classList.remove("hidden");
            $("#recipe-image-clear-btn")?.classList.remove("hidden");
          }
        };
        img.src = reader.result;
      };
      reader.readAsDataURL(file);
    });
    $("#recipe-image-clear-btn")?.addEventListener("click", () => {
      state.recipeImageData = "";
      $("#recipe-image-preview")?.classList.add("hidden");
      $("#recipe-image-clear-btn")?.classList.add("hidden");
    });
    $("#save-recipe-btn")?.addEventListener("click", () => saveRecipe(false));
    $("#save-and-log-recipe-btn")?.addEventListener("click", () => saveRecipe(true));
    $("#saved-recipes-search")?.addEventListener("input", loadRecipes);
    $("#saved-recipes-cuisine-filter")?.addEventListener("change", loadRecipes);

    $("#rdm-close-btn")?.addEventListener("click", () => $("#recipe-detail-modal")?.classList.add("hidden"));
    $("#rdm-log-confirm-btn")?.addEventListener("click", async () => {
      if (!activeDetailRecipe) return;
      await api(`/api/recipes/${activeDetailRecipe.id}/log`, {
        method: "POST",
        body: JSON.stringify({
          log_date: state.selectedDate,
          meal_type: $("#rdm-meal-select")?.value || "lunch",
          servings_consumed: Number($("#rdm-servings-consumed")?.value || 1),
        }),
      });
      $("#recipe-detail-modal")?.classList.add("hidden");
      showToast(`Logged ${activeDetailRecipe.recipe_name}`);
      loadDashboard();
      loadRecipes();
    });

    // Fitness Watch / Gym / Body / Challenges
    $$("[data-watch-subtab]").forEach((b) => {
      b.addEventListener("click", () => {
        const sub = b.dataset.watchSubtab;
        $$("[data-watch-subtab]").forEach((x) => x.classList.toggle("active", x === b));
        ["watch", "gym", "body", "social"].forEach((k) => $(`#watch-pane-${k}`)?.classList.toggle("hidden", k !== sub));
      });
    });
    $("#ble-connect-btn")?.addEventListener("click", pairBleHeartRateWatch);
    $("#simulate-watch-btn")?.addEventListener("click", async () => {
      await api("/api/wearable/simulate", { method: "POST", body: JSON.stringify({ log_date: state.selectedDate }) });
      showToast("Smartwatch synced");
      loadDashboard();
    });
    $("#manual-watch-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      await api("/api/wearable", {
        method: "PUT",
        body: JSON.stringify({
          log_date: state.selectedDate,
          steps: Number($("#w-steps")?.value || 0),
          active_calories: Number($("#w-kcal")?.value || 0),
          avg_hr: Number($("#w-hr")?.value || 72),
          sleep_hours: Number($("#w-sleep")?.value || 7),
          workout_minutes: Number($("#w-min")?.value || 0),
          workout_type: $("#w-type")?.value || "Walking",
        }),
      });
      showToast("Watch telemetry saved");
      loadDashboard();
    });
    $("#watch-import-btn")?.addEventListener("click", async () => {
      const r = await api("/api/wearable/import", { method: "POST", body: JSON.stringify({ payload: $("#watch-import-text")?.value }) });
      showToast(`Imported ${r.imported || 0} watch rows`);
      loadDashboard();
    });
    $("#chart-range-select")?.addEventListener("change", (e) => {
      state.rangeDays = Number(e.target.value);
      loadDashboard();
    });
    $("#gym-log-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const res = await api("/api/workouts", {
        method: "POST",
        body: JSON.stringify({
          log_date: state.selectedDate,
          exercise_name: $("#gym-exercise")?.value.trim(),
          muscle_group: $("#gym-muscle")?.value,
          weight_kg: Number($("#gym-weight")?.value || 0),
          sets: Number($("#gym-sets")?.value || 1),
          reps: Number($("#gym-reps")?.value || 1),
          rest_sec: Number($("#gym-rest")?.value || 90),
          notes: $("#gym-notes")?.value.trim(),
        }),
      });
      showToast(res.is_new_pr ? "New Personal Record!" : "Workout logged");
      loadWorkouts();
    });
    $("#body-meas-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      await api("/api/measurements", {
        method: "PUT",
        body: JSON.stringify({
          log_date: state.selectedDate,
          waist_cm: Number($("#bm-waist")?.value || 0) || null,
          chest_cm: Number($("#bm-chest")?.value || 0) || null,
          arms_cm: Number($("#bm-arms")?.value || 0) || null,
          hips_cm: Number($("#bm-hips")?.value || 0) || null,
          thighs_cm: Number($("#bm-thighs")?.value || 0) || null,
          neck_cm: Number($("#bm-neck")?.value || 0) || null,
        }),
      });
      showToast("Body measurements saved");
      loadMeasurements();
    });
    $("#create-challenge-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      await api("/api/challenges", {
        method: "POST",
        body: JSON.stringify({
          title: $("#ch-title")?.value.trim(),
          metric: $("#ch-metric")?.value,
          target_value: Number($("#ch-target")?.value || 60000),
        }),
      });
      $("#ch-title").value = "";
      showToast("Challenge created");
      loadChallenges();
    });
    $("#join-code-btn")?.addEventListener("click", async () => {
      const code = $("#join-code-input")?.value.trim();
      if (!code) return;
      await api("/api/challenges/join", { method: "POST", body: JSON.stringify({ invite_code: code }) });
      $("#join-code-input").value = "";
      showToast("Joined challenge");
      loadChallenges();
    });

    // Reports & Grocery
    $("#generate-report-btn")?.addEventListener("click", generateReport);
    $("#print-report-btn")?.addEventListener("click", () => window.print());
    $("#generate-grocery-btn")?.addEventListener("click", generateGroceryPlan);

    // Settings Toggles & Controls (100% persisted)
    $$("[data-pref-palette]").forEach((b) => {
      b.addEventListener("click", () => {
        const pal = b.dataset.prefPalette;
        const patch = { color_palette: pal, theme_mode: pal === "oled" ? "dark" : "light" };
        persistPreferences(patch);
        showToast(`Palette: ${pal.toUpperCase()}`);
      });
    });
    $$("[data-pref-theme]").forEach((b) => b.addEventListener("click", () => {
      const mode = b.dataset.prefTheme;
      const patch = { theme_mode: mode };
      if (mode === "light" && state.prefs.color_palette === "oled") patch.color_palette = "paper";
      persistPreferences(patch);
    }));
    $$("[data-logo-style]").forEach((b) => b.addEventListener("click", () => {
      const style = b.dataset.logoStyle;
      persistPreferences({ logo_style: style });
      showToast(`Logo set to ${style.toUpperCase()}`);
    }));
    $$("[data-logo-mode]").forEach((b) => b.addEventListener("click", () => {
      const mode = b.dataset.logoMode;
      persistPreferences({ logo_mode: mode });
      showToast(`Logo look: ${mode.toUpperCase()}`);
    }));
    $$("[data-pref-units]").forEach((b) => b.addEventListener("click", () => persistPreferences({ unit_system: b.dataset.prefUnits })));
    $$("[data-pref-calmode]").forEach((b) => b.addEventListener("click", () => persistPreferences({ calorie_display: b.dataset.prefCalmode })));
    $$("[data-pref-macromode]").forEach((b) => b.addEventListener("click", () => persistPreferences({ macro_display_mode: b.dataset.prefMacromode })));

    $("#pref-show-hero")?.addEventListener("change", (e) => persistPreferences({ show_hero_deck: e.target.checked }));
    $("#pref-show-vibe")?.addEventListener("change", (e) => persistPreferences({ show_vibe_strip: e.target.checked }));
    $("#pref-show-tools")?.addEventListener("change", (e) => persistPreferences({ show_tools_grid: e.target.checked }));
    $("#pref-sidebar-collapsed")?.addEventListener("change", (e) => persistPreferences({ sidebar_collapsed: e.target.checked }));
    $("#pref-compact-mode")?.addEventListener("change", (e) => persistPreferences({ compact_mode: e.target.checked }));
    $("#pref-show-equation")?.addEventListener("change", (e) => persistPreferences({ show_equation_bar: e.target.checked }));
    $("#pref-show-favorites")?.addEventListener("change", (e) => persistPreferences({ show_favorites_strip: e.target.checked }));
    $("#pref-fasting-enabled")?.addEventListener("change", (e) => persistPreferences({ fasting_enabled: e.target.checked }));
    $("#pref-online-search")?.addEventListener("change", (e) => persistPreferences({ online_search_enabled: e.target.checked }));
    $("#pref-verification-badges")?.addEventListener("change", (e) => persistPreferences({ show_verification_badges: e.target.checked }));
    $("#pref-reminders")?.addEventListener("change", async (e) => {
      if (e.target.checked && "Notification" in window && Notification.permission === "default") {
        await Notification.requestPermission();
      }
      persistPreferences({ hydration_reminders: e.target.checked });
    });

    $("#clear-recent-searches-btn")?.addEventListener("click", async () => {
      await api("/api/foods/recent", { method: "DELETE" });
      if (state.dashboard) {
        state.dashboard.recent_searches = [];
        renderQuickStrips(state.dashboard);
      }
      showToast("Search history cleared");
    });
    $("#test-reminder-btn")?.addEventListener("click", () => {
      if ("Notification" in window && Notification.permission === "granted") {
        new Notification("FitNetics Reminder", { body: "Check your hydration & protein balance!" });
      } else {
        showToast("Reminder triggered — allow browser notifications for OS alerts.");
      }
    });

    $("#profile-form")?.addEventListener("submit", (e) => {
      e.preventDefault();
      saveProfileSettings(true);
    });
    $("#save-custom-macros-btn")?.addEventListener("click", () => saveProfileSettings(false));

    $("#copy-lan-btn")?.addEventListener("click", async () => {
      const txt = $("#lan-url-label")?.textContent || "";
      if (navigator.clipboard) await navigator.clipboard.writeText(txt);
      showToast("LAN URL copied");
    });
    $("#export-backup-btn")?.addEventListener("click", async () => {
      const data = await api("/api/sync/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `fitnetics-backup-${state.selectedDate}.json`;
      a.click();
    });
    $("#export-csv-btn")?.addEventListener("click", () => {
      if (!state.token) return;
      fetch("/api/export/csv", { headers: { Authorization: `Bearer ${state.token}` } })
        .then((r) => r.blob())
        .then((b) => {
          const a = document.createElement("a");
          a.href = URL.createObjectURL(b);
          a.download = `fitnetics-diary-${state.selectedDate}.csv`;
          a.click();
        });
    });
    $("#import-backup-input")?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const obj = JSON.parse(await file.text());
      await api("/api/sync/import", { method: "POST", body: JSON.stringify(obj) });
      showToast("Backup restored");
      loadDashboard();
    });
    $("#logout-all-btn")?.addEventListener("click", async () => {
      await api("/api/auth/logout-all", { method: "POST" });
      handleSignOutLocal();
    });

    // Profile Avatar upload (PNG/JPEG/WebP safe client crop -> DataURL)
    $("#prof-avatar-input")?.addEventListener("change", (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      if (!["image/png", "image/jpeg", "image/webp"].includes(f.type)) {
        return showToast("Use PNG, JPEG, or WebP images only");
      }
      const reader = new FileReader();
      reader.onload = () => {
        const img = new Image();
        img.onload = () => {
          const canvas = document.createElement("canvas");
          const size = 160;
          canvas.width = size;
          canvas.height = size;
          const ctx = canvas.getContext("2d");
          const minSide = Math.min(img.width, img.height);
          const sx = (img.width - minSide) / 2;
          const sy = (img.height - minSide) / 2;
          ctx.drawImage(img, sx, sy, minSide, minSide, 0, 0, size, size);
          state.avatarData = canvas.toDataURL("image/jpeg", 0.82);
          if ($("#prof-avatar-preview")) {
            $("#prof-avatar-preview").src = state.avatarData;
            $("#prof-avatar-preview").classList.remove("hidden");
          }
          $("#prof-avatar-clear")?.classList.remove("hidden");
        };
        img.src = String(reader.result || "");
      };
      reader.readAsDataURL(f);
    });
    $("#prof-avatar-clear")?.addEventListener("click", () => {
      state.avatarData = "";
      if ($("#prof-avatar-input")) $("#prof-avatar-input").value = "";
      $("#prof-avatar-preview")?.classList.add("hidden");
      $("#prof-avatar-clear")?.classList.add("hidden");
    });

    // Account Email Verification, 2FA (TOTP MFA) & Self-Service Deletion
    $("#sec-verify-req-btn")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/auth/verify-email/request", { method: "POST" });
        $("#sec-verify-box")?.classList.remove("hidden");
        if ($("#sec-verify-hint")) $("#sec-verify-hint").textContent = res.verification_token ? `Token: ${res.verification_token}` : res.message;
        if (res.verification_token && $("#sec-verify-tok-input")) $("#sec-verify-tok-input").value = res.verification_token;
      } catch (err) {
        showToast(err.message);
      }
    });
    $("#sec-verify-confirm-btn")?.addEventListener("click", async () => {
      const token = $("#sec-verify-tok-input")?.value.trim();
      try {
        await api("/api/auth/verify-email/confirm", { method: "POST", body: JSON.stringify({ token }) });
        if (state.user) state.user.email_verified = true;
        $("#sec-verify-box")?.classList.add("hidden");
        renderSecurityStatus(state.user);
        showToast("Email verified!");
      } catch (err) {
        showToast(err.message);
      }
    });
    $("#sec-mfa-toggle-btn")?.addEventListener("click", async () => {
      if (state.user?.mfa_enabled) {
        const pw = prompt("Enter your account password to disable Two-Factor Authentication:");
        if (!pw) return;
        try {
          await api("/api/auth/mfa/disable", { method: "POST", body: JSON.stringify({ password: pw }) });
          state.user.mfa_enabled = false;
          renderSecurityStatus(state.user);
          showToast("Two-Factor Authentication disabled");
        } catch (err) {
          showToast(err.message);
        }
        return;
      }
      try {
        const res = await api("/api/auth/mfa/setup", { method: "POST" });
        if ($("#sec-mfa-secret")) $("#sec-mfa-secret").textContent = res.secret;
        $("#sec-mfa-box")?.classList.remove("hidden");
      } catch (err) {
        showToast(err.message);
      }
    });
    $("#sec-mfa-enable-btn")?.addEventListener("click", async () => {
      const code = $("#sec-mfa-code")?.value.trim();
      try {
        await api("/api/auth/mfa/enable", { method: "POST", body: JSON.stringify({ code }) });
        if (state.user) state.user.mfa_enabled = true;
        $("#sec-mfa-box")?.classList.add("hidden");
        renderSecurityStatus(state.user);
        showToast("2FA Authenticator enabled");
      } catch (err) {
        showToast(err.message);
      }
    });
    $("#sec-delete-acct-btn")?.addEventListener("click", async () => {
      const confirmTxt = prompt('Type "DELETE" in all caps to permanently erase your account and nutrition records:');
      if (confirmTxt !== "DELETE") return;
      const password = state.user?.is_guest ? "" : (prompt("Enter your current password to confirm deletion:") || "");
      if (!state.user?.is_guest && !password) return;
      try {
        await api("/api/auth/account", { method: "DELETE", body: JSON.stringify({ confirm: "DELETE", password }) });
        showToast("Account permanently deleted");
        handleSignOutLocal();
      } catch (err) {
        showToast(err.message);
      }
    });

    // Onboarding & Update Check
    $$("[data-ob-goal]").forEach((b) => {
      b.addEventListener("click", () => {
        obGoal = b.dataset.obGoal;
        $$("[data-ob-goal]").forEach((x) => x.classList.toggle("active", x === b));
        updateOnboardingPreview();
      });
    });
    ["#ob-activity", "#ob-age", "#ob-gender", "#ob-height", "#ob-weight"].forEach((s) => $(s)?.addEventListener("input", updateOnboardingPreview));
    $("#ob-next-btn")?.addEventListener("click", () => { if (obStep < 3) { obStep += 1; renderOnboardingStep(); } });
    $("#ob-back-btn")?.addEventListener("click", () => { if (obStep > 1) { obStep -= 1; renderOnboardingStep(); } });
    $("#ob-skip-btn")?.addEventListener("click", async () => {
      await api("/api/profile", { method: "PUT", body: JSON.stringify({ recalculate: false, onboarding_completed: true }) });
      $("#onboarding-modal")?.classList.add("hidden");
    });
    $("#ob-finish-btn")?.addEventListener("click", async () => {
      await api("/api/profile", {
        method: "PUT",
        body: JSON.stringify({
          goal: obGoal,
          activity_level: $("#ob-activity")?.value || "moderate",
          dietary_preference: $("#ob-diet")?.value || "omnivore",
          allergies: $("#ob-allergies")?.value.trim() || "",
          age: Number($("#ob-age")?.value || 21),
          gender: $("#ob-gender")?.value || "male",
          height_cm: Number($("#ob-height")?.value || 172),
          weight_kg: Number($("#ob-weight")?.value || 70),
          target_weight_kg: Number($("#ob-target-weight")?.value || 68),
          steps_target: Number($("#ob-steps")?.value || 9000),
          recalculate: true,
          onboarding_completed: true,
          log_initial_weight: true,
        }),
      });
      $("#onboarding-modal")?.classList.add("hidden");
      showToast("Plan saved");
      loadDashboard();
    });
    $("#rerun-onboarding-btn")?.addEventListener("click", () => openOnboardingModal(state.dashboard?.profile));

    $("#check-update-btn")?.addEventListener("click", () => checkForAppUpdates(true));
    $("#download-update-btn")?.addEventListener("click", triggerSupportedUpdate);
    $("#banner-update-btn")?.addEventListener("click", () => openUpdateModal(latestUpdate));
    $("#banner-update-dismiss")?.addEventListener("click", () => $("#update-available-banner")?.classList.add("hidden"));
    $("#upd-now-btn")?.addEventListener("click", triggerSupportedUpdate);
    $("#upd-later-btn")?.addEventListener("click", () => {
      if (latestUpdate?.latest_version) {
        sessionStorage.setItem(`aurafit_upd_dismiss_${latestUpdate.latest_version}`, "1");
        api("/api/app/update-event", {
          method: "POST",
          body: JSON.stringify({
            release_id: latestUpdate.release_id,
            client_version: latestUpdate.current_version,
            platform: latestUpdate.platform,
            event_type: "dismissed",
          }),
        }).catch(() => {});
      }
      $("#update-modal")?.classList.add("hidden");
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    loadCachedPrefs();
    applyPreferencesToUI(false);
    initPWA();
    bindAuth();
    bindAppEvents();
    initSession();
  });
})();
