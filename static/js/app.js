/* AuraFit Frontend Application Controller */

(() => {
  const state = {
    token: localStorage.getItem("aurafit_token") || "",
    user: null,
    selectedDate: new Date().toISOString().slice(0, 10),
    rangeDays: 14,
    dashboard: null,
    lastKnownUpdate: null,
    authMode: "login",
    deferredInstallPrompt: null,
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function detectClientPlatform() {
    const ua = navigator.userAgent.toLowerCase();
    if (window.location.search.includes("desktop=1") || ua.includes("aurafit-desktop")) {
      return "desktop";
    }
    if (/android|iphone|ipad|mobile/.test(ua)) {
      return "android";
    }
    return "web";
  }

  function showToast(msg) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => el.classList.add("hidden"), 2800);
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function api(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    if (state.token) {
      headers.Authorization = `Bearer ${state.token}`;
    }
    const res = await fetch(path, { ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      if (res.status === 401 && path !== "/api/auth/login" && path !== "/api/auth/register") {
        signOutLocal();
      }
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  // -------------------------
  // Theme & PWA
  // -------------------------

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "dark" ? "#0b0c0e" : "#f7f7f5");
    $$("[data-theme-toggle]").forEach((btn) => {
      btn.textContent = theme === "dark" ? "☀ Light" : "☾ Dark";
    });
  }

  function initTheme() {
    const saved = localStorage.getItem("aurafit_theme");
    const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(saved || (prefersDark ? "dark" : "light"));
  }

  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme");
    const next = cur === "dark" ? "light" : "dark";
    localStorage.setItem("aurafit_theme", next);
    applyTheme(next);
    if (state.dashboard) {
      renderDashboard(state.dashboard);
    }
  }

  function initPWA() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    window.addEventListener("beforeinstallprompt", (e) => {
      e.preventDefault();
      state.deferredInstallPrompt = e;
      $("#install-pwa-btn").classList.remove("hidden");
    });
    $("#install-pwa-btn").addEventListener("click", async () => {
      if (!state.deferredInstallPrompt) return;
      state.deferredInstallPrompt.prompt();
      await state.deferredInstallPrompt.userChoice;
      state.deferredInstallPrompt = null;
      $("#install-pwa-btn").classList.add("hidden");
    });
    $("#pwa-install-btn")?.addEventListener("click", async () => {
      if (state.deferredInstallPrompt) {
        state.deferredInstallPrompt.prompt();
        await state.deferredInstallPrompt.userChoice;
        state.deferredInstallPrompt = null;
        return;
      }
      showToast("In Android Chrome: tap ⋮ menu → 'Install app / Add to Home screen', or grab an APK from GitHub Releases.");
    });
  }

  // -------------------------
  // Auth
  // -------------------------

  function signOutLocal() {
    state.token = "";
    state.user = null;
    localStorage.removeItem("aurafit_token");
    $("#app-shell").classList.add("hidden");
    $("#auth-view").classList.remove("hidden");
  }

  async function initSession() {
    if (!state.token) {
      $("#auth-view").classList.remove("hidden");
      return;
    }
    try {
      const me = await api("/api/auth/me");
      state.user = me.user;
      enterApp(me.device.platform, me.onboarding_completed !== false);
    } catch {
      signOutLocal();
    }
  }

  function refreshRoleVisibility() {
    const isAdmin = Boolean(state.user?.is_admin && !state.user?.is_guest);
    const isGuest = Boolean(state.user?.is_guest);
    $("#admin-nav-btn")?.classList.toggle("hidden", !isAdmin);
    $("#account-admin-btn")?.classList.toggle("hidden", !isAdmin);
    $("#guest-upgrade-card")?.classList.toggle("hidden", !isGuest);
    if (isAdmin) loadAdminUsers();
  }

  function enterApp(platform, onboardingCompleted = true) {
    $("#auth-view").classList.add("hidden");
    $("#app-shell").classList.remove("hidden");
    $("#platform-badge").textContent = state.user?.is_guest ? `${platform.toUpperCase()} GUEST` : platform.toUpperCase();
    $("#greeting-text").textContent = `Welcome, ${state.user?.name || "Athlete"}`;
    $("#date-picker").value = state.selectedDate;
    refreshRoleVisibility();
    loadDashboard();
    loadSearchFoods("");
    loadReportHistory();
    loadLanInfo();
    loadRecipes();
    loadWorkouts();
    loadMeasurements();
    loadChallenges();
    checkForAppUpdates(false);
    if (!onboardingCompleted) {
      openOnboardingModal();
    }
  }

  function bindAuth() {
    $$("[data-auth-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.authMode = btn.dataset.authTab;
        $$("[data-auth-tab]").forEach((b) => b.classList.toggle("active", b === btn));
        const isReg = state.authMode === "register";
        $("#register-name-wrap").classList.toggle("hidden", !isReg);
        $("#auth-submit-btn").textContent = isReg ? "Create Account" : "Sign In";
        $("#auth-error").classList.add("hidden");
      });
    });

    $("#auth-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("#auth-error").classList.add("hidden");
      const endpoint = state.authMode === "register" ? "/api/auth/register" : "/api/auth/login";
      const platform = detectClientPlatform();
      const body = {
        name: $("#auth-name").value.trim(),
        email: $("#auth-email").value.trim(),
        password: $("#auth-password").value,
        platform,
        device_name: $("#auth-device").value.trim() || `${platform.toUpperCase()} (${navigator.platform || "Device"})`,
      };
      try {
        const res = await api(endpoint, { method: "POST", body: JSON.stringify(body) });
        state.token = res.token;
        state.user = res.user;
        localStorage.setItem("aurafit_token", res.token);
        enterApp(res.platform || platform, res.onboarding_completed !== false);
      } catch (err) {
        $("#auth-error").textContent = err.message;
        $("#auth-error").classList.remove("hidden");
      }
    });

    $("#guest-login-btn")?.addEventListener("click", async () => {
      $("#auth-error").classList.add("hidden");
      const platform = detectClientPlatform();
      try {
        const res = await api("/api/auth/guest", {
          method: "POST",
          body: JSON.stringify({
            platform,
            device_name: $("#auth-device").value.trim() || `Guest ${platform.toUpperCase()}`,
          }),
        });
        state.token = res.token;
        state.user = res.user;
        localStorage.setItem("aurafit_token", res.token);
        showToast("Signed in as temporary 24h Guest");
        enterApp(res.platform || platform, res.onboarding_completed !== false);
      } catch (err) {
        $("#auth-error").textContent = err.message;
        $("#auth-error").classList.remove("hidden");
      }
    });

    $("#upgrade-guest-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/upgrade-guest", {
          method: "POST",
          body: JSON.stringify({
            name: $("#upg-name").value.trim(),
            email: $("#upg-email").value.trim(),
            password: $("#upg-password").value,
          }),
        });
        state.user = res.user;
        $("#greeting-text").textContent = `Welcome, ${state.user.name}`;
        $("#platform-badge").textContent = detectClientPlatform().toUpperCase();
        refreshRoleVisibility();
        showToast("Account saved permanently!");
      } catch (err) {
        showToast(err.message);
      }
    });

    $("#logout-btn").addEventListener("click", async () => {
      try {
        await api("/api/auth/logout", { method: "POST" });
      } catch {}
      signOutLocal();
    });

    $("#logout-all-btn")?.addEventListener("click", async () => {
      try {
        await api("/api/auth/logout-all", { method: "POST" });
      } catch {}
      signOutLocal();
      showToast("Signed out across all connected devices");
    });
  }

  // -------------------------
  // Navigation & Dates
  // -------------------------

  let mfpSubtab = "calories";
  let mfpPeriod = "day";

  function switchView(viewId) {
    const titles = {
      today: "Daily Balance",
      nutrition: "Nutrition",
      watch: "Fitness & Smartwatch",
      report: "AI Insights & Prep",
      sync: "Account & Sync",
      admin: "Admin Users Dashboard",
    };
    $("#view-title").textContent = titles[viewId] || "AuraFit";
    $$(".view-section").forEach((s) => s.classList.toggle("active", s.id === `view-${viewId}`));
    $$(".nav-item, .mobile-nav-item").forEach((btn) =>
      btn.classList.toggle("active", btn.dataset.view === viewId)
    );
    closeAllDropdowns();
    if (viewId !== "today") {
      stopNutrScanner();
    }
    if (viewId === "nutrition" && state.dashboard) {
      renderNutritionSection(state.dashboard);
    }
    if (viewId === "watch" && state.dashboard) {
      AuraCharts.renderAllCharts(state.dashboard.timeline, state.dashboard.profile);
    }
    if (viewId === "admin") {
      loadAdminUsers();
    }
  }

  function switchNutrSubtab(tab) {
    mfpSubtab = tab;
    $$("[data-nutr-subtab]").forEach((b) => b.classList.toggle("active", b.dataset.nutrSubtab === tab));
    ["calories", "nutrients", "macros"].forEach((t) =>
      $(`#nutr-pane-${t}`)?.classList.toggle("hidden", t !== tab)
    );
    if (state.dashboard) {
      renderNutritionSection(state.dashboard);
    }
  }

  function switchMfpPeriod(period) {
    mfpPeriod = period;
    $$("[data-mfp-period]").forEach((b) => b.classList.toggle("active", b.dataset.mfpPeriod === period));
    if (state.dashboard) {
      renderNutritionSection(state.dashboard);
    }
  }

  function switchAiSubtab(tab) {
    $$("[data-ai-subtab]").forEach((b) => b.classList.toggle("active", b.dataset.aiSubtab === tab));
    $("#ai-pane-health")?.classList.toggle("hidden", tab !== "health");
    $("#ai-pane-grocery")?.classList.toggle("hidden", tab !== "grocery");
  }

  function switchWatchSubtab(tab) {
    $$("[data-watch-subtab]").forEach((b) => b.classList.toggle("active", b.dataset.watchSubtab === tab));
    ["watch", "gym", "body", "social"].forEach((t) =>
      $(`#watch-pane-${t}`)?.classList.toggle("hidden", t !== tab)
    );
    if (tab === "watch" && state.dashboard) {
      AuraCharts.renderAllCharts(state.dashboard.timeline, state.dashboard.profile);
    } else if (tab === "gym") {
      loadWorkouts();
    } else if (tab === "body") {
      loadMeasurements();
    } else if (tab === "social") {
      loadChallenges();
    }
  }

  function closeAllDropdowns() {
    $$(".dropdown-menu").forEach((m) => m.classList.add("hidden"));
    $$("[aria-expanded]").forEach((b) => b.setAttribute("aria-expanded", "false"));
  }

  function shiftDate(deltaDays) {
    const d = new Date(`${state.selectedDate}T00:00:00`);
    d.setDate(d.getDate() + deltaDays);
    state.selectedDate = d.toISOString().slice(0, 10);
    $("#date-picker").value = state.selectedDate;
    loadDashboard();
  }

  // -------------------------
  // Dashboard Rendering
  // -------------------------

  async function loadDashboard(silent = false) {
    try {
      const data = await api(
        `/api/dashboard?date=${encodeURIComponent(state.selectedDate)}&days=${state.rangeDays}`
      );
      state.dashboard = data;
      renderDashboard(data);
      const timeStr = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      $("#sync-status-text").textContent = `Synced ${timeStr} (${data.devices.length} dev)`;
    } catch (err) {
      if (!silent) showToast(err.message);
    }
  }

  function renderDashboard(data) {
    const { profile, totals, wearable, metrics, foods, favorites, timeline, heatmap, streak_days, devices } = data;
    const activeBurn = wearable.active_calories || 0;
    const netIntake = totals.calories - activeBurn;
    const remaining = profile.daily_calories + activeBurn - totals.calories;

    // Ring & Balance
    AuraCharts.renderCalorieRing(
      $("#calorie-ring-container"),
      remaining,
      profile.daily_calories,
      totals.calories,
      activeBurn
    );
    $("#stat-goal-kcal").textContent = profile.daily_calories;
    $("#stat-food-kcal").textContent = totals.calories;
    $("#stat-burn-kcal").textContent = `+${activeBurn}`;
    $("#stat-net-kcal").textContent = netIntake;
    $("#streak-badge").textContent = `${streak_days ?? 0}d streak`;
    if ($("#eq-goal-kcal")) $("#eq-goal-kcal").textContent = profile.daily_calories;
    if ($("#eq-food-kcal")) $("#eq-food-kcal").textContent = totals.calories;
    if ($("#eq-burn-kcal")) $("#eq-burn-kcal").textContent = activeBurn;
    if ($("#eq-rem-kcal")) $("#eq-rem-kcal").textContent = remaining;

    // Macros
    $("#fiber-label").textContent = `${totals.fiber_g}g fiber`;
    setMacro("p", totals.protein_g, profile.protein_g);
    setMacro("c", totals.carbs_g, profile.carbs_g);
    setMacro("f", totals.fat_g, profile.fat_g);

    // Vitals
    $("#water-current").textContent = metrics.water_ml || 0;
    $("#water-target").textContent = profile.water_ml_target;
    $("#weight-input").value = metrics.weight_kg ?? profile.weight_kg;
    $("#mini-steps").textContent = (wearable.steps || 0).toLocaleString();
    $("#mini-burn").textContent = activeBurn;
    $("#watch-mini-device").textContent = wearable.device_name || "Watch";

    // Favorites
    const favStrip = $("#favorites-strip");
    favStrip.innerHTML = favorites.length
      ? favorites
          .map(
            (f, i) =>
              `<button type="button" class="fav-chip" data-fav-idx="${i}">+ ${escapeHtml(f.food_name)} (${f.calories})</button>`
          )
          .join("")
      : `<span class="muted">Star logged foods to pin 1-tap favorites here.</span>`;
    favStrip.querySelectorAll(".fav-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const f = favorites[Number(btn.dataset.favIdx)];
        openPortionModal({ ...f, name: f.food_name, source: "favorite" });
      });
    });

    // Meal Groups
    renderMealGroups(foods);

    // Watch View KPIs & Form
    $("#watch-device-label").textContent = wearable.synced_at
      ? `${wearable.device_name} · Last sync ${new Date(wearable.synced_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`
      : "No smartwatch synced for this day yet";
    $("#watch-steps-kpi").textContent = (wearable.steps || 0).toLocaleString();
    $("#watch-kcal-kpi").textContent = `${activeBurn} kcal`;
    $("#watch-hr-kpi").textContent = `${wearable.avg_hr || "--"} / ${wearable.resting_hr || "--"} bpm`;
    $("#watch-sleep-kpi").textContent = `${wearable.sleep_hours || 0}h · ${wearable.workout_minutes || 0}m`;

    $("#w-steps").value = wearable.steps || 0;
    $("#w-kcal").value = wearable.active_calories || 0;
    $("#w-hr").value = wearable.avg_hr || 74;
    $("#w-sleep").value = wearable.sleep_hours || 7.2;
    $("#w-min").value = wearable.workout_minutes || 0;
    $("#w-type").value = wearable.workout_type || "Walking";

    $("#weight-goal-chip").textContent = `Target: ${profile.target_weight_kg} kg`;
    renderHeatmap(heatmap);
    AuraCharts.renderAllCharts(timeline, profile);

    // Profile & Sync Tab
    $("#p-name").value = state.user?.name || "";
    $("#p-age").value = profile.age;
    $("#p-gender").value = profile.gender;
    $("#p-height").value = profile.height_cm;
    $("#p-weight").value = profile.weight_kg;
    $("#p-target-weight").value = profile.target_weight_kg;
    $("#p-activity").value = profile.activity_level;
    $("#p-goal").value = profile.goal;
    $("#p-steps").value = profile.steps_target;
    $("#p-cal-custom").value = profile.daily_calories;
    $("#p-prot-custom").value = profile.protein_g;
    $("#p-carb-custom").value = profile.carbs_g;
    $("#p-fat-custom").value = profile.fat_g;
    $("#p-or-model").value = profile.openrouter_model || "meta-llama/llama-3.3-70b-instruct:free";
    if ($("#profile-bmi-summary") && profile.bmi) {
      $("#profile-bmi-summary").textContent = `BMI ${profile.bmi} (${profile.bmi_category}) · Healthy: ${profile.healthy_weight_min_kg}–${profile.healthy_weight_max_kg} kg`;
    }
    renderFastingStatus(profile);
    $("#ai-key-status").textContent = profile.has_openrouter_key
      ? `OpenRouter (${profile.openrouter_key_preview})`
      : "Local Fallback";

    $("#devices-list").innerHTML = devices
      .map(
        (d) => `
      <div class="device-row">
        <div>
          <strong>${escapeHtml(d.device_name)}</strong>
          <div class="muted">${escapeHtml(d.platform.toUpperCase())} · Last seen ${new Date(d.last_seen).toLocaleString()}</div>
        </div>
        <span class="badge-pill">${d.is_current ? "This Device" : "Synced"}</span>
      </div>`
      )
      .join("");

    updateSmartCoach(data);
    renderMicronutrients(data.micronutrients || [], data.exceeded_limits || []);
    renderNutritionSection(data);
  }

  function renderFastingStatus(profile) {
    const labelEl = $("#fasting-status-text");
    const btnEl = $("#fasting-toggle-btn");
    if (!labelEl || !btnEl) return;
    const startIso = profile.fasting_start_iso;
    const goalHrs = profile.fasting_goal_hours || 16;
    if (!startIso) {
      labelEl.textContent = "Eating Window";
      btnEl.textContent = "Start Fast";
      return;
    }
    const diffMs = Math.max(0, Date.now() - new Date(startIso).getTime());
    const hrs = Math.floor(diffMs / 3600000);
    const mins = Math.floor((diffMs % 3600000) / 60000);
    labelEl.textContent = `Fasting ${hrs}h ${mins}m / ${goalHrs}h`;
    btnEl.textContent = "End Fast";
  }

  let nutrFilter = "all";

  function buildMicroTileHtml(m) {
    const barPct = Math.min(100, m.pct);
    const fillClass = m.status === "over" ? "over" : m.status === "warn" ? "warn" : m.status === "low" ? "low" : "";
    const limitTag = m.kind === "max" ? `max ${m.target}` : `goal ${m.target}`;
    return `
      <div class="micro-tile ${m.status === "over" ? "is-over" : ""}">
        <div class="micro-tile-top">
          <strong>${escapeHtml(m.label)}</strong>
          <span class="num">${m.pct}%</span>
        </div>
        <div class="muted num">${m.value} / ${limitTag} ${escapeHtml(m.unit)}</div>
        <div class="progress-track"><div class="micro-fill ${fillClass}" style="width:${barPct}%"></div></div>
      </div>`;
  }

  function renderMicronutrients(items, exceeded) {
    const badge = $("#limit-status-badge");
    const alertBox = $("#excess-alerts-box");
    const grid = $("#micronutrients-grid");

    if (exceeded.length) {
      badge.textContent = `${exceeded.length} Limit Exceeded`;
      badge.classList.add("danger");
      alertBox.classList.remove("hidden");
      alertBox.innerHTML = exceeded
        .map((ex) => {
          const sources = (ex.top_sources || [])
            .map((s) => `${escapeHtml(s.food_name)} (${s.amount} ${ex.unit})`)
            .join(", ");
          return `
            <div class="excess-alert-row">
              <div>
                <strong>${escapeHtml(ex.label)}: ${ex.value} / ${ex.limit} ${escapeHtml(ex.unit)}</strong>
                <div class="muted">${sources ? `Top sources: ${sources}` : "Above daily requirement"}</div>
              </div>
              <span class="excess-tag num">+${ex.excess} ${escapeHtml(ex.unit)} over (${ex.pct}%)</span>
            </div>`;
        })
        .join("");
    } else {
      badge.textContent = "Within Limits";
      badge.classList.remove("danger");
      alertBox.classList.add("hidden");
      alertBox.innerHTML = "";
    }

    // Keep Today view compact with 8 key highlights (Vit C, D, B12, Iron, Calcium, Caffeine, Sodium, Sugar)
    const highlightKeys = new Set([
      "vitamin_c_mg", "vitamin_d_mcg", "vitamin_b12_mcg", "iron_mg",
      "calcium_mg", "caffeine_mg", "sodium_mg", "sugar_g"
    ]);
    const highlights = items.filter((m) => highlightKeys.has(m.key));
    grid.innerHTML = highlights.map(buildMicroTileHtml).join("");
  }

  function renderNutritionSection(data) {
    const profile = data.profile;
    const isWeek = mfpPeriod === "week";
    const activeTotals = isWeek && data.week_totals ? data.week_totals : data.totals;
    const activeMeals = isWeek && data.meal_calories?.week ? data.meal_calories.week : (data.meal_calories?.day || {});
    const items = data.micronutrients || [];
    const exceeded = data.exceeded_limits || [];
    const boosters = data.nutrient_recommendations || [];

    // --- 1. MFP CALORIES PANE ---
    $("#mfp-cal-chart-title").textContent = isWeek ? "7-Day Calorie Trend" : "Calories by Meal";
    $("#mfp-cal-period-label").textContent = isWeek ? "7-Day Average" : data.selected_date;
    $("#mfp-cal-goal-pill").textContent = `Goal: ${profile.daily_calories} kcal`;
    const totalMealCal = Math.max(1, (activeMeals.breakfast || 0) + (activeMeals.lunch || 0) + (activeMeals.dinner || 0) + (activeMeals.snack || 0));
    const mealDefs = [
      { key: "breakfast", label: "Breakfast", color: "#3b82f6" },
      { key: "lunch", label: "Lunch", color: "#10b981" },
      { key: "dinner", label: "Dinner", color: "#f59e0b" },
      { key: "snack", label: "Snacks", color: "#6366f1" },
    ];
    $("#mfp-meal-rows").innerHTML = mealDefs
      .map((m) => {
        const val = activeMeals[m.key] || 0;
        const pct = Math.round((val / totalMealCal) * 100);
        return `
          <div class="mfp-meal-row">
            <div class="mfp-meal-left">
              <span class="swatch-dot" style="background:${m.color}"></span>
              <strong>${m.label}</strong>
            </div>
            <span class="num">${pct}% &middot; <strong>${val} kcal</strong></span>
          </div>`;
      })
      .join("");
    $("#mfp-total-cal").textContent = `${activeTotals.calories || 0} kcal`;
    const burn = isWeek ? 0 : (data.wearable?.active_calories || 0);
    $("#mfp-net-cal").textContent = `${(activeTotals.calories || 0) - burn} kcal`;
    $("#mfp-goal-cal").textContent = `${profile.daily_calories} kcal`;
    AuraCharts.renderMfpCaloriesChart(activeMeals, mfpPeriod, data.timeline || [], profile.daily_calories);

    // --- 2. MFP NUTRIENTS PANE (Nutrient | Total | Goal | Left) ---
    const minGoals = items.filter((m) => m.kind === "min" && m.key !== "fiber_g");
    const metCount = minGoals.filter((m) => m.pct >= 50).length;
    $("#nutr-adequacy-badge").textContent = `${metCount} / ${minGoals.length} >= 50% RDA`;
    $("#mfp-nutr-subtitle").textContent = isWeek
      ? "7-day daily average across macros, vitamins, minerals & limits."
      : "Tap any row to see which foods contributed. Red negative 'Left' = over daily limit.";

    const excessBox = $("#nutr-excess-detail");
    if (exceeded.length && !isWeek) {
      excessBox.innerHTML = $("#excess-alerts-box").innerHTML;
      excessBox.classList.remove("hidden");
    } else {
      excessBox.classList.add("hidden");
    }

    const macroRows = [
      { key: "protein_g", label: "Protein", unit: "g", category: "macros", target: profile.protein_g, kind: "min", value: activeTotals.protein_g || 0 },
      { key: "carbs_g", label: "Carbohydrates", unit: "g", category: "macros", target: profile.carbs_g, kind: "max", value: activeTotals.carbs_g || 0 },
      { key: "fat_g", label: "Total Fat", unit: "g", category: "macros", target: profile.fat_g, kind: "max", value: activeTotals.fat_g || 0 },
    ];
    const microRows = items.map((m) => ({
      ...m,
      groupTag: m.key === "fiber_g" || m.key === "sugar_g" || m.key === "saturated_fat_g" || m.key === "cholesterol_mg"
        ? "macros"
        : (m.category === "vitamin" ? "vitamins" : "minerals"),
      value: isWeek ? (activeTotals[m.key] ?? 0) : m.value,
    }));
    const allRows = [
      ...macroRows.map((r) => ({ ...r, groupTag: "macros", contributors: [] })),
      ...microRows,
    ].map((r) => {
      const diff = Number((r.target - r.value).toFixed(1));
      const isOver = r.kind === "max" ? r.value > r.target : false;
      const pct = Math.round((r.value / Math.max(0.1, r.target)) * 100);
      return { ...r, diff, isOver, pct };
    });

    const filteredRows = allRows.filter((r) => {
      if (nutrFilter === "all") return true;
      if (nutrFilter === "over") return r.isOver;
      if (nutrFilter === "low") return r.kind === "min" && r.pct < 50;
      return r.groupTag === nutrFilter;
    });

    const renderMfpRow = (r, idx) => {
      const leftText = r.diff < 0 ? `${r.diff} ${r.unit}` : `${r.diff} ${r.unit}`;
      const leftClass = r.isOver ? "mfp-left-over" : (r.kind === "min" && r.pct >= 80 ? "mfp-left-ok" : "muted");
      const fillClass = r.isOver ? "over" : (r.kind === "min" && r.pct < 40 ? "low" : "");
      const sources = (r.contributors || []).map((c) => `${escapeHtml(c.food_name)} (${c.amount} ${r.unit})`).join(", ");
      return `
        <div class="mfp-row-wrap">
          <button type="button" class="mfp-row-btn" data-mfp-expand="${idx}">
            <div class="mfp-row-cols num">
              <strong>${escapeHtml(r.label)}</strong>
              <span>${r.value} ${escapeHtml(r.unit)}</span>
              <span class="muted">${r.target} ${escapeHtml(r.unit)}</span>
              <span class="${leftClass}">${escapeHtml(leftText)}</span>
            </div>
            <div class="progress-track"><div class="micro-fill ${fillClass}" style="width:${Math.min(100, r.pct)}%"></div></div>
          </button>
          <div class="mfp-row-sources hidden" id="mfp-src-${idx}">
            ${sources ? `Top sources today: ${sources}` : "No logged contributors for this nutrient yet."}
          </div>
        </div>`;
    };

    const tableEl = $("#mfp-nutrients-table");
    if (!filteredRows.length) {
      tableEl.innerHTML = `<p class="muted" style="padding:0.8rem;">No nutrients match this filter.</p>`;
    } else if (nutrFilter === "all") {
      const groups = [
        { id: "macros", title: "Macronutrients & Limits" },
        { id: "minerals", title: "Minerals & Stimulants (Caffeine, Sodium)" },
        { id: "vitamins", title: "Vitamins (A, C, D, E, K & B-Complex)" },
      ];
      let cursor = 0;
      tableEl.innerHTML = groups
        .map((g) => {
          const subset = filteredRows.filter((r) => r.groupTag === g.id);
          if (!subset.length) return "";
          const html = subset.map((r) => renderMfpRow(r, cursor++)).join("");
          return `<div class="mfp-section-divider">${g.title}</div>${html}`;
        })
        .join("");
    } else {
      tableEl.innerHTML = filteredRows.map((r, i) => renderMfpRow(r, i)).join("");
    }

    tableEl.querySelectorAll("[data-mfp-expand]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $(`#mfp-src-${btn.dataset.mfpExpand}`)?.classList.toggle("hidden");
      });
    });

    // Smart Indian & Vitamin Boosters
    const boostersEl = $("#nutrition-boosters");
    boostersEl.innerHTML = boosters.length
      ? boosters
          .map(
            (b, i) => `
          <div class="food-result-item">
            <div>
              <strong>${escapeHtml(b.name)}</strong>
              <div class="food-meta">${escapeHtml((b.boosts || []).join(" · "))} · ${b.calories} kcal</div>
            </div>
            <button type="button" class="btn btn-outline btn-xs" data-boost-idx="${i}">+ Add</button>
          </div>`
          )
          .join("")
      : `<p class="muted">Vitamins and minerals are nicely balanced today.</p>`;
    boostersEl.querySelectorAll("[data-boost-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const b = boosters[Number(btn.dataset.boostIdx)];
        openPortionModal({ ...b, source: "booster" });
      });
    });

    // --- 3. MFP MACROS PANE ---
    const cG = activeTotals.carbs_g || 0;
    const fG = activeTotals.fat_g || 0;
    const pG = activeTotals.protein_g || 0;
    const totalMacroKcal = Math.max(1, cG * 4 + fG * 9 + pG * 4);
    const goalTotalKcal = Math.max(1, profile.carbs_g * 4 + profile.fat_g * 9 + profile.protein_g * 4);
    const macroCompare = [
      { label: "Carbohydrates", color: "#f59e0b", grams: cG, actualPct: Math.round(((cG * 4) / totalMacroKcal) * 100), goalPct: Math.round(((profile.carbs_g * 4) / goalTotalKcal) * 100) },
      { label: "Fat", color: "#ec4899", grams: fG, actualPct: Math.round(((fG * 9) / totalMacroKcal) * 100), goalPct: Math.round(((profile.fat_g * 9) / goalTotalKcal) * 100) },
      { label: "Protein", color: "#6366f1", grams: pG, actualPct: Math.round(((pG * 4) / totalMacroKcal) * 100), goalPct: Math.round(((profile.protein_g * 4) / goalTotalKcal) * 100) },
    ];
    $("#mfp-macros-table").innerHTML = macroCompare
      .map(
        (m) => `
      <div class="mfp-row-wrap">
        <div class="mfp-row-btn">
          <div class="mfp-row-cols num">
            <span class="mfp-meal-left"><span class="swatch-dot" style="background:${m.color}"></span><strong>${m.label}</strong></span>
            <span>${m.grams} g</span>
            <strong>${m.actualPct}%</strong>
            <span class="muted">${m.goalPct}%</span>
          </div>
          <div class="progress-track"><div class="micro-fill" style="width:${m.actualPct}%;background:${m.color}"></div></div>
        </div>
      </div>`
      )
      .join("");
    AuraCharts.renderMfpMacrosChart(cG, fG, pG);
  }

  function updateSmartCoach(data) {
    const banner = $("#smart-coach-banner");
    const proteinLeft = Math.max(0, Math.round(data.profile.protein_g - data.totals.protein_g));
    const waterLeft = Math.max(0, data.profile.water_ml_target - (data.metrics.water_ml || 0));
    const exceeded = data.exceeded_limits || [];
    if (exceeded.length) {
      const names = exceeded.map((e) => `${e.label} (+${e.excess} ${e.unit})`).join(", ");
      $("#coach-title").textContent = "Daily Limit Alert + Hydration Check-in";
      $("#coach-message").textContent = `Consumed above daily limit: ${names}.`;
      banner.classList.remove("hidden");
    } else if (proteinLeft > 15 || waterLeft > 400) {
      $("#coach-title").textContent = "Smart Hydration & Protein Check-in";
      const parts = [];
      if (proteinLeft > 15) parts.push(`${proteinLeft}g protein remaining`);
      if (waterLeft > 400) parts.push(`${waterLeft} ml water left`);
      $("#coach-message").textContent = `${parts.join(" · ")} — try Greek Yogurt, Whey Shake, or +500ml water.`;
      banner.classList.remove("hidden");
    } else {
      $("#coach-title").textContent = "Smart Hydration & Protein Check-in";
      $("#coach-message").textContent = "Protein, micronutrients & hydration are on track today!";
      banner.classList.remove("hidden");
    }
    const remEnabled = localStorage.getItem("aurafit_reminders") === "1";
    $("#enable-reminders-btn").textContent = remEnabled ? "Reminders On" : "Enable Reminders";
  }

  async function loadLanInfo() {
    try {
      const info = await api("/api/network-info");
      $("#lan-url-text").textContent = info.lan_url;
    } catch {}
  }

  function setMacro(key, val, goal) {
    $(`#macro-${key}-val`).textContent = Math.round(val);
    $(`#macro-${key}-goal`).textContent = goal;
    const pct = Math.min(100, Math.round((val / Math.max(1, goal)) * 100));
    $(`#macro-${key}-bar`).style.width = `${pct}%`;
  }

  function renderMealGroups(foods) {
    $("#meal-count-label").textContent = `${foods.length} items`;
    const slots = ["breakfast", "lunch", "dinner", "snack"];
    const slotLabels = { breakfast: "Breakfast", lunch: "Lunch", dinner: "Dinner", snack: "Snacks" };
    const container = $("#meal-groups-container");

    container.innerHTML = slots
      .map((slot) => {
        const items = foods.filter((f) => f.meal_type === slot);
        const subTotal = items.reduce((a, b) => a + b.calories, 0);
        return `
          <div class="meal-slot-card">
            <div class="meal-slot-head">
              <div>
                <span class="meal-slot-title">${slotLabels[slot] || slot}</span>
                <span class="muted num" style="margin-left:0.4rem;">${subTotal} kcal</span>
              </div>
              <div class="btn-group">
                ${items.length ? `<button type="button" class="btn btn-ghost btn-xs" data-save-meal="${slot}" title="Save entire ${slot} as 1-tap preset">Save Meal</button>` : ""}
                <button type="button" class="btn btn-outline btn-xs" data-quick-meal="${slot}">+ Add</button>
              </div>
            </div>
            ${items.length ? `
            <div class="stack-sm">
              ${items
                .map(
                  (item) => `
                <div class="meal-entry">
                  <div>
                    <strong>${escapeHtml(item.food_name)}</strong>
                    <div class="food-meta num">${escapeHtml(item.serving)} · ${item.calories} kcal · P ${item.protein_g}g · C ${item.carbs_g}g · F ${item.fat_g}g</div>
                  </div>
                  <div class="btn-group">
                    <button class="btn btn-ghost btn-xs" data-edit-id="${item.id}" title="Adjust weight/amount">✎</button>
                    <button class="btn btn-ghost btn-xs" data-fav-id="${item.id}" title="Toggle favorite">${item.is_favorite ? "★" : "☆"}</button>
                    <button class="btn btn-ghost btn-xs" data-del-id="${item.id}" title="Remove">✕</button>
                  </div>
                </div>`
                )
                .join("")}
            </div>` : `<div class="muted" style="font-size:0.78rem;">No ${slotLabels[slot].toLowerCase()} logged yet</div>`}
          </div>`;
      })
      .join("");

    container.querySelectorAll("[data-quick-meal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const slot = btn.dataset.quickMeal;
        if ($("#meal-type-select")) $("#meal-type-select").value = slot;
        const inp = $("#food-search-input");
        if (inp) {
          inp.scrollIntoView({ behavior: "smooth", block: "center" });
          inp.focus();
        }
        showToast(`Ready to add to ${slotLabels[slot] || slot}`);
      });
    });
    container.querySelectorAll("[data-save-meal]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const slot = btn.dataset.saveMeal;
        const name = prompt(`Name this ${slot} preset:`, `My ${slot.charAt(0).toUpperCase() + slot.slice(1)}`);
        if (!name) return;
        await api("/api/meals/save-preset", {
          method: "POST",
          body: JSON.stringify({ log_date: state.selectedDate, meal_type: slot, preset_name: name }),
        });
        showToast(`Saved meal preset: ${name}`);
        loadRecipes();
      });
    });
    container.querySelectorAll("[data-edit-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = foods.find((f) => f.id === Number(btn.dataset.editId));
        if (item) openPortionModal({ ...item, name: item.food_name }, item);
      });
    });
    container.querySelectorAll("[data-del-id]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/food-logs/${btn.dataset.delId}`, { method: "DELETE" });
        loadDashboard();
      });
    });
    container.querySelectorAll("[data-fav-id]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/food-logs/${btn.dataset.favId}/favorite`, { method: "POST" });
        loadDashboard();
      });
    });
  }

  function renderHeatmap(cells) {
    const grid = $("#heatmap-grid");
    grid.innerHTML = cells
      .map((c) => {
        const dayNum = c.date.slice(8);
        return `<div class="hm-cell l${c.level}" title="${c.date}: ${c.calories} kcal, ${c.steps} steps">${dayNum}</div>`;
      })
      .join("");
  }

  // -------------------------
  // Food Search & Logging
  // -------------------------

  let selectedRegion = "all";
  let foodSearchDebounce = null;
  let foodSearchCtrl = null;

  function renderFoodSearchList(wrap, results) {
    if (!results.length) {
      wrap.innerHTML = `<p class="muted">No matches found. Try broader words (e.g. "aloo", "paneer", "dal") or "+ Add Custom Food".</p>`;
      return;
    }
    wrap.innerHTML = results
      .map(
        (item, idx) => `
      <div class="food-result-item">
        <div>
          <strong>${escapeHtml(item.name || item.food_name)}</strong>
          <div class="food-meta num">${escapeHtml(item.serving)} · ${item.calories} kcal · P ${item.protein_g}g · C ${item.carbs_g}g · F ${item.fat_g}g${item.caffeine_mg ? ` · Caf ${item.caffeine_mg}mg` : ""}${item.vitamin_c_mg ? ` · VitC ${item.vitamin_c_mg}mg` : ""} · <em>${escapeHtml(item.source === "usda_fdc" ? "USDA Live" : item.source === "openfoodfacts_in" ? "OpenFoodFacts IN" : item.source === "openfoodfacts" ? "OpenFoodFacts" : (item.source || "curated"))}</em></div>
        </div>
        <button type="button" class="btn btn-outline btn-xs" data-add-idx="${idx}">+ Add</button>
      </div>`
      )
      .join("");
    wrap.querySelectorAll("[data-add-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = results[Number(btn.dataset.addIdx)];
        openPortionModal(item);
      });
    });
  }

  async function loadSearchFoods(query) {
    const wrap = $("#food-search-results");
    if (foodSearchCtrl) {
      try { foodSearchCtrl.abort(); } catch {}
    }
    foodSearchCtrl = new AbortController();
    const signal = foodSearchCtrl.signal;

    const cuisine = $("#food-cuisine-filter")?.value || "indian";
    const group = $("#food-group-filter")?.value || "all";
    const sort = $("#food-sort-select")?.value || "indian_first";
    try {
      const remKcal = state.dashboard
        ? Math.max(100, state.dashboard.profile.daily_calories + (state.dashboard.wearable?.active_calories || 0) - state.dashboard.totals.calories)
        : 500;
      const baseParams = {
        q: query,
        cuisine,
        region: selectedRegion,
        food_group: group,
        sort,
        provider: "in",
        remaining_kcal: String(remKcal),
      };

      // Stage 1: Instant local + Hinglish/fuzzy search (no network lag)
      const fastParams = new URLSearchParams({ ...baseParams, online: "0" });
      const fastRes = await api(`/api/foods/search?${fastParams.toString()}`, { signal });
      const fastList = Array.isArray(fastRes?.results) ? fastRes.results : [];
      if (fastList.length || !query || query.length < 2) {
        renderFoodSearchList(wrap, fastList);
      } else {
        wrap.innerHTML = `<p class="muted">Searching live database for "${escapeHtml(query)}"...</p>`;
      }

      // Stage 2: Enrich silently with live Open Food Facts results when query >= 2 chars
      if (query && query.length >= 2) {
        const liveParams = new URLSearchParams({ ...baseParams, online: "1" });
        const liveRes = await api(`/api/foods/search?${liveParams.toString()}`, { signal });
        const liveList = Array.isArray(liveRes?.results) ? liveRes.results : [];
        if (liveList.length >= fastList.length) {
          renderFoodSearchList(wrap, liveList);
        }
      }
    } catch (err) {
      if (err.name === "AbortError") return;
      wrap.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
    }
  }

  // -------------------------
  // Professional Portion & Weight/Volume Scaling Engine
  // -------------------------

  const MICRO_KEYS = [
    "vitamin_a_mcg", "vitamin_c_mg", "vitamin_d_mcg", "vitamin_e_mg", "vitamin_k_mcg",
    "vitamin_b1_mg", "vitamin_b2_mg", "vitamin_b3_mg", "vitamin_b6_mg", "vitamin_b9_mcg",
    "vitamin_b12_mcg", "iron_mg", "calcium_mg", "magnesium_mg", "zinc_mg", "potassium_mg",
    "phosphorus_mg", "selenium_mcg", "sodium_mg", "sugar_g", "caffeine_mg", "cholesterol_mg",
    "saturated_fat_g"
  ];

  let portionState = null;

  function parseFoodBaseUnit(item) {
    const srv = String(item.serving || "").toLowerCase();
    const hintName = `${srv} ${item.name || ""} ${item.food_name || ""} ${item.package_serving || ""}`.toLowerCase();
    const looksLiquid = /(?:\d\s*(?:ml|ltr|ltrs|litre|litres|liter|liters|l\b)|\b(?:ml|ltr|litre|liter|milk|amul\s+gold|amul\s+taaza|amul\s+shakti|toned|full\s+cream|doodh|lassi|chaas|buttermilk|juice|drink|coffee|chai|tea|soda|water|oil|ghee)\b)/.test(hintName);

    if (item.base_amount && item.base_unit) {
      return { baseAmount: Number(item.base_amount), baseUnit: item.base_unit, looksLiquid };
    }
    const mlMatch = srv.match(/(\d+(?:\.\d+)?)\s*ml\b/);
    if (mlMatch) return { baseAmount: Number(mlMatch[1]), baseUnit: "ml", looksLiquid: true };
    const lMatch = srv.match(/(\d+(?:\.\d+)?)\s*(?:ltrs?|litres?|liters?|l)\b/);
    if (lMatch) return { baseAmount: Number(lMatch[1]) * 1000, baseUnit: "ml", looksLiquid: true };
    const gMatch = srv.match(/(\d+(?:\.\d+)?)\s*g\b/);
    if (gMatch) {
      return {
        baseAmount: Number(gMatch[1]),
        baseUnit: looksLiquid ? "ml" : "g",
        looksLiquid,
      };
    }
    return { baseAmount: 1, baseUnit: "serving", looksLiquid };
  }

  function buildUnitOptions(item, base) {
    const srvLabel = item.serving || "1 serving";
    if (base.baseUnit === "ml" || base.looksLiquid) {
      const denom = base.baseUnit === "serving" ? 250 : base.baseAmount;
      return [
        { id: "ml", label: "ml (Millilitres)", unitText: "ml", factorPerUnit: 1 / denom, defaultAmt: denom === 100 ? 200 : denom, presets: [100, 150, 200, 250, 350, 500] },
        { id: "litre", label: "Litre (L / 1000 ml)", unitText: "L", factorPerUnit: 1000 / denom, defaultAmt: 0.25, presets: [0.2, 0.25, 0.5, 1, 1.5] },
        { id: "cup", label: "Glass / Cup (250 ml)", unitText: "glass", factorPerUnit: 250 / denom, defaultAmt: 1, presets: [0.5, 1, 1.5, 2] },
        { id: "g", label: "g (Grams)", unitText: "g", factorPerUnit: 1 / denom, defaultAmt: denom, presets: [50, 100, 150, 200, 250] },
        { id: "serving", label: `Serving (${srvLabel})`, unitText: "serving", factorPerUnit: 1, defaultAmt: 1, presets: [0.5, 1, 1.5, 2] },
      ];
    }
    if (base.baseUnit === "g") {
      return [
        { id: "g", label: "g (Grams)", unitText: "g", factorPerUnit: 1 / base.baseAmount, defaultAmt: base.baseAmount, presets: [15, 30, 50, 100, 150, 200] },
        { id: "kg", label: "kg (Kilograms / 1000 g)", unitText: "kg", factorPerUnit: 1000 / base.baseAmount, defaultAmt: 0.25, presets: [0.1, 0.25, 0.5, 1] },
        { id: "tbsp", label: "tbsp (15 g)", unitText: "tbsp", factorPerUnit: 15 / base.baseAmount, defaultAmt: 1, presets: [1, 2, 3, 4] },
        { id: "serving", label: `Serving (${srvLabel})`, unitText: "serving", factorPerUnit: 1, defaultAmt: 1, presets: [0.5, 1, 1.5, 2] },
      ];
    }
    return [
      { id: "serving", label: `Serving (${srvLabel})`, unitText: "serving", factorPerUnit: 1, defaultAmt: 1, presets: [0.5, 1, 1.5, 2, 3] },
    ];
  }

  function scaleFoodItem(item, scale, customServing) {
    const out = {
      ...item,
      food_name: item.food_name || item.name,
      serving: customServing,
      calories: Math.max(0, Math.round(Number(item.calories || 0) * scale)),
      protein_g: Number((Number(item.protein_g || 0) * scale).toFixed(1)),
      carbs_g: Number((Number(item.carbs_g || 0) * scale).toFixed(1)),
      fat_g: Number((Number(item.fat_g || 0) * scale).toFixed(1)),
      fiber_g: Number((Number(item.fiber_g || 0) * scale).toFixed(1)),
    };
    for (const k of MICRO_KEYS) {
      out[k] = Number((Number(item[k] || 0) * scale).toFixed(1));
    }
    return out;
  }

  function openPortionModal(item, existingLog = null) {
    const base = parseFoodBaseUnit(item);
    const units = buildUnitOptions(item, base);
    portionState = { item, existingLog, base, units };

    $("#portion-title").textContent = item.food_name || item.name || "Adjust Portion";
    const pkgNote = item.package_serving ? ` · Pack: ${item.package_serving}` : "";
    $("#portion-subtitle").textContent = `Reference: ${item.serving || "1 serving"} (${item.calories} kcal)${pkgNote}`;
    $("#portion-meal-select").value = existingLog?.meal_type || item.meal_type || $("#meal-type-select").value;

    const unitSel = $("#portion-unit-select");
    unitSel.innerHTML = units.map((u) => `<option value="${u.id}">${escapeHtml(u.label)}</option>`).join("");
    unitSel.value = units[0].id;
    $("#portion-amount-input").value = existingLog ? (base.baseUnit === "serving" ? 1 : base.baseAmount) : units[0].defaultAmt;

    renderPortionModalLive();
    $("#portion-modal").classList.remove("hidden");
    setTimeout(() => $("#portion-amount-input")?.focus(), 40);
  }

  function closePortionModal() {
    $("#portion-modal").classList.add("hidden");
    portionState = null;
  }

  function renderPortionModalLive() {
    if (!portionState) return;
    const { item, existingLog, units } = portionState;
    const selectedUnit = units.find((u) => u.id === $("#portion-unit-select").value) || units[0];
    const amt = Math.max(0.05, Number($("#portion-amount-input").value || selectedUnit.defaultAmt));
    const scale = amt * selectedUnit.factorPerUnit;
    const srvLabel = selectedUnit.id === "serving"
      ? (amt === 1 ? (item.serving || "1 serving") : `${amt} × ${item.serving || "serving"}`)
      : `${amt} ${selectedUnit.unitText}`;

    const scaled = scaleFoodItem(item, scale, srvLabel);
    portionState.currentScale = scale;
    portionState.currentScaled = scaled;

    // Presets
    const presetsEl = $("#portion-presets");
    presetsEl.innerHTML = selectedUnit.presets
      .map((v) => `<button type="button" class="fav-chip" data-preset-val="${v}">${v} ${escapeHtml(selectedUnit.unitText)}</button>`)
      .join("");
    presetsEl.querySelectorAll("[data-preset-val]").forEach((b) => {
      b.addEventListener("click", () => {
        $("#portion-amount-input").value = b.dataset.presetVal;
        renderPortionModalLive();
      });
    });

    // Limit warning preview
    const totals = state.dashboard?.totals || {};
    const warnEl = $("#portion-warning");
    const warns = [];
    const baseSubCaf = existingLog ? (existingLog.caffeine_mg || 0) : 0;
    const baseSubSod = existingLog ? (existingLog.sodium_mg || 0) : 0;
    const baseSubSug = existingLog ? (existingLog.sugar_g || 0) : 0;
    if ((totals.caffeine_mg || 0) - baseSubCaf + scaled.caffeine_mg > 400) {
      warns.push(`Caffeine will exceed 400mg limit`);
    }
    if ((totals.sodium_mg || 0) - baseSubSod + scaled.sodium_mg > 2300) {
      warns.push(`Sodium will exceed 2,300mg limit`);
    }
    if ((totals.sugar_g || 0) - baseSubSug + scaled.sugar_g > 36) {
      warns.push(`Sugar will exceed 36g daily limit`);
    }
    if (warns.length) {
      warnEl.textContent = `Limit Warning: ${warns.join(" · ")}`;
      warnEl.classList.remove("hidden");
    } else {
      warnEl.classList.add("hidden");
    }

    $("#portion-preview-grid").innerHTML = `
      <div class="nutr-mini-stat"><strong>${scaled.calories}</strong> kcal</div>
      <div class="nutr-mini-stat">Protein <strong>${scaled.protein_g}g</strong></div>
      <div class="nutr-mini-stat">Carbs <strong>${scaled.carbs_g}g</strong></div>
      <div class="nutr-mini-stat">Fat <strong>${scaled.fat_g}g</strong></div>
      <div class="nutr-mini-stat">Fiber <strong>${scaled.fiber_g}g</strong></div>
      <div class="nutr-mini-stat">Sugar <strong>${scaled.sugar_g}g</strong></div>
      <div class="nutr-mini-stat">Sodium <strong>${scaled.sodium_mg}mg</strong></div>
      <div class="nutr-mini-stat">Calcium <strong>${scaled.calcium_mg}mg</strong></div>
      <div class="nutr-mini-stat">Iron <strong>${scaled.iron_mg}mg</strong></div>
      <div class="nutr-mini-stat">Caffeine <strong>${scaled.caffeine_mg}mg</strong></div>
      <div class="nutr-mini-stat">Vit C <strong>${scaled.vitamin_c_mg}mg</strong></div>
      <div class="nutr-mini-stat">Vit D <strong>${scaled.vitamin_d_mcg}mcg</strong></div>
    `;

    const mealLabel = $("#portion-meal-select").value;
    $("#portion-confirm-btn").textContent = existingLog
      ? `Update (${srvLabel})`
      : `Add ${srvLabel} to ${mealLabel.charAt(0).toUpperCase() + mealLabel.slice(1)}`;
  }

  async function confirmPortionModal() {
    if (!portionState || !portionState.currentScaled) return;
    const { existingLog, currentScale, currentScaled } = portionState;
    const meal_type = $("#portion-meal-select").value;
    if (existingLog) {
      await api(`/api/food-logs/${existingLog.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          scale: currentScale,
          serving: currentScaled.serving,
          meal_type,
        }),
      });
      showToast(`Updated ${currentScaled.food_name} (${currentScaled.serving})`);
      closePortionModal();
      loadDashboard();
      return;
    }
    await quickLogFood({
      ...currentScaled,
      meal_type,
      source: currentScaled.source || "search",
    });
    closePortionModal();
  }

  async function quickLogFood(payload) {
    await api("/api/food-logs", {
      method: "POST",
      body: JSON.stringify({
        ...payload,
        log_date: state.selectedDate,
        meal_type: payload.meal_type || $("#meal-type-select").value,
      }),
    });
    showToast(`Added ${payload.food_name}`);
    loadDashboard();
  }

  async function lookupBarcode() {
    const code = $("#food-search-input").value.trim() || prompt("Enter product barcode (e.g. 8901001 or EAN-13):");
    if (!code) return;
    try {
      const res = await api(`/api/foods/barcode/${encodeURIComponent(code)}`);
      const f = res.food;
      await quickLogFood({
        ...f,
        food_name: f.name,
        source: f.source || "barcode",
      });
    } catch (err) {
      showToast(err.message);
    }
  }

  // -------------------------
  // Camera Barcode Scanner (Nutrition Studio + Today Quick Modal) & AI Meal Photo
  // -------------------------

  let camStream = null;
  let camScanTimer = null;
  let nutrFacingMode = "environment";
  let nutrTorchOn = false;
  let zxingReader = null;

  function stopBarcodeScanner() {
    stopNutrScanner();
    $("#barcode-cam-panel")?.classList.add("hidden");
  }

  function stopNutrScanner() {
    clearInterval(camScanTimer);
    if (zxingReader) {
      try { zxingReader.reset(); } catch {}
    }
    if (camStream) {
      camStream.getTracks().forEach((t) => t.stop());
      camStream = null;
    }
    nutrTorchOn = false;
    $("#nutr-cam-toggle-btn").textContent = "Start Camera";
    $("#nutr-cam-switch-btn").classList.add("hidden");
    $("#nutr-torch-btn").classList.add("hidden");
  }

  function loadZxingLibrary() {
    if (typeof ZXing !== "undefined" && ZXing.BrowserMultiFormatReader) {
      return Promise.resolve(true);
    }
    return new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = location.protocol === "file:" ? "./static/vendor/zxing.min.js" : "/static/vendor/zxing.min.js";
      s.async = true;
      s.onload = () => resolve(true);
      s.onerror = () => resolve(false);
      document.head.appendChild(s);
    });
  }

  async function startNutrScanner() {
    if (camStream) {
      stopNutrScanner();
      $("#nutr-cam-status").textContent = "Camera stopped.";
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      $("#nutr-cam-status").textContent = "Camera unavailable in this browser — use Lookup or Scan Image below.";
      return;
    }
    const video = $("#nutr-barcode-video");
    const statusEl = $("#nutr-cam-status");
    try {
      camStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: nutrFacingMode, width: { ideal: 1280 }, height: { ideal: 720 } },
      });
      video.srcObject = camStream;
      await video.play().catch(() => {});
      $("#nutr-cam-toggle-btn").textContent = "Stop Camera";
      $("#nutr-cam-switch-btn").classList.remove("hidden");
      const track = camStream.getVideoTracks()[0];
      if (track?.getCapabilities?.()?.torch) {
        $("#nutr-torch-btn").classList.remove("hidden");
      }
    } catch (err) {
      statusEl.textContent = `Camera blocked or missing: ${err.message}. Use Scan Image or enter a barcode below.`;
      return;
    }

    if ("BarcodeDetector" in window) {
      const detector = new BarcodeDetector({ formats: ["ean_13", "ean_8", "upc_a", "upc_e", "code_128"] });
      statusEl.textContent = "Live scanning (Native BarcodeDetector)... point at barcode.";
      camScanTimer = setInterval(async () => {
        if (!camStream || video.readyState < 2) return;
        try {
          const codes = await detector.detect(video);
          if (codes.length && codes[0].rawValue) {
            handleDecodedBarcode(codes[0].rawValue);
          }
        } catch {}
      }, 400);
    } else {
      await loadZxingLibrary();
      if (typeof ZXing !== "undefined" && ZXing.BrowserMultiFormatReader) {
        statusEl.textContent = "Live scanning (ZXing Engine)... hold barcode steady.";
        zxingReader = new ZXing.BrowserMultiFormatReader();
        zxingReader.decodeFromVideoElement(video, (result) => {
          if (result && result.text) {
            handleDecodedBarcode(result.text);
          }
        });
      } else {
        statusEl.textContent = "Camera preview active. Enter barcode manually or upload a barcode image.";
      }
    }
  }

  function handleDecodedBarcode(code) {
    stopNutrScanner();
    $("#nutr-barcode-input").value = code;
    $("#nutr-cam-status").textContent = `Decoded barcode: ${code}`;
    showToast(`Scanned barcode: ${code}`);
    previewScannedBarcode(code);
  }

  async function previewScannedBarcode(codeInput) {
    const code = (codeInput || $("#nutr-barcode-input").value).trim();
    if (!code) return showToast("Enter or scan a barcode first");
    const card = $("#barcode-preview-card");
    card.classList.remove("hidden");
    card.innerHTML = `<p class="muted">Looking up nutrition facts for barcode ${escapeHtml(code)}...</p>`;
    try {
      const res = await api(`/api/foods/barcode/${encodeURIComponent(code)}`);
      const f = res.food;
      const totals = state.dashboard?.totals || {};
      const warnings = [];
      if ((totals.caffeine_mg || 0) + (f.caffeine_mg || 0) > 400) {
        warnings.push(`Exceeds 400mg daily Caffeine limit (+${Math.round((totals.caffeine_mg || 0) + (f.caffeine_mg || 0) - 400)}mg)`);
      }
      if ((totals.sodium_mg || 0) + (f.sodium_mg || 0) > 2300) {
        warnings.push(`Exceeds 2,300mg daily Sodium limit`);
      }
      if ((totals.sugar_g || 0) + (f.sugar_g || 0) > 36) {
        warnings.push(`Pushes Sugar above daily 36g limit`);
      }

      card.innerHTML = `
        <div class="card-head">
          <div>
            <strong>${escapeHtml(f.name)}</strong>
            <div class="muted">${escapeHtml(f.serving)} · Barcode ${escapeHtml(f.barcode || code)}</div>
          </div>
          <button type="button" id="log-scanned-food-btn" class="btn btn-primary btn-sm">+ Log Food</button>
        </div>
        ${warnings.length ? `<div class="excess-alerts-box"><strong>Limit Warning:</strong> ${escapeHtml(warnings.join(" · "))}</div>` : ""}
        <div class="nutr-preview-grid num">
          <div class="nutr-mini-stat"><strong>${f.calories}</strong> kcal</div>
          <div class="nutr-mini-stat">Protein <strong>${f.protein_g}g</strong></div>
          <div class="nutr-mini-stat">Carbs <strong>${f.carbs_g}g</strong></div>
          <div class="nutr-mini-stat">Fat <strong>${f.fat_g}g</strong></div>
          <div class="nutr-mini-stat">Vit C <strong>${f.vitamin_c_mg || 0}mg</strong></div>
          <div class="nutr-mini-stat">Vit D <strong>${f.vitamin_d_mcg || 0}mcg</strong></div>
          <div class="nutr-mini-stat">Iron <strong>${f.iron_mg || 0}mg</strong></div>
          <div class="nutr-mini-stat">Calcium <strong>${f.calcium_mg || 0}mg</strong></div>
          <div class="nutr-mini-stat">Caffeine <strong>${f.caffeine_mg || 0}mg</strong></div>
          <div class="nutr-mini-stat">Sodium <strong>${f.sodium_mg || 0}mg</strong></div>
          <div class="nutr-mini-stat">Sugar <strong>${f.sugar_g || 0}g</strong></div>
          <div class="nutr-mini-stat">Fiber <strong>${f.fiber_g || 0}g</strong></div>
        </div>
      `;
      $("#log-scanned-food-btn").addEventListener("click", () => {
        openPortionModal({
          ...f,
          meal_type: $("#nutr-meal-select").value,
          source: f.source || "barcode",
        });
      });
    } catch (err) {
      card.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
    }
  }

  async function scanBarcodeImageFile(file) {
    if (!file) return;
    const statusEl = $("#nutr-cam-status");
    const url = URL.createObjectURL(file);
    try {
      if ("BarcodeDetector" in window) {
        const img = new Image();
        img.src = url;
        await img.decode();
        const detector = new BarcodeDetector({ formats: ["ean_13", "ean_8", "upc_a", "upc_e", "code_128"] });
        const codes = await detector.detect(img);
        if (codes.length && codes[0].rawValue) {
          handleDecodedBarcode(codes[0].rawValue);
          return;
        }
      }
      await loadZxingLibrary();
      if (typeof ZXing !== "undefined" && ZXing.BrowserMultiFormatReader) {
        const reader = new ZXing.BrowserMultiFormatReader();
        const res = await reader.decodeFromImageUrl(url);
        if (res?.text) {
          handleDecodedBarcode(res.text);
          return;
        }
      }
      statusEl.textContent = "Could not detect a barcode in that image — try a clearer photo or enter digits manually.";
    } catch {
      statusEl.textContent = "No barcode found in image — try closer lighting or type the barcode.";
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  async function openBarcodeScanner() {
    switchView("today");
    $("#barcode-cam-panel")?.classList.remove("hidden");
    startNutrScanner();
  }

  function compressImageFile(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = reject;
      reader.onload = () => {
        const img = new Image();
        img.onerror = reject;
        img.onload = () => {
          const maxDim = 720;
          const scale = Math.min(1, maxDim / Math.max(img.width, img.height));
          const canvas = document.createElement("canvas");
          canvas.width = Math.round(img.width * scale);
          canvas.height = Math.round(img.height * scale);
          canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
          resolve(canvas.toDataURL("image/jpeg", 0.78));
        };
        img.src = reader.result;
      };
      reader.readAsDataURL(file);
    });
  }

  let stagedPhotoDataUrl = "";

  async function analyzeMealPhoto() {
    const hint = $("#meal-photo-hint").value.trim();
    if (!stagedPhotoDataUrl && !hint) {
      return showToast("Select a meal photo or type a quick description first");
    }
    const btn = $("#analyze-photo-btn");
    btn.disabled = true;
    btn.textContent = "Estimating...";
    try {
      const res = await api("/api/ai/meal-photo", {
        method: "POST",
        body: JSON.stringify({ image_data_url: stagedPhotoDataUrl, hint }),
      });
      const wrap = $("#meal-photo-results");
      wrap.innerHTML =
        (res.note ? `<p class="muted">${escapeHtml(res.note)}</p>` : "") +
        res.items
          .map(
            (item, idx) => `
          <div class="food-result-item">
            <div>
              <strong>${escapeHtml(item.food_name)}</strong>
              <div class="food-meta num">${escapeHtml(item.serving)} · ${item.calories} kcal · P ${item.protein_g}g · C ${item.carbs_g}g · F ${item.fat_g}g</div>
            </div>
            <button type="button" class="btn btn-primary btn-xs" data-photo-add="${idx}">+ Log</button>
          </div>`
          )
          .join("");
      wrap.querySelectorAll("[data-photo-add]").forEach((b) => {
        b.addEventListener("click", () => {
          const item = res.items[Number(b.dataset.photoAdd)];
          openPortionModal({ ...item, name: item.food_name, source: "photo_ai" });
        });
      });
    } catch (err) {
      showToast(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Estimate Macros";
    }
  }

  // -------------------------
  // Weekly Grocery Plan & Reminders
  // -------------------------

  async function generateGroceryPlan() {
    const btn = $("#generate-grocery-btn");
    btn.disabled = true;
    btn.textContent = "Building Plan...";
    try {
      const res = await api("/api/ai/grocery-plan", {
        method: "POST",
        body: JSON.stringify({ diet_pref: $("#grocery-diet-select").value }),
      });
      const p = res.plan;
      $("#grocery-output").innerHTML = `
        <div class="card-head">
          <div>
            <strong>${escapeHtml(p.plan_title)}</strong>
            <div class="muted num">${escapeHtml(p.daily_targets_summary || "")} · ${escapeHtml(res.model_used)}</div>
          </div>
        </div>
        ${res.note ? `<p class="muted">${escapeHtml(res.note)}</p>` : ""}
        <div class="grocery-grid">
          ${(p.categories || [])
            .map(
              (cat) => `
            <div class="insight-box">
              <h4>${escapeHtml(cat.name)}</h4>
              <div class="stack-sm">
                ${(cat.items || [])
                  .map((it) => `<label class="grocery-check"><input type="checkbox" /> <span>${escapeHtml(it)}</span></label>`)
                  .join("")}
              </div>
            </div>`
            )
            .join("")}
        </div>
        <div class="insight-box">
          <h4>Quick Weekly Meal Prep Ideas</h4>
          <ul class="action-list">
            ${(p.meal_prep_ideas || []).map((idea) => `<li>${escapeHtml(idea)}</li>`).join("")}
          </ul>
        </div>
      `;
    } catch (err) {
      showToast(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Generate Grocery Plan";
    }
  }

  function triggerCoachNotification(forceTest = false) {
    if (!("Notification" in window)) {
      if (forceTest) showToast("Browser notifications not supported — in-app coach banner is active.");
      return;
    }
    if (Notification.permission !== "granted") return;
    if (!forceTest && localStorage.getItem("aurafit_reminders") !== "1") return;
    const msg = $("#coach-message").textContent || "Time for a quick hydration & protein check-in!";
    new Notification("AuraFit Reminder", { body: msg, icon: "/static/icons/icon.svg" });
  }

  // -------------------------
  // Smartwatch BLE + Sync
  // -------------------------

  async function pairBleHeartRateWatch() {
    if (!navigator.bluetooth) {
      showToast("Web Bluetooth requires Chrome/Edge on HTTPS or localhost. Using Simulate Sync works anywhere!");
      return;
    }
    try {
      const device = await navigator.bluetooth.requestDevice({
        filters: [{ services: ["heart_rate"] }],
      });
      const server = await device.gatt.connect();
      const service = await server.getPrimaryService("heart_rate");
      const char = await service.getCharacteristic("heart_rate_measurement");
      await char.startNotifications();
      showToast(`Connected to ${device.name || "BLE Heart Rate Watch"}`);

      char.addEventListener("characteristicvaluechanged", async (event) => {
        const value = event.target.value;
        const flags = value.getUint8(0);
        const hr = flags & 0x01 ? value.getUint16(1, true) : value.getUint8(1);
        const cur = state.dashboard?.wearable || {};
        await api("/api/wearable", {
          method: "PUT",
          body: JSON.stringify({
            log_date: state.selectedDate,
            steps: cur.steps || 0,
            active_calories: cur.active_calories || 0,
            avg_hr: hr,
            resting_hr: cur.resting_hr || 58,
            sleep_hours: cur.sleep_hours || 7.2,
            workout_minutes: cur.workout_minutes || 0,
            workout_type: cur.workout_type || "Live BLE",
            device_name: `${device.name || "BLE Watch"} (Live)`,
          }),
        });
        loadDashboard(true);
      });
    } catch (err) {
      showToast(`BLE pairing cancelled or unavailable: ${err.message}`);
    }
  }

  async function simulateWatchSync() {
    await api("/api/wearable/simulate", {
      method: "POST",
      body: JSON.stringify({ log_date: state.selectedDate }),
    });
    showToast("Smartwatch telemetry synced");
    loadDashboard();
  }

  // -------------------------
  // OpenRouter AI Reports
  // -------------------------

  async function generateReport() {
    const btn = $("#generate-report-btn");
    btn.disabled = true;
    btn.textContent = "Analyzing...";
    try {
      const res = await api("/api/ai/report", {
        method: "POST",
        body: JSON.stringify({ period_days: Number($("#report-days-select").value) }),
      });
      if (res.note) {
        $("#report-notice").textContent = res.note;
        $("#report-notice").classList.remove("hidden");
      } else {
        $("#report-notice").classList.add("hidden");
      }
      renderReportCard(res);
      loadReportHistory();
      showToast("AI Report generated");
    } catch (err) {
      showToast(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Generate AI Report";
    }
  }

  function renderReportCard(entry) {
    const r = entry.report;
    const actions = (r.action_items || [])
      .map((a) => `<li>${escapeHtml(a)}</li>`)
      .join("");
    $("#report-output").innerHTML = `
      <article class="card report-score-card">
        <span class="eyebrow">Wellness Score</span>
        <div class="score-circle num">${r.wellness_score ?? "--"}</div>
        <h3>${escapeHtml(r.headline || "Nutrition & Activity Summary")}</h3>
        <span class="badge-pill">${escapeHtml(entry.model_used)}</span>
        <span class="muted">${entry.period_days}-day analysis</span>
      </article>

      <article class="card">
        <div>
          <h3>Executive Summary</h3>
          <p class="muted" style="margin-top:0.4rem;">${escapeHtml(r.summary || "")}</p>
        </div>

        <div class="report-detail-grid">
          <div class="insight-box">
            <h4>Calorie &amp; Macro Balance</h4>
            <p>${escapeHtml(r.macro_analysis?.calorie_balance || "")}</p>
            <p style="margin-top:0.35rem;">${escapeHtml(r.macro_analysis?.protein_status || "")}</p>
          </div>
          <div class="insight-box">
            <h4>Smartwatch &amp; Recovery</h4>
            <p>${escapeHtml(r.wearable_insights?.activity || "")}</p>
            <p style="margin-top:0.35rem;">${escapeHtml(r.wearable_insights?.recovery || "")}</p>
          </div>
        </div>

        <div class="insight-box">
          <h4>Micronutrients &amp; Over-Limit Watch</h4>
          <p><strong>Over Limit:</strong> ${escapeHtml((r.micronutrient_alerts?.over_limit || ["None"]).join(" "))}</p>
          <p style="margin-top:0.35rem;"><strong>Low / Gaps:</strong> ${escapeHtml((r.micronutrient_alerts?.low_nutrients || ["None"]).join(", "))}</p>
        </div>

        <div class="insight-box">
          <h4>Action Plan</h4>
          <ul class="action-list">${actions}</ul>
          <p style="margin-top:0.55rem;"><strong>Next Week Focus:</strong> ${escapeHtml(r.next_week_focus || "")}</p>
        </div>
      </article>
    `;
  }

  async function loadReportHistory() {
    try {
      const res = await api("/api/ai/reports");
      const list = $("#report-history-list");
      if (!res.reports.length) {
        list.innerHTML = `<p class="muted">No saved reports yet.</p>`;
        return;
      }
      if (!$("#report-output").innerHTML.trim()) {
        renderReportCard(res.reports[0]);
      }
      list.innerHTML = res.reports
        .map(
          (rep, idx) => `
        <div class="history-item" data-rep-idx="${idx}">
          <div>
            <strong>${escapeHtml(rep.report.headline || "AI Health Report")}</strong>
            <div class="muted">${rep.period_days} days · ${escapeHtml(rep.model_used)}</div>
          </div>
          <span class="streak-pill num">${rep.report.wellness_score ?? "--"}/100</span>
        </div>`
        )
        .join("");
      list.querySelectorAll("[data-rep-idx]").forEach((el) => {
        el.addEventListener("click", () => renderReportCard(res.reports[Number(el.dataset.repIdx)]));
      });
    } catch {}
  }

  // -------------------------
  // Recipe & Seed-Mix Builder
  // -------------------------

  let recipeDraft = [];

  async function loadRecipeIngredients(query) {
    const wrap = $("#recipe-ing-results");
    if (!wrap) return;
    const params = new URLSearchParams({
      q: query || "",
      cuisine: "all",
      food_group: query ? "all" : "seeds",
      sort: "indian_first",
      online: query && query.length >= 2 ? "1" : "0",
    });
    const res = await api(`/api/foods/search?${params.toString()}`);
    if (!res.results.length) {
      wrap.innerHTML = `<p class="muted">No matching ingredients.</p>`;
      return;
    }
    wrap.innerHTML = res.results
      .slice(0, 10)
      .map(
        (item, idx) => `
      <div class="food-result-item">
        <div>
          <strong>${escapeHtml(item.name)}</strong>
          <div class="food-meta num">${item.calories} kcal · P ${item.protein_g}g · Fib ${item.fiber_g || 0}g · Mg ${item.magnesium_mg || 0}mg · Fe ${item.iron_mg || 0}mg</div>
        </div>
        <button type="button" class="btn btn-outline btn-xs" data-rec-ing="${idx}">+ Add</button>
      </div>`
      )
      .join("");
    wrap.querySelectorAll("[data-rec-ing]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = res.results[Number(btn.dataset.recIng)];
        recipeDraft.push({ ...item, qty: 1.0 });
        renderRecipeDraft();
      });
    });
  }

  function renderRecipeDraft() {
    const list = $("#recipe-draft-list");
    const summary = $("#recipe-live-summary");
    if (!list || !summary) return;
    const servings = Math.max(1, Number($("#recipe-servings-input")?.value || 1));

    if (!recipeDraft.length) {
      list.innerHTML = `<p class="muted">Add seeds (Chia, Pumpkin, Flax, Sunflower) or any foods above to build your mix.</p>`;
      summary.innerHTML = "";
      return;
    }

    list.innerHTML = recipeDraft
      .map(
        (ing, idx) => `
      <div class="recipe-ing-row">
        <div>
          <strong>${escapeHtml(ing.name)}</strong>
          <div class="food-meta num">${Math.round(ing.calories * ing.qty)} kcal · P ${(ing.protein_g * ing.qty).toFixed(1)}g</div>
        </div>
        <div class="btn-group">
          <input type="number" step="0.25" min="0.25" value="${ing.qty}" data-rec-qty="${idx}" title="Multiplier" />
          <button type="button" class="btn btn-ghost btn-xs" data-rec-del="${idx}">✕</button>
        </div>
      </div>`
      )
      .join("");

    list.querySelectorAll("[data-rec-qty]").forEach((inp) => {
      inp.addEventListener("change", () => {
        recipeDraft[Number(inp.dataset.recQty)].qty = Math.max(0.25, Number(inp.value || 1));
        renderRecipeDraft();
      });
    });
    list.querySelectorAll("[data-rec-del]").forEach((btn) => {
      btn.addEventListener("click", () => {
        recipeDraft.splice(Number(btn.dataset.recDel), 1);
        renderRecipeDraft();
      });
    });

    const sumKey = (k) =>
      recipeDraft.reduce((acc, ing) => acc + Number(ing[k] || 0) * ing.qty, 0) / servings;
    summary.innerHTML = `
      <div class="nutr-mini-stat"><strong>${Math.round(sumKey("calories"))}</strong> kcal/serv</div>
      <div class="nutr-mini-stat">Protein <strong>${sumKey("protein_g").toFixed(1)}g</strong></div>
      <div class="nutr-mini-stat">Carbs <strong>${sumKey("carbs_g").toFixed(1)}g</strong></div>
      <div class="nutr-mini-stat">Fat <strong>${sumKey("fat_g").toFixed(1)}g</strong></div>
      <div class="nutr-mini-stat">Fiber <strong>${sumKey("fiber_g").toFixed(1)}g</strong></div>
      <div class="nutr-mini-stat">Magnesium <strong>${Math.round(sumKey("magnesium_mg"))}mg</strong></div>
      <div class="nutr-mini-stat">Iron <strong>${sumKey("iron_mg").toFixed(1)}mg</strong></div>
      <div class="nutr-mini-stat">Zinc <strong>${sumKey("zinc_mg").toFixed(1)}mg</strong></div>
      <div class="nutr-mini-stat">Calcium <strong>${Math.round(sumKey("calcium_mg"))}mg</strong></div>
      <div class="nutr-mini-stat">Vit E <strong>${sumKey("vitamin_e_mg").toFixed(1)}mg</strong></div>
      <div class="nutr-mini-stat">Potassium <strong>${Math.round(sumKey("potassium_mg"))}mg</strong></div>
      <div class="nutr-mini-stat">Vit C <strong>${sumKey("vitamin_c_mg").toFixed(1)}mg</strong></div>
    `;
  }

  async function loadRecipes() {
    try {
      const res = await api("/api/recipes");
      const recipes = res.recipes || [];
      const strip = $("#saved-recipes-strip");
      const list = $("#saved-recipes-list");
      if (strip) {
        strip.innerHTML = recipes.length
          ? recipes
              .map(
                (r) =>
                  `<button type="button" class="fav-chip" data-log-recipe="${r.id}">🥣 ${escapeHtml(r.recipe_name)} (${r.per_serving.calories} kcal · ${r.per_serving.protein_g}g P)</button>`
              )
              .join("")
          : "";
        strip.querySelectorAll("[data-log-recipe]").forEach((btn) => {
          btn.addEventListener("click", () => logSavedRecipe(Number(btn.dataset.logRecipe)));
        });
      }
      if (list) {
        list.innerHTML = recipes.length
          ? recipes
              .map(
                (r) => `
              <div class="food-result-item">
                <div>
                  <strong>${escapeHtml(r.recipe_name)}</strong>
                  <div class="food-meta num">${r.per_serving.calories} kcal · P ${r.per_serving.protein_g}g · Fib ${r.per_serving.fiber_g}g · Mg ${r.per_serving.magnesium_mg || 0}mg · Fe ${r.per_serving.iron_mg || 0}mg</div>
                </div>
                <div class="btn-group">
                  <button type="button" class="btn btn-primary btn-xs" data-list-log-recipe="${r.id}">+ Log</button>
                  <button type="button" class="btn btn-ghost btn-xs" data-del-recipe="${r.id}">✕</button>
                </div>
              </div>`
              )
              .join("")
          : `<p class="muted">No saved recipes yet.</p>`;
        list.querySelectorAll("[data-list-log-recipe]").forEach((btn) => {
          btn.addEventListener("click", () => logSavedRecipe(Number(btn.dataset.listLogRecipe)));
        });
        list.querySelectorAll("[data-del-recipe]").forEach((btn) => {
          btn.addEventListener("click", async () => {
            await api(`/api/recipes/${btn.dataset.delRecipe}`, { method: "DELETE" });
            loadRecipes();
          });
        });
      }
    } catch {}
  }

  async function saveRecipe(logNow = false) {
    const recipe_name = $("#recipe-name-input").value.trim();
    const servings = Math.max(1, Number($("#recipe-servings-input").value || 1));
    if (!recipe_name || !recipeDraft.length) {
      return showToast("Enter a recipe name and add at least 1 ingredient");
    }
    const res = await api("/api/recipes", {
      method: "POST",
      body: JSON.stringify({ recipe_name, servings, ingredients: recipeDraft }),
    });
    showToast(`Saved recipe: ${recipe_name}`);
    recipeDraft = [];
    $("#recipe-name-input").value = "";
    renderRecipeDraft();
    await loadRecipes();
    if (logNow && res.recipe?.id) {
      await logSavedRecipe(res.recipe.id);
    }
  }

  async function logSavedRecipe(recipeId) {
    await api(`/api/recipes/${recipeId}/log`, {
      method: "POST",
      body: JSON.stringify({
        log_date: state.selectedDate,
        meal_type: $("#meal-type-select").value,
        multiplier: 1,
      }),
    });
    showToast("Recipe logged to Today's meals");
    loadDashboard();
  }

  // -------------------------
  // Gym Workouts, Body Measurements & Social Leaderboard
  // -------------------------

  async function loadWorkouts() {
    try {
      const res = await api(`/api/workouts?date=${encodeURIComponent(state.selectedDate)}`);
      const prsEl = $("#gym-prs-grid");
      const histEl = $("#gym-history-list");
      const prs = res.prs || [];
      $("#gym-pr-count").textContent = `${prs.length} PRs`;
      prsEl.innerHTML = prs.length
        ? prs
            .map(
              (p) => `
            <div class="pr-card">
              <div class="card-head">
                <strong>${escapeHtml(p.exercise_name)}</strong>
                <span class="streak-pill num">${p.max_weight_kg} kg</span>
              </div>
              <div class="muted num">Est. 1RM: <strong>${p.best_1rm_kg} kg</strong> &middot; Best Vol: ${p.best_volume_kg} kg</div>
            </div>`
            )
            .join("")
        : `<p class="muted">Log your first gym lift to track Personal Records.</p>`;

      const dayVol = (res.day_logs || []).reduce((a, b) => a + (b.volume_kg || 0), 0);
      $("#gym-day-volume").textContent = `${Math.round(dayVol).toLocaleString()} kg (${state.selectedDate})`;

      const history = res.history || [];
      histEl.innerHTML = history.length
        ? history
            .map(
              (w) => `
            <div class="food-result-item">
              <div>
                <strong>${escapeHtml(w.exercise_name)}</strong> <span class="badge-pill">${escapeHtml(w.muscle_group)}</span>
                <div class="food-meta num">${w.log_date} &middot; ${w.sets} &times; ${w.reps} @ ${w.weight_kg} kg &middot; Vol ${w.volume_kg} kg &middot; Est 1RM ${w.est_1rm_kg} kg</div>
              </div>
              <button type="button" class="btn btn-ghost btn-xs" data-del-workout="${w.id}">✕</button>
            </div>`
            )
            .join("")
        : `<p class="muted">No workouts logged yet.</p>`;
      histEl.querySelectorAll("[data-del-workout]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await api(`/api/workouts/${btn.dataset.delWorkout}`, { method: "DELETE" });
          loadWorkouts();
        });
      });
    } catch {}
  }

  async function loadMeasurements() {
    try {
      const res = await api("/api/measurements");
      const latest = res.latest;
      const prev = res.previous;
      $("#bm-whtr-badge").textContent = res.waist_to_height_ratio ? `WHtR ${res.waist_to_height_ratio}` : "WHtR --";

      if (latest) {
        const delta = prev && latest.waist_cm && prev.waist_cm
          ? `${(latest.waist_cm - prev.waist_cm).toFixed(1)} cm`
          : "Baseline";
        $("#bm-kpis").innerHTML = `
          <div class="kpi-tile"><span class="muted">Waist</span><strong class="num">${latest.waist_cm ?? "--"} cm</strong><span class="muted">${delta}</span></div>
          <div class="kpi-tile"><span class="muted">Est. Body Fat</span><strong class="num accent">${latest.body_fat_pct ?? "--"}%</strong></div>
          <div class="kpi-tile"><span class="muted">Chest</span><strong class="num">${latest.chest_cm ?? "--"} cm</strong></div>
          <div class="kpi-tile"><span class="muted">Arms</span><strong class="num">${latest.arms_cm ?? "--"} cm</strong></div>
        `;
        $("#bm-waist").value = latest.waist_cm ?? "";
        $("#bm-chest").value = latest.chest_cm ?? "";
        $("#bm-arms").value = latest.arms_cm ?? "";
        $("#bm-hips").value = latest.hips_cm ?? "";
        $("#bm-thighs").value = latest.thighs_cm ?? "";
        $("#bm-neck").value = latest.neck_cm ?? "";
      } else {
        $("#bm-kpis").innerHTML = `<p class="muted">Save your first tape check-in to compute Body Fat % and Waist-to-Height Ratio.</p>`;
      }

      const list = $("#bm-history-list");
      list.innerHTML = (res.measurements || []).length
        ? res.measurements
            .map(
              (m) => `
            <div class="food-result-item">
              <div>
                <strong>${m.log_date}</strong>
                <div class="food-meta num">Waist ${m.waist_cm ?? "--"} &middot; Chest ${m.chest_cm ?? "--"} &middot; Arms ${m.arms_cm ?? "--"} &middot; Hips ${m.hips_cm ?? "--"} &middot; BF ${m.body_fat_pct ?? "--"}%</div>
              </div>
              <button type="button" class="btn btn-ghost btn-xs" data-del-meas="${m.id}">✕</button>
            </div>`
            )
            .join("")
        : `<p class="muted">No measurements logged yet.</p>`;
      list.querySelectorAll("[data-del-meas]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await api(`/api/measurements/${btn.dataset.delMeas}`, { method: "DELETE" });
          loadMeasurements();
        });
      });
    } catch {}
  }

  async function loadChallenges() {
    try {
      const res = await api("/api/challenges");
      const wrap = $("#challenges-list");
      wrap.innerHTML = (res.challenges || [])
        .map((ch) => {
          const unit = ch.metric === "steps" ? "steps" : ch.metric === "volume" ? "kg" : "logs";
          return `
            <article class="card">
              <div class="card-head">
                <div>
                  <h3>${escapeHtml(ch.title)}</h3>
                  <span class="muted num">Target: ${ch.target_value.toLocaleString()} ${unit} &middot; Code: <code>${escapeHtml(ch.invite_code)}</code></span>
                </div>
                ${ch.joined ? `<span class="badge-pill">Joined</span>` : `<button type="button" class="btn btn-primary btn-xs" data-join-ch="${ch.id}">Join</button>`}
              </div>
              <div class="stack-sm">
                ${ch.leaderboard
                  .map(
                    (row) => `
                  <div class="leaderboard-row ${row.is_me ? "is-me" : ""}">
                    <div class="leaderboard-top">
                      <span class="mfp-meal-left">
                        <span class="rank-badge num">#${row.rank}</span>
                        <strong>${escapeHtml(row.name)}${row.is_me ? " (You)" : ""}</strong>
                      </span>
                      <span class="num"><strong>${row.score.toLocaleString()}</strong> ${unit} (${row.pct}%)</span>
                    </div>
                    <div class="progress-track"><div class="micro-fill" style="width:${row.pct}%"></div></div>
                  </div>`
                  )
                  .join("")}
              </div>
            </article>`;
        })
        .join("");
      wrap.querySelectorAll("[data-join-ch]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await api("/api/challenges/join", {
            method: "POST",
            body: JSON.stringify({ challenge_id: Number(btn.dataset.joinCh) }),
          });
          showToast("Joined challenge!");
          loadChallenges();
        });
      });
    } catch {}
  }

  // -------------------------
  // Bind Events & Auto-Sync
  // -------------------------

  function bindDropdown(triggerSel, menuSel) {
    const trigger = $(triggerSel);
    const menu = $(menuSel);
    if (!trigger || !menu) return;
    trigger.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = menu.classList.contains("hidden");
      closeAllDropdowns();
      if (willOpen) {
        menu.classList.remove("hidden");
        trigger.setAttribute("aria-expanded", "true");
      }
    });
  }

  function bindAppEvents() {
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".dropdown-wrap")) {
        closeAllDropdowns();
      }
    });
    bindDropdown("#account-menu-btn", "#account-menu-dropdown");
    bindDropdown("#food-tools-btn", "#food-tools-dropdown");
    $$("#food-tools-dropdown .dropdown-item, #account-menu-dropdown .dropdown-item").forEach((item) =>
      item.addEventListener("click", closeAllDropdowns)
    );

    $$("[data-view]").forEach((btn) =>
      btn.addEventListener("click", () => switchView(btn.dataset.view))
    );
    $$("[data-nutr-subtab]").forEach((btn) =>
      btn.addEventListener("click", () => switchNutrSubtab(btn.dataset.nutrSubtab))
    );
    $$("[data-mfp-period]").forEach((btn) =>
      btn.addEventListener("click", () => switchMfpPeriod(btn.dataset.mfpPeriod))
    );
    $$("[data-ai-subtab]").forEach((btn) =>
      btn.addEventListener("click", () => switchAiSubtab(btn.dataset.aiSubtab))
    );
    $$("[data-watch-subtab]").forEach((btn) =>
      btn.addEventListener("click", () => switchWatchSubtab(btn.dataset.watchSubtab))
    );
    $$("[data-theme-toggle]").forEach((btn) =>
      btn.addEventListener("click", toggleTheme)
    );
    $("#menu-logout-btn")?.addEventListener("click", () => $("#logout-btn")?.click());
    $("#menu-reminder-btn")?.addEventListener("click", () => {
      closeAllDropdowns();
      $("#test-reminder-btn")?.click();
    });
    $("#prev-day-btn").addEventListener("click", () => shiftDate(-1));
    $("#next-day-btn").addEventListener("click", () => shiftDate(1));
    $("#date-picker").addEventListener("change", (e) => {
      state.selectedDate = e.target.value;
      loadDashboard();
    });
    $("#quick-sync-btn").addEventListener("click", () => {
      loadDashboard();
      showToast("Synced across devices");
    });

    // Water & Weight
    $$("[data-water]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        await api("/api/metrics", {
          method: "PUT",
          body: JSON.stringify({
            log_date: state.selectedDate,
            add_water_ml: Number(btn.dataset.water),
          }),
        });
        loadDashboard();
      })
    );

    $("#save-weight-btn").addEventListener("click", async () => {
      const weight_kg = parseFloat($("#weight-input").value);
      if (!weight_kg) return;
      await api("/api/metrics", {
        method: "PUT",
        body: JSON.stringify({ log_date: state.selectedDate, weight_kg }),
      });
      showToast("Weight saved");
      loadDashboard();
    });

    $("#fasting-toggle-btn")?.addEventListener("click", async () => {
      const res = await api("/api/fasting", {
        method: "POST",
        body: JSON.stringify({ action: "toggle", goal_hours: 16 }),
      });
      showToast(res.fasting_start_iso ? "16:8 Fasting timer started" : "Fasting ended — eating window open");
      loadDashboard();
    });

    // Food Search & Custom
    $("#food-search-btn").addEventListener("click", () =>
      loadSearchFoods($("#food-search-input").value.trim())
    );
    $("#food-search-input").addEventListener("input", () => {
      clearTimeout(foodSearchDebounce);
      foodSearchDebounce = setTimeout(() => {
        loadSearchFoods($("#food-search-input").value.trim());
      }, 150);
    });
    $("#food-search-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        clearTimeout(foodSearchDebounce);
        loadSearchFoods($("#food-search-input").value.trim());
      }
    });
    ["#food-cuisine-filter", "#food-group-filter", "#food-sort-select"].forEach((sel) =>
      $(sel)?.addEventListener("change", () =>
        loadSearchFoods($("#food-search-input").value.trim())
      )
    );
    $$("[data-region]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedRegion = btn.dataset.region || "all";
        $$("[data-region]").forEach((b) => b.classList.toggle("active", b === btn));
        if (selectedRegion !== "all" && $("#food-cuisine-filter")) {
          $("#food-cuisine-filter").value = "indian";
        }
        loadSearchFoods($("#food-search-input").value.trim());
      });
    });
    $("#barcode-btn").addEventListener("click", openBarcodeScanner);
    $("#scan-cam-btn").addEventListener("click", openBarcodeScanner);
    $("#close-cam-btn").addEventListener("click", stopBarcodeScanner);

    // Portion & Custom Weight/Volume Modal
    $("#portion-close-btn")?.addEventListener("click", closePortionModal);
    $("#portion-cancel-btn")?.addEventListener("click", closePortionModal);
    $("#portion-modal")?.addEventListener("click", (e) => {
      if (e.target.id === "portion-modal") closePortionModal();
    });
    $("#portion-unit-select")?.addEventListener("change", () => {
      if (!portionState) return;
      const u = portionState.units.find((x) => x.id === $("#portion-unit-select").value);
      if (u) $("#portion-amount-input").value = u.defaultAmt;
      renderPortionModalLive();
    });
    $("#portion-amount-input")?.addEventListener("input", renderPortionModalLive);
    $("#portion-amount-input")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        confirmPortionModal();
      }
    });
    $("#portion-meal-select")?.addEventListener("change", renderPortionModalLive);
    $("#portion-confirm-btn")?.addEventListener("click", confirmPortionModal);

    // Dedicated Nutrition Section & Scanner Studio
    $("#nutr-filter-select")?.addEventListener("change", (e) => {
      nutrFilter = e.target.value;
      if (state.dashboard) renderNutritionSection(state.dashboard);
    });
    $("#nutr-cam-toggle-btn").addEventListener("click", startNutrScanner);
    $("#nutr-cam-switch-btn").addEventListener("click", () => {
      nutrFacingMode = nutrFacingMode === "environment" ? "user" : "environment";
      stopNutrScanner();
      startNutrScanner();
    });
    $("#nutr-torch-btn").addEventListener("click", async () => {
      const track = camStream?.getVideoTracks?.()[0];
      if (!track) return;
      nutrTorchOn = !nutrTorchOn;
      await track.applyConstraints({ advanced: [{ torch: nutrTorchOn }] }).catch(() => {});
      $("#nutr-torch-btn").textContent = nutrTorchOn ? "Flash On" : "Flash";
    });
    $("#nutr-barcode-lookup-btn").addEventListener("click", () => previewScannedBarcode());
    $("#nutr-barcode-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        previewScannedBarcode();
      }
    });
    $("#nutr-barcode-file").addEventListener("change", (e) => scanBarcodeImageFile(e.target.files?.[0]));

    $("#open-photo-ai-btn").addEventListener("click", () =>
      $("#photo-ai-panel").classList.toggle("hidden")
    );
    $("#open-recipe-builder-btn")?.addEventListener("click", () => {
      $("#recipe-builder-panel")?.classList.remove("hidden");
      loadRecipeIngredients("");
      renderRecipeDraft();
    });
    $("#close-recipe-builder-btn")?.addEventListener("click", () =>
      $("#recipe-builder-panel")?.classList.add("hidden")
    );
    $("#recipe-ing-search-btn")?.addEventListener("click", () =>
      loadRecipeIngredients($("#recipe-ing-search").value.trim())
    );
    $("#recipe-ing-search")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        loadRecipeIngredients($("#recipe-ing-search").value.trim());
      }
    });
    $("#recipe-servings-input")?.addEventListener("change", renderRecipeDraft);
    $("#save-recipe-btn")?.addEventListener("click", () => saveRecipe(false));
    $("#save-and-log-recipe-btn")?.addEventListener("click", () => saveRecipe(true));

    // Gym, Body Measurements & Social Challenges
    $("#gym-log-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const res = await api("/api/workouts", {
        method: "POST",
        body: JSON.stringify({
          log_date: state.selectedDate,
          exercise_name: $("#gym-exercise").value.trim(),
          muscle_group: $("#gym-muscle").value,
          weight_kg: Number($("#gym-weight").value || 0),
          sets: Number($("#gym-sets").value || 3),
          reps: Number($("#gym-reps").value || 10),
          rest_sec: Number($("#gym-rest").value || 90),
          notes: $("#gym-notes").value.trim(),
        }),
      });
      showToast(res.is_new_pr ? `NEW PR! ${res.workout.exercise_name} (${res.workout.est_1rm_kg} kg 1RM)` : "Workout logged");
      $("#gym-notes").value = "";
      loadWorkouts();
      loadChallenges();
    });

    $("#body-meas-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      await api("/api/measurements", {
        method: "PUT",
        body: JSON.stringify({
          log_date: state.selectedDate,
          waist_cm: $("#bm-waist").value,
          chest_cm: $("#bm-chest").value,
          arms_cm: $("#bm-arms").value,
          hips_cm: $("#bm-hips").value,
          thighs_cm: $("#bm-thighs").value,
          neck_cm: $("#bm-neck").value,
        }),
      });
      showToast("Body measurements saved");
      loadMeasurements();
    });

    $("#create-challenge-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const res = await api("/api/challenges", {
        method: "POST",
        body: JSON.stringify({
          title: $("#ch-title").value.trim(),
          metric: $("#ch-metric").value,
          target_value: Number($("#ch-target").value || 50000),
        }),
      });
      $("#ch-title").value = "";
      showToast(`Challenge created! Share code: ${res.invite_code}`);
      loadChallenges();
    });

    $("#join-code-btn")?.addEventListener("click", async () => {
      const invite_code = $("#join-code-input").value.trim();
      if (!invite_code) return showToast("Enter an invite code");
      try {
        await api("/api/challenges/join", {
          method: "POST",
          body: JSON.stringify({ invite_code }),
        });
        $("#join-code-input").value = "";
        showToast("Joined challenge!");
        loadChallenges();
      } catch (err) {
        showToast(err.message);
      }
    });
    $("#close-photo-ai-btn").addEventListener("click", () =>
      $("#photo-ai-panel").classList.add("hidden")
    );
    $("#meal-photo-input").addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      stagedPhotoDataUrl = await compressImageFile(file);
      $("#meal-photo-preview").src = stagedPhotoDataUrl;
      $("#meal-photo-preview").classList.remove("hidden");
    });
    $("#analyze-photo-btn").addEventListener("click", analyzeMealPhoto);

    $("#enable-reminders-btn").addEventListener("click", async () => {
      if (!("Notification" in window)) {
        localStorage.setItem("aurafit_reminders", "1");
        showToast("In-app smart coaching active");
        return;
      }
      const perm = await Notification.requestPermission();
      if (perm === "granted") {
        localStorage.setItem("aurafit_reminders", "1");
        $("#enable-reminders-btn").textContent = "Reminders On";
        triggerCoachNotification(true);
      } else {
        showToast("Notification permission not granted — in-app coach remains active.");
      }
    });
    $("#test-reminder-btn").addEventListener("click", async () => {
      if ("Notification" in window && Notification.permission !== "granted") {
        await Notification.requestPermission();
      }
      triggerCoachNotification(true);
      showToast($("#coach-message").textContent || "Hydration & protein check-in triggered");
    });
    $("#copy-yesterday-btn").addEventListener("click", async () => {
      const res = await api("/api/food-logs/copy-yesterday", {
        method: "POST",
        body: JSON.stringify({ date: state.selectedDate }),
      });
      showToast(res.copied ? `Copied ${res.copied} items from yesterday` : "No meals logged yesterday");
      loadDashboard();
    });
    $("#open-custom-food-btn").addEventListener("click", () =>
      $("#custom-food-panel").classList.toggle("hidden")
    );
    $("#save-custom-food-btn").addEventListener("click", async () => {
      const food_name = $("#custom-name").value.trim();
      if (!food_name) return showToast("Enter food name");
      await quickLogFood({
        food_name,
        serving: $("#custom-serving").value.trim() || "1 serving",
        calories: Number($("#custom-kcal").value || 0),
        protein_g: Number($("#custom-p").value || 0),
        carbs_g: Number($("#custom-c").value || 0),
        fat_g: Number($("#custom-f").value || 0),
        fiber_g: Number($("#custom-fiber").value || 0),
        vitamin_c_mg: Number($("#custom-vitc").value || 0),
        vitamin_d_mcg: Number($("#custom-vitd").value || 0),
        vitamin_b12_mcg: Number($("#custom-b12").value || 0),
        iron_mg: Number($("#custom-iron").value || 0),
        calcium_mg: Number($("#custom-calc").value || 0),
        potassium_mg: Number($("#custom-pot").value || 0),
        sodium_mg: Number($("#custom-sod").value || 0),
        sugar_g: Number($("#custom-sugar").value || 0),
        caffeine_mg: Number($("#custom-caf").value || 0),
        cholesterol_mg: Number($("#custom-chol").value || 0),
        source: "custom",
      });
      $("#custom-food-panel").classList.add("hidden");
      $("#custom-name").value = "";
    });

    // Watch & Charts
    $("#mini-watch-sync-btn").addEventListener("click", simulateWatchSync);
    $("#simulate-watch-btn").addEventListener("click", simulateWatchSync);
    $("#ble-connect-btn").addEventListener("click", pairBleHeartRateWatch);
    $("#chart-range-select").addEventListener("change", (e) => {
      state.rangeDays = Number(e.target.value);
      loadDashboard();
    });

    $("#manual-watch-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      await api("/api/wearable", {
        method: "PUT",
        body: JSON.stringify({
          log_date: state.selectedDate,
          steps: Number($("#w-steps").value || 0),
          active_calories: Number($("#w-kcal").value || 0),
          avg_hr: Number($("#w-hr").value || 74),
          sleep_hours: Number($("#w-sleep").value || 7.2),
          workout_minutes: Number($("#w-min").value || 0),
          workout_type: $("#w-type").value,
          device_name: "Smartwatch Manual Sync",
        }),
      });
      showToast("Smartwatch log saved");
      loadDashboard();
    });

    $("#watch-import-btn").addEventListener("click", async () => {
      const raw = $("#watch-import-text").value.trim();
      if (!raw) return showToast("Paste CSV or JSON export first");
      try {
        const res = await api("/api/wearable/import", {
          method: "POST",
          body: JSON.stringify({ raw, device_name: "Imported Smartwatch" }),
        });
        showToast(`Imported ${res.imported} day(s) of wearable data`);
        loadDashboard();
      } catch (err) {
        showToast(err.message);
      }
    });

    // AI Report & Grocery Plan
    $("#generate-report-btn").addEventListener("click", generateReport);
    $("#print-report-btn").addEventListener("click", () => window.print());
    $("#generate-grocery-btn").addEventListener("click", generateGroceryPlan);

    // LAN Copy & JSON Backup Export/Import
    $("#copy-lan-url-btn").addEventListener("click", async () => {
      const url = $("#lan-url-text").textContent;
      await navigator.clipboard?.writeText(url).catch(() => {});
      showToast(`Copied ${url}`);
    });
    $("#export-csv-btn")?.addEventListener("click", async () => {
      const res = await fetch("/api/export/csv", {
        headers: { Authorization: `Bearer ${state.token}` },
      });
      if (!res.ok) return showToast("CSV export failed");
      const blob = await res.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `aurafit-nutrition-${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      showToast("Nutrition CSV downloaded");
    });
    $("#export-backup-btn").addEventListener("click", async () => {
      const bundle = await api("/api/sync/export");
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `aurafit-backup-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      showToast("Backup JSON exported");
    });
    $("#import-backup-input").addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      try {
        const parsed = JSON.parse(await file.text());
        const res = await api("/api/sync/import", {
          method: "POST",
          body: JSON.stringify(parsed),
        });
        showToast(`Restored ${res.imported.food_logs} foods & ${res.imported.wearable_logs} watch days`);
        loadDashboard();
      } catch (err) {
        showToast(`Backup restore failed: ${err.message}`);
      }
    });

    // Profile & OpenRouter Settings
    $("#p-custom-macro-toggle")?.addEventListener("change", (e) =>
      $("#p-custom-macro-grid")?.classList.toggle("hidden", !e.target.checked)
    );
    $("#profile-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const useCustom = $("#p-custom-macro-toggle")?.checked;
      await api("/api/profile", {
        method: "PUT",
        body: JSON.stringify({
          name: $("#p-name").value.trim(),
          age: Number($("#p-age").value),
          gender: $("#p-gender").value,
          height_cm: Number($("#p-height").value),
          weight_kg: Number($("#p-weight").value),
          target_weight_kg: Number($("#p-target-weight").value),
          activity_level: $("#p-activity").value,
          goal: $("#p-goal").value,
          steps_target: Number($("#p-steps").value),
          recalculate: !useCustom,
          ...(useCustom
            ? {
                daily_calories: Number($("#p-cal-custom").value || 2000),
                protein_g: Number($("#p-prot-custom").value || 140),
                carbs_g: Number($("#p-carb-custom").value || 200),
                fat_g: Number($("#p-fat-custom").value || 65),
              }
            : {}),
        }),
      });
      if (state.user) state.user.name = $("#p-name").value.trim();
      $("#greeting-text").textContent = `Welcome, ${state.user?.name || "Athlete"}`;
      showToast(useCustom ? "Custom calorie & macro grams saved" : "Profile & macro targets recalculated");
      loadDashboard();
    });

    $("#ai-settings-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      await api("/api/profile", {
        method: "PUT",
        body: JSON.stringify({
          recalculate: false,
          openrouter_api_key: $("#p-or-key").value.trim() || undefined,
          openrouter_model: $("#p-or-model").value,
        }),
      });
      $("#p-or-key").value = "";
      showToast("OpenRouter AI settings saved");
      loadDashboard();
    });

    $("#clear-ai-key-btn").addEventListener("click", async () => {
      await api("/api/profile", {
        method: "PUT",
        body: JSON.stringify({ recalculate: false, openrouter_api_key: "__CLEAR__" }),
      });
      showToast("OpenRouter key cleared");
      loadDashboard();
    });

    bindOnboardingEvents();

    // Background multi-device sync check every 12s & hydration reminder every 60m
    setInterval(async () => {
      if (!state.token || document.hidden) return;
      try {
        const s = await api("/api/sync/status");
        if (state.lastKnownUpdate && s.last_updated !== state.lastKnownUpdate) {
          loadDashboard(true);
        }
        state.lastKnownUpdate = s.last_updated;
      } catch {}
    }, 12000);
    setInterval(() => triggerCoachNotification(false), 3600000);
    setInterval(() => {
      if (state.dashboard?.profile) renderFastingStatus(state.dashboard.profile);
    }, 30000);
  }

  // -------------------------
  // Onboarding Wizard & Live BMI
  // -------------------------

  let obStep = 1;
  let obGoal = "lean_lose";

  function computeBmiMetrics(heightCm, weightKg) {
    const hM = Math.max(0.8, (Number(heightCm) || 170) / 100);
    const wKg = Math.max(25, Number(weightKg) || 70);
    const bmi = Math.round((wKg / (hM * hM)) * 10) / 10;
    let category = "Normal";
    if (bmi < 18.5) category = "Underweight";
    else if (bmi < 25) category = "Normal";
    else if (bmi < 30) category = "Overweight";
    else category = "Obese";
    return {
      bmi,
      category,
      minKg: Math.round(18.5 * hM * hM * 10) / 10,
      maxKg: Math.round(24.9 * hM * hM * 10) / 10,
    };
  }

  function computeTdeePlanPreview(age, gender, heightCm, weightKg, activity, goal) {
    const base = 10 * weightKg + 6.25 * heightCm - 5 * age;
    const bmr = base + (gender === "male" ? 5 : gender === "female" ? -161 : -78);
    const mult = { sedentary: 1.2, light: 1.375, moderate: 1.55, active: 1.725, athlete: 1.9 }[activity] || 1.55;
    const offsets = { lose: -450, lean_lose: -250, maintain: 0, gain: 300 };
    const dailyCalories = Math.max(1200, Math.round(bmr * mult + (offsets[goal] ?? 0)));
    const pPerKg = ["lose", "lean_lose", "gain"].includes(goal) ? 1.9 : 1.6;
    const proteinG = Math.max(60, Math.round(weightKg * pPerKg));
    const fatG = Math.max(35, Math.round((dailyCalories * 0.27) / 9));
    const carbsG = Math.round(Math.max(200, dailyCalories - (proteinG * 4 + fatG * 9)) / 4);
    const waterMl = Math.round(weightKg * 35);
    return { dailyCalories, proteinG, carbsG, fatG, waterMl };
  }

  function updateOnboardingLivePreview() {
    const age = Number($("#ob-age")?.value || 21);
    const gender = $("#ob-gender")?.value || "male";
    const height = Number($("#ob-height")?.value || 172);
    const weight = Number($("#ob-weight")?.value || 70);
    const activity = $("#ob-activity")?.value || "moderate";

    const bmiInfo = computeBmiMetrics(height, weight);
    const pct = Math.max(4, Math.min(96, ((bmiInfo.bmi - 14) / 22) * 100));
    if ($("#ob-bmi-value")) $("#ob-bmi-value").textContent = bmiInfo.bmi.toFixed(1);
    if ($("#ob-bmi-category")) $("#ob-bmi-category").textContent = bmiInfo.category;
    if ($("#ob-bmi-range")) $("#ob-bmi-range").innerHTML = `<strong>${bmiInfo.minKg} – ${bmiInfo.maxKg} kg</strong>`;
    if ($("#ob-bmi-marker")) $("#ob-bmi-marker").style.left = `${pct}%`;

    const plan = computeTdeePlanPreview(age, gender, height, weight, activity, obGoal);
    const goalNames = { lose: "Fat Loss", lean_lose: "Lean Cut", maintain: "Maintain", gain: "Lean Muscle Gain" };
    if ($("#ob-preview-kcal")) $("#ob-preview-kcal").textContent = `${plan.dailyCalories.toLocaleString()} kcal`;
    if ($("#ob-preview-bmi-note")) {
      $("#ob-preview-bmi-note").textContent = `BMI ${bmiInfo.bmi.toFixed(1)} (${bmiInfo.category}) · Goal: ${goalNames[obGoal] || obGoal}`;
    }
    if ($("#ob-preview-macros")) {
      $("#ob-preview-macros").innerHTML = [
        ["Protein", `${plan.proteinG}g`],
        ["Carbs", `${plan.carbsG}g`],
        ["Fat", `${plan.fatG}g`],
        ["Water", `${(plan.waterMl / 1000).toFixed(1)} L`],
      ]
        .map(([k, v]) => `<div class="micro-chip"><span>${k}</span><strong>${v}</strong></div>`)
        .join("");
    }
  }

  function renderOnboardingStep() {
    [1, 2, 3].forEach((s) => $(`#ob-step-${s}`)?.classList.toggle("hidden", s !== obStep));
    const labels = [
      "Step 1 of 3 · Welcome & Goal",
      "Step 2 of 3 · Body Metrics & BMI",
      "Step 3 of 3 · Your Daily Plan",
    ];
    if ($("#ob-step-pill")) $("#ob-step-pill").textContent = labels[obStep - 1];
    if ($("#ob-progress-fill")) $("#ob-progress-fill").style.width = `${obStep === 1 ? 33 : obStep === 2 ? 66 : 100}%`;
    $("#ob-back-btn")?.classList.toggle("hidden", obStep === 1);
    $("#ob-next-btn")?.classList.toggle("hidden", obStep === 3);
    $("#ob-finish-btn")?.classList.toggle("hidden", obStep !== 3);
    if ($("#ob-next-btn")) {
      $("#ob-next-btn").textContent = obStep === 1 ? "Next: Body & BMI" : "Next: Review Plan";
    }
    updateOnboardingLivePreview();
  }

  function openOnboardingModal(profile = null) {
    const p = profile || state.dashboard?.profile;
    if (p) {
      obGoal = p.goal || "lean_lose";
      if ($("#ob-activity")) $("#ob-activity").value = p.activity_level || "moderate";
      if ($("#ob-age")) $("#ob-age").value = p.age || 21;
      if ($("#ob-gender")) $("#ob-gender").value = p.gender || "male";
      if ($("#ob-height")) $("#ob-height").value = p.height_cm || 172;
      if ($("#ob-weight")) $("#ob-weight").value = p.weight_kg || 70;
      if ($("#ob-target-weight")) $("#ob-target-weight").value = p.target_weight_kg || 68;
      if ($("#ob-steps")) $("#ob-steps").value = p.steps_target || 9000;
    }
    $$("[data-ob-goal]").forEach((btn) => btn.classList.toggle("active", btn.dataset.obGoal === obGoal));
    obStep = 1;
    renderOnboardingStep();
    $("#onboarding-modal")?.classList.remove("hidden");
  }

  async function submitOnboarding(skip = false) {
    const payload = skip
      ? { recalculate: false, onboarding_completed: true }
      : {
          goal: obGoal,
          activity_level: $("#ob-activity").value,
          age: Number($("#ob-age").value || 21),
          gender: $("#ob-gender").value,
          height_cm: Number($("#ob-height").value || 172),
          weight_kg: Number($("#ob-weight").value || 70),
          target_weight_kg: Number($("#ob-target-weight").value || 68),
          steps_target: Number($("#ob-steps").value || 9000),
          recalculate: true,
          onboarding_completed: true,
          log_initial_weight: true,
        };
    await api("/api/profile", { method: "PUT", body: JSON.stringify(payload) });
    $("#onboarding-modal")?.classList.add("hidden");
    showToast(skip ? "Welcome to AuraFit!" : "Personalized BMI & calorie plan saved!");
    loadDashboard();
  }

  function bindOnboardingEvents() {
    $$("[data-ob-goal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        obGoal = btn.dataset.obGoal;
        $$("[data-ob-goal]").forEach((b) => b.classList.toggle("active", b === btn));
        updateOnboardingLivePreview();
      });
    });
    ["#ob-activity", "#ob-age", "#ob-gender", "#ob-height", "#ob-weight", "#ob-target-weight"].forEach((sel) => {
      $(sel)?.addEventListener("input", updateOnboardingLivePreview);
      $(sel)?.addEventListener("change", updateOnboardingLivePreview);
    });
    $("#ob-next-btn")?.addEventListener("click", () => {
      if (obStep < 3) {
        obStep += 1;
        renderOnboardingStep();
      }
    });
    $("#ob-back-btn")?.addEventListener("click", () => {
      if (obStep > 1) {
        obStep -= 1;
        renderOnboardingStep();
      }
    });
    $("#ob-finish-btn")?.addEventListener("click", () => submitOnboarding(false));
    $("#ob-skip-btn")?.addEventListener("click", () => submitOnboarding(true));
    $("#rerun-onboarding-btn")?.addEventListener("click", () => openOnboardingModal(state.dashboard?.profile));
    bindAdminEvents();
    bindUpdateEvents();
  }

  // -------------------------
  // In-App Update Check & Auto Download
  // -------------------------

  const CLIENT_APP_VERSION = "2.5.0";
  const CLIENT_APP_BUILD = 15;
  let latestUpdateInfo = null;

  function getInstalledVersionInfo() {
    const native = window.AuraFitNative;
    const version = native?.getAppVersion ? native.getAppVersion() : CLIENT_APP_VERSION;
    const build = native?.getAppVersionCode ? Number(native.getAppVersionCode()) : CLIENT_APP_BUILD;
    const abi = native?.getDeviceAbi ? native.getDeviceAbi() : "web";
    return { version, build, abi };
  }

  function pickBestApkUrl(assets, abi) {
    if (!assets) return "https://github.com/rokan27/aurafit/releases/tag/mobile-latest";
    const norm = String(abi || "").toLowerCase();
    if (norm.includes("arm64") && assets.arm64_v8a) return assets.arm64_v8a;
    if (norm.includes("armeabi") && assets.armeabi_v7a) return assets.armeabi_v7a;
    if (norm.includes("x86_64") && assets.x86_64) return assets.x86_64;
    return assets.universal || assets.arm64_v8a || "https://github.com/rokan27/aurafit/releases/tag/mobile-latest";
  }

  window.onAuraFitUpdateProgress = function (pct, statusText, done, isErr) {
    const wrap = $("#update-progress-wrap");
    const fill = $("#update-progress-fill");
    const lbl = $("#update-progress-label");
    if (wrap) wrap.classList.remove("hidden");
    if (fill) fill.style.width = `${Math.max(0, Math.min(100, pct))}%`;
    if (lbl) lbl.textContent = statusText || `${pct}%`;
    if ($("#update-status-text")) $("#update-status-text").textContent = statusText;
    if (done) {
      if ($("#download-update-btn")) $("#download-update-btn").disabled = false;
      if ($("#banner-update-btn")) $("#banner-update-btn").disabled = false;
      if (statusText) showToast(statusText);
    }
    if (isErr && fill) fill.style.background = "var(--danger)";
  };

  async function checkForAppUpdates(manual = false) {
    const info = getInstalledVersionInfo();
    if ($("#app-version-pill")) {
      $("#app-version-pill").textContent = `v${info.version} (${info.abi})`;
    }
    if (manual && $("#update-status-text")) {
      $("#update-status-text").textContent = "Checking GitHub Releases...";
    }
    try {
      const data = await api(
        `/api/app/update-check?current_version=${encodeURIComponent(info.version)}&current_build=${info.build}`
      );
      latestUpdateInfo = data;
      const dlBtn = $("#download-update-btn");
      const banner = $("#update-available-banner");

      if (data.update_available) {
        const msg = `Update v${data.latest_version} (Build ${data.latest_build}) ready!`;
        if ($("#update-status-text")) $("#update-status-text").textContent = msg;
        if (dlBtn) {
          dlBtn.classList.remove("hidden");
          dlBtn.textContent = window.AuraFitNative?.downloadAndInstallUpdate
            ? `Download & Install v${data.latest_version}`
            : `Download APK v${data.latest_version}`;
        }
        if (banner) {
          banner.classList.remove("hidden");
          if ($("#banner-update-title")) $("#banner-update-title").textContent = `AuraFit v${data.latest_version} Available`;
          if ($("#banner-update-subtitle")) $("#banner-update-subtitle").textContent = `Tap to automatically download & install for ${info.abi}.`;
        }
        if (manual) showToast(msg);
      } else {
        const statusMsg = data.offline
          ? "Offline — connect to check for updates."
          : `You are on the latest version (v${info.version}).`;
        if ($("#update-status-text")) $("#update-status-text").textContent = statusMsg;
        if (dlBtn) dlBtn.classList.add("hidden");
        if (banner) banner.classList.add("hidden");
        if (manual) showToast(statusMsg);
      }

      if ("serviceWorker" in navigator) {
        navigator.serviceWorker.getRegistration().then((reg) => reg && reg.update()).catch(() => {});
      }
    } catch (err) {
      if (manual) showToast(err.message || "Update check failed");
    }
  }

  function startAppUpdateDownload() {
    const info = getInstalledVersionInfo();
    const apkUrl = pickBestApkUrl(latestUpdateInfo?.assets, info.abi);
    if (window.AuraFitNative?.downloadAndInstallUpdate) {
      if ($("#download-update-btn")) $("#download-update-btn").disabled = true;
      if ($("#banner-update-btn")) $("#banner-update-btn").disabled = true;
      $("#update-progress-wrap")?.classList.remove("hidden");
      window.AuraFitNative.downloadAndInstallUpdate(apkUrl);
      return;
    }
    const a = document.createElement("a");
    a.href = apkUrl;
    a.target = "_blank";
    a.rel = "noopener";
    a.click();
    showToast("Downloading latest Android APK...");
  }

  function bindUpdateEvents() {
    $("#check-update-btn")?.addEventListener("click", () => checkForAppUpdates(true));
    $("#download-update-btn")?.addEventListener("click", startAppUpdateDownload);
    $("#banner-update-btn")?.addEventListener("click", startAppUpdateDownload);
    $("#banner-update-dismiss")?.addEventListener("click", () =>
      $("#update-available-banner")?.classList.add("hidden")
    );
  }

  // -------------------------
  // Admin Dashboard (Users Directory)
  // -------------------------

  async function loadAdminUsers() {
    if (!state.user?.is_admin || state.user?.is_guest) return;
    const listEl = $("#admin-users-list");
    if (!listEl) return;
    const q = $("#admin-search-input")?.value.trim() || "";
    const flt = $("#admin-role-filter")?.value || "all";
    try {
      const data = await api(`/api/admin/users?q=${encodeURIComponent(q)}&filter=${encodeURIComponent(flt)}`);
      const st = data.stats || {};
      if ($("#admin-total-users")) $("#admin-total-users").textContent = st.total_users ?? 0;
      if ($("#admin-perm-users")) $("#admin-perm-users").textContent = st.permanent_users ?? 0;
      if ($("#admin-guest-users")) $("#admin-guest-users").textContent = st.guest_users ?? 0;
      if ($("#admin-active-sessions")) $("#admin-active-sessions").textContent = st.active_sessions ?? 0;

      const users = data.users || [];
      if (!users.length) {
        listEl.innerHTML = `<p class="muted">No matching users found.</p>`;
        return;
      }
      listEl.innerHTML = users
        .map((u) => {
          const role = u.is_admin ? "Admin" : u.is_guest ? "Guest (24h)" : "User";
          const isMe = u.id === state.user?.id;
          return `
            <div class="admin-user-card">
              <div class="admin-user-top">
                <div>
                  <strong>${escapeHtml(u.name)}</strong> ${isMe ? `<span class="badge-pill">You</span>` : ""}
                  <div class="muted">${escapeHtml(u.email)}</div>
                </div>
                <span class="badge-pill">${role}</span>
              </div>
              <div class="admin-meta-row num">
                <span>BMI ${u.bmi} (${escapeHtml(u.bmi_category)})</span>
                <span>Goal: ${escapeHtml(u.goal)} (${u.daily_calories} kcal)</span>
                <span>Meals: ${u.food_count}</span>
                <span>Workouts: ${u.workout_count}</span>
                <span>Sessions: ${u.active_sessions} (${escapeHtml(u.platforms)})</span>
                <span>Joined: ${new Date(u.created_at).toLocaleDateString()}</span>
              </div>
              ${isMe ? "" : `
                <div class="btn-group">
                  ${u.is_guest ? "" : `<button type="button" class="btn btn-outline btn-xs" data-admin-role="${u.id}">${u.is_admin ? "Remove Admin" : "Make Admin"}</button>`}
                  <button type="button" class="btn btn-outline btn-xs" data-admin-revoke="${u.id}">Revoke Sessions</button>
                  <button type="button" class="btn btn-ghost btn-xs" data-admin-del="${u.id}">Delete</button>
                </div>
              `}
            </div>`;
        })
        .join("");

      listEl.querySelectorAll("[data-admin-role]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await api(`/api/admin/users/${btn.dataset.adminRole}/toggle-admin`, { method: "POST" });
          showToast("Updated user role");
          loadAdminUsers();
        });
      });
      listEl.querySelectorAll("[data-admin-revoke]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const r = await api(`/api/admin/users/${btn.dataset.adminRevoke}/revoke`, { method: "POST" });
          showToast(`Revoked ${r.revoked || 0} active session(s)`);
          loadAdminUsers();
        });
      });
      listEl.querySelectorAll("[data-admin-del]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          if (!confirm("Delete this user and all their logs?")) return;
          await api(`/api/admin/users/${btn.dataset.adminDel}`, { method: "DELETE" });
          showToast("User deleted");
          loadAdminUsers();
        });
      });
    } catch (err) {
      listEl.innerHTML = `<p class="error-text">${escapeHtml(err.message)}</p>`;
    }
  }

  function bindAdminEvents() {
    $("#account-admin-btn")?.addEventListener("click", () => switchView("admin"));
    $("#admin-refresh-btn")?.addEventListener("click", loadAdminUsers);
    $("#admin-search-input")?.addEventListener("input", loadAdminUsers);
    $("#admin-role-filter")?.addEventListener("change", loadAdminUsers);
  }

  document.addEventListener("DOMContentLoaded", () => {
    try {
      initTheme();
      initPWA();
      bindAuth();
      bindAppEvents();
    } catch (err) {
      console.error("AuraFit init error:", err);
      $("#auth-view")?.classList.remove("hidden");
    }
    initSession();
  });
})();
