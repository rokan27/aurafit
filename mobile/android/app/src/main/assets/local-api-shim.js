(function () {
  if (location.protocol !== "file:") return;

  const DB_KEY = "aurafit_offline_db_v4";
  const UNIT_GRAMS = { g: 1, kg: 1000, ml: 1, l: 1000, oz: 28.3495, tbsp: 15, tsp: 5, cup: 200, katori: 150, glass: 250 };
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
  const MICRO_COLS = [
    "vitamin_a_mcg", "vitamin_c_mg", "vitamin_d_mcg", "vitamin_e_mg", "vitamin_k_mcg",
    "vitamin_b1_mg", "vitamin_b2_mg", "vitamin_b3_mg", "vitamin_b6_mg", "vitamin_b9_mcg",
    "vitamin_b12_mcg", "iron_mg", "calcium_mg", "magnesium_mg", "zinc_mg", "potassium_mg",
    "sodium_mg", "phosphorus_mg", "selenium_mcg", "sugar_g", "caffeine_mg", "cholesterol_mg",
    "saturated_fat_g"
  ];
  const RDA = {
    vitamin_a_mcg: [900, "mcg", "Vitamin A", null, "goal"],
    vitamin_c_mg: [90, "mg", "Vitamin C", 2000, "goal"],
    vitamin_d_mcg: [15, "mcg", "Vitamin D", 100, "goal"],
    vitamin_e_mg: [15, "mg", "Vitamin E", 1000, "goal"],
    vitamin_k_mcg: [120, "mcg", "Vitamin K", null, "goal"],
    vitamin_b1_mg: [1.2, "mg", "Vitamin B1", null, "goal"],
    vitamin_b2_mg: [1.3, "mg", "Vitamin B2", null, "goal"],
    vitamin_b3_mg: [16, "mg", "Vitamin B3", 35, "goal"],
    vitamin_b6_mg: [1.7, "mg", "Vitamin B6", 100, "goal"],
    vitamin_b9_mcg: [400, "mcg", "Folate (B9)", 1000, "goal"],
    vitamin_b12_mcg: [2.4, "mcg", "Vitamin B12", null, "goal"],
    iron_mg: [18, "mg", "Iron", 45, "goal"],
    calcium_mg: [1000, "mg", "Calcium", 2500, "goal"],
    magnesium_mg: [400, "mg", "Magnesium", null, "goal"],
    zinc_mg: [11, "mg", "Zinc", 40, "goal"],
    potassium_mg: [3500, "mg", "Potassium", null, "goal"],
    sodium_mg: [2300, "mg", "Sodium", 2300, "max"],
    phosphorus_mg: [700, "mg", "Phosphorus", 4000, "goal"],
    selenium_mcg: [55, "mcg", "Selenium", 400, "goal"],
    sugar_g: [50, "g", "Added/Total Sugar", 50, "max"],
    caffeine_mg: [400, "mg", "Caffeine", 400, "max"],
    cholesterol_mg: [300, "mg", "Cholesterol", 300, "max"],
    saturated_fat_g: [22, "g", "Saturated Fat", 22, "max"],
  };

  function todayIso(offsetDays = 0) {
    const d = new Date();
    d.setDate(d.getDate() + offsetDays);
    return d.toISOString().slice(0, 10);
  }

  function calcTargets(age, gender, height, weight, activity, goal) {
    const base = 10 * weight + 6.25 * height - 5 * age;
    const bmr = base + (gender === "male" ? 5 : gender === "female" ? -161 : -78);
    const mult = { sedentary: 1.2, light: 1.375, moderate: 1.55, active: 1.725, athlete: 1.9 }[activity] || 1.55;
    const off = { lose: -450, lean_lose: -250, maintain: 0, gain: 300 }[goal] ?? 0;
    const daily_calories = Math.max(1200, Math.round(bmr * mult + off));
    const pPerKg = ["lose", "lean_lose", "gain"].includes(goal) ? 1.9 : 1.6;
    const protein_g = Math.max(60, Math.round(weight * pPerKg));
    const fat_g = Math.max(35, Math.round((daily_calories * 0.27) / 9));
    const carbs_g = Math.round(Math.max(200, daily_calories - (protein_g * 4 + fat_g * 9)) / 4);
    const water_ml_target = Math.round(weight * 35);
    return { daily_calories, protein_g, carbs_g, fat_g, water_ml_target };
  }

  function calcBmi(height_cm, weight_kg) {
    const h = Math.max(0.8, (Number(height_cm) || 170) / 100);
    const w = Math.max(25, Number(weight_kg) || 70);
    const bmi = Math.round((w / (h * h)) * 10) / 10;
    const bmi_category = bmi < 18.5 ? "Underweight" : bmi < 25 ? "Normal" : bmi < 30 ? "Overweight" : "Obese";
    return {
      bmi,
      bmi_category,
      healthy_weight_min_kg: Math.round(18.5 * h * h * 10) / 10,
      healthy_weight_max_kg: Math.round(24.9 * h * h * 10) / 10,
    };
  }

  function loadStore() {
    const raw = localStorage.getItem(DB_KEY) || localStorage.getItem("aurafit_offline_db_v3") || localStorage.getItem("aurafit_offline_db_v2");
    if (raw) {
      try {
        const parsed = JSON.parse(raw);
        if (!parsed.recent_searches) parsed.recent_searches = [];
        if (!parsed.read_notifs) parsed.read_notifs = {};
        return parsed;
      } catch {}
    }
    const seed = {
      nextId: 100,
      users: [],
      sessions: {},
      profiles: {},
      food_logs: [],
      recent_searches: [],
      metrics: [],
      wearables: [],
      workouts: [],
      measurements: [],
      recipes: [],
      challenges: [
        { id: 1, title: "10K Daily Steps Streak", metric: "steps", target_value: 70000, invite_code: "STEPS70K", joined: [] }
      ],
      reports: [],
      read_notifs: {}
    };
    localStorage.setItem(DB_KEY, JSON.stringify(seed));
    return seed;
  }

  function saveStore(st) {
    localStorage.setItem(DB_KEY, JSON.stringify(st));
  }

  function jsonRes(obj, status = 200) {
    return new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json" } });
  }

  function getUser(st, headers) {
    const auth = (headers && (headers.Authorization || headers.authorization)) || "";
    const tok = auth.startsWith("Bearer ") ? auth.slice(7).trim() : "";
    const sess = st.sessions[tok];
    if (!sess) return null;
    const u = st.users.find((x) => x.id === sess.user_id);
    if (!u) return null;
    if (u.is_guest && sess.created_at && (Date.now() - new Date(sess.created_at).getTime()) > 24 * 3600 * 1000) {
      delete st.sessions[tok];
      saveStore(st);
      return null;
    }
    sess.last_seen = new Date().toISOString();
    return { user: u, sess, token: tok };
  }

  function sanitizeProf(prof) {
    const prefs = { ...DEFAULT_PREFS, ...(prof.preferences || {}) };
    return {
      ...prof,
      dietary_preference: prof.dietary_preference || "omnivore",
      allergies: prof.allergies || "",
      avatar_data: prof.avatar_data || "",
      consent_analytics: prof.consent_analytics !== false,
      consent_notifications: prof.consent_notifications !== false,
      preferences: prefs,
      units: prefs.unit_system,
      ...calcBmi(prof.height_cm, prof.weight_kg),
    };
  }

  function matchAllergens(item, algCsv) {
    const terms = String(algCsv || "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
    if (!terms.length) return [];
    const hay = `${item.name || item.food_name || ""} ${item.ingredients || ""} ${item.food_group || ""} ${item.aliases || ""}`.toLowerCase();
    return terms.filter((t) => hay.includes(t));
  }

  function calcIngredientScale(ing) {
    if (ing.amount != null && ing.unit) {
      const amt = Math.max(0, Number(ing.amount || 0));
      const u = String(ing.unit).toLowerCase();
      const baseG = Math.max(1, Number(ing.base_grams || ing.serving_grams || 100));
      if (["piece", "pieces", "pc", "pcs", "serving", "servings", "unit", "pack"].includes(u)) return amt;
      if (UNIT_GRAMS[u]) return (amt * UNIT_GRAMS[u]) / baseG;
      return amt;
    }
    return Math.max(0, Number(ing.qty || 1));
  }

  function computeRecipeNutrition(ingredients, servings) {
    const div = Math.max(1, Number(servings || 1));
    const keys = ["calories", "protein_g", "carbs_g", "fat_g", "fiber_g", ...MICRO_COLS];
    const sum = {};
    keys.forEach((k) => { sum[k] = 0; });
    const normIngs = (ingredients || []).map((ing) => {
      const sc = calcIngredientScale(ing);
      const baseG = Math.max(1, Number(ing.base_grams || ing.serving_grams || 100));
      keys.forEach((k) => { sum[k] += Number(ing[k] || 0) * sc; });
      return {
        ...ing,
        base_grams: baseG,
        amount: ing.amount != null ? Number(ing.amount) : Math.round(sc * baseG * 10) / 10,
        unit: ing.unit || "g",
        qty: sc,
        scaled_calories: Math.round(Number(ing.calories || 0) * sc),
      };
    });
    const total = { calories: Math.round(sum.calories) };
    const per = { calories: Math.round(sum.calories / div) };
    keys.filter((k) => k !== "calories").forEach((k) => {
      total[k] = Math.round(sum[k] * 10) / 10;
      per[k] = Math.round((sum[k] / div) * 10) / 10;
    });
    return { total, per, normIngs };
  }

  function buildOffProduct(p, offHost) {
    const name = (p.product_name || "").trim();
    if (!name) return null;
    const n = p.nutriments || {};
    const kcal = Math.round(Number(n["energy-kcal_100g"] || 0));
    const prot = Math.round(Number(n.proteins_100g || 0) * 10) / 10;
    const carbs = Math.round(Number(n.carbohydrates_100g || 0) * 10) / 10;
    const fat = Math.round(Number(n.fat_100g || 0) * 10) / 10;
    if (kcal <= 0 && prot <= 0 && carbs <= 0 && fat <= 0) return null;
    const brand = (p.brands || "").split(",")[0].trim();
    const label = brand && !name.toLowerCase().includes(brand.toLowerCase()) ? `${name} (${brand})` : name;
    const rawText = `${p.quantity || ""} ${p.serving_size || ""} ${name}`.toLowerCase();
    const isLiquid = /(\d+\s*(ltr|litre|liter|ml|l)\b|\bmilk\b|\blassi\b|\bchaas\b|\bjuice\b|\bcoffee\b|\btea\b)/.test(rawText);
    return {
      name: label,
      serving: isLiquid ? "100 ml" : "100 g",
      serving_grams: 100,
      package_serving: p.serving_size || p.quantity || "",
      cuisine: offHost.startsWith("in.") ? "indian" : "packaged",
      food_group: isLiquid ? "beverages" : "packaged",
      calories: kcal, protein_g: prot, carbs_g: carbs, fat_g: fat,
      fiber_g: Math.round(Number(n.fiber_100g || 0) * 10) / 10,
      sugar_g: Math.round(Number(n.sugars_100g || 0) * 10) / 10,
      sodium_mg: Math.round(Number(n.sodium_100g || 0) * 1000),
      barcode: p.code || "",
      source: offHost.startsWith("in.") ? "openfoodfacts_in" : "openfoodfacts",
      verification: "external_off",
      verification_label: offHost.startsWith("in.") ? "Open Food Facts IN" : "Open Food Facts",
      verified: false,
    };
  }

  const syn = {
    panner: "paneer", panir: "paneer", paner: "paneer", pneer: "paneer",
    sabji: "sabzi", subji: "sabzi", subzi: "sabzi", bhaji: "sabzi",
    alu: "aloo", aaloo: "aloo", batata: "aloo", daal: "dal", dahl: "dal",
    rotis: "roti", chapati: "roti", chapathi: "roti", phulka: "roti",
    parantha: "paratha", parotta: "paratha", pratha: "paratha",
    chawal: "rice", chaval: "rice", bhat: "rice", chhole: "chole", chana: "chickpeas",
    curd: "dahi", yogurt: "dahi", doodh: "milk", dudh: "milk",
    anda: "egg", ande: "egg", omelet: "omelette", murgh: "chicken",
    murg: "chicken", chiken: "chicken", biriyani: "biryani", pulav: "pulao", pau: "pav",
    pao: "pav", khichadi: "khichdi", bhujiya: "bhujia", tea: "chai", kela: "banana",
    chaas: "buttermilk", mattha: "buttermilk", taak: "buttermilk", wada: "vada", chowmein: "noodles"
  };
  const stop = new Set(["ki", "ka", "ke", "wali", "wala", "with", "and", "or", "in", "the", "of", "a", "an"]);
  const tok = (txt) => (String(txt || "").toLowerCase().match(/[a-z0-9]+/g) || []).filter((w) => !stop.has(w)).map((w) => syn[w] || w);
  const bigramSim = (a, b) => {
    if (a === b) return 1;
    if (a.length < 2 || b.length < 2) return 0;
    const bg = (s) => { const m = new Map(); for (let i = 0; i < s.length - 1; i++) { const g = s.slice(i, i + 2); m.set(g, (m.get(g) || 0) + 1); } return m; };
    const ma = bg(a), mb = bg(b);
    let inter = 0;
    ma.forEach((v, k) => { if (mb.has(k)) inter += Math.min(v, mb.get(k)); });
    return (2 * inter) / ((a.length - 1) + (b.length - 1));
  };
  const scoreFood = (f, qTokens, qRaw) => {
    if (!qTokens.length) return 1;
    const nm = (f.name || f.food_name || "").toLowerCase();
    if (qRaw && nm.includes(qRaw)) return nm.startsWith(qRaw) ? 120 : 100;
    const hayTokens = tok(`${nm} ${f.cuisine || ""} ${f.food_group || ""} ${(f.region || "").replace(/_/g, " ")} ${f.serving || ""} ${f.ingredients || ""} ${f.aliases || ""}`);
    let sc = 0, mCnt = 0;
    for (const qt of qTokens) {
      if (hayTokens.some((ht) => ht.includes(qt))) { sc += 36; mCnt++; }
      else {
        const best = hayTokens.reduce((mx, ht) => Math.max(mx, bigramSim(qt, ht)), 0);
        if (best >= 0.58) { sc += best * 28; mCnt++; }
      }
    }
    if (mCnt === qTokens.length) sc += 38;
    return sc;
  };

  const origFetch = window.fetch.bind(window);
  window.fetch = async function (input, init = {}) {
    const urlStr = typeof input === "string" ? input : input.url;
    const url = new URL(urlStr, "http://offline.aurafit/");
    if (!url.pathname.startsWith("/api/")) {
      return origFetch(input, init);
    }

    const method = (init.method || "GET").toUpperCase();
    const body = init.body && typeof init.body === "string" ? JSON.parse(init.body) : {};
    const st = loadStore();
    const path = url.pathname;

    if (path === "/api/auth/register" && method === "POST") {
      const email = (body.email || "").trim().toLowerCase();
      if (!email || !email.includes("@")) return jsonRes({ error: "Valid email is required" }, 400);
      if ((body.password || "").length < 6) return jsonRes({ error: "Password must be at least 6 characters" }, 400);
      if (st.users.some((u) => u.email === email)) return jsonRes({ error: "An account with this email already exists" }, 409);
      const id = ++st.nextId;
      const isAdmin = st.users.filter((u) => !u.is_guest && u.is_admin).length === 0;
      const userObj = { id, email, name: (body.name || "Athlete").trim().slice(0, 60), password: body.password, is_admin: isAdmin, is_guest: false, created_at: new Date().toISOString() };
      st.users.push(userObj);
      const t = calcTargets(22, "male", 172, 70, "moderate", "maintain");
      st.profiles[id] = {
        user_id: id, age: 22, gender: "male", height_cm: 172, weight_kg: 70, target_weight_kg: 68,
        activity_level: "moderate", goal: "maintain", ...t, steps_target: 9000, fasting_start_iso: "",
        fasting_goal_hours: 16, onboarding_completed: false, dietary_preference: "omnivore", allergies: "",
        avatar_data: "", consent_analytics: true, consent_notifications: true, preferences: { ...DEFAULT_PREFS },
      };
      const token = "offline_" + id + "_" + Date.now();
      st.sessions[token] = { user_id: id, device_name: body.device_name || "Android Device", platform: "android", created_at: new Date().toISOString(), last_seen: new Date().toISOString() };
      saveStore(st);
      return jsonRes({ token, user: { id, email, name: userObj.name, is_admin: isAdmin, is_guest: false }, profile: sanitizeProf(st.profiles[id]), onboarding_completed: false }, 201);
    }

    if (path === "/api/auth/guest" && method === "POST") {
      const id = ++st.nextId;
      const randTag = Math.random().toString(36).slice(2, 7).toUpperCase();
      const userObj = { id, email: `guest_${randTag.toLowerCase()}@guest.aurafit.local`, name: `Guest ${randTag}`, password: "", is_admin: false, is_guest: true, created_at: new Date().toISOString() };
      st.users.push(userObj);
      const t = calcTargets(22, "male", 172, 70, "moderate", "maintain");
      st.profiles[id] = {
        user_id: id, age: 22, gender: "male", height_cm: 172, weight_kg: 70, target_weight_kg: 68,
        activity_level: "moderate", goal: "maintain", ...t, steps_target: 9000, fasting_start_iso: "",
        fasting_goal_hours: 16, onboarding_completed: false, dietary_preference: "omnivore", allergies: "",
        avatar_data: "", consent_analytics: true, consent_notifications: true, preferences: { ...DEFAULT_PREFS },
      };
      const token = "guest_" + id + "_" + Date.now();
      st.sessions[token] = { user_id: id, device_name: body.device_name || "Android Guest", platform: "android", created_at: new Date().toISOString(), last_seen: new Date().toISOString() };
      saveStore(st);
      return jsonRes({ token, user: { id, email: userObj.email, name: userObj.name, is_admin: false, is_guest: true }, profile: sanitizeProf(st.profiles[id]), onboarding_completed: false }, 201);
    }

    if (path === "/api/auth/login" && method === "POST") {
      const email = (body.email || "").trim().toLowerCase();
      const u = st.users.find((x) => !x.is_guest && x.email === email && x.password === body.password);
      if (!u) return jsonRes({ error: "Invalid email or password" }, 401);
      const token = "offline_" + u.id + "_" + Date.now();
      st.sessions[token] = { user_id: u.id, device_name: body.device_name || "Android Device", platform: "android", created_at: new Date().toISOString(), last_seen: new Date().toISOString() };
      saveStore(st);
      const prof = st.profiles[u.id] || {};
      return jsonRes({ token, user: { id: u.id, email: u.email, name: u.name, is_admin: Boolean(u.is_admin), is_guest: Boolean(u.is_guest) }, profile: sanitizeProf(prof), onboarding_completed: prof.onboarding_completed !== false });
    }

    if (path === "/api/auth/request-reset" || path === "/api/auth/confirm-reset") {
      return jsonRes({ error: "Connect a sync server in Settings to reset cloud account passwords." }, 400);
    }

    const auth = getUser(st, init.headers);
    if (!auth) return jsonRes({ error: "Authentication required" }, 401);
    const uid = auth.user.id;
    const prof = st.profiles[uid];
    if (!prof.preferences) prof.preferences = { ...DEFAULT_PREFS };

    if (path === "/api/auth/me") {
      saveStore(st);
      return jsonRes({ user: { id: uid, email: auth.user.email, name: auth.user.name, is_admin: Boolean(auth.user.is_admin), is_guest: Boolean(auth.user.is_guest), email_verified: true, mfa_enabled: false }, device: auth.sess, profile: sanitizeProf(prof), onboarding_completed: prof.onboarding_completed !== false });
    }
    if (path === "/api/auth/account" && method === "DELETE") {
      if (body.confirm !== "DELETE") return jsonRes({ error: 'Type "DELETE" to confirm deletion' }, 400);
      st.users = st.users.filter((x) => x.id !== uid);
      delete st.profiles[uid];
      st.food_logs = st.food_logs.filter((x) => x.user_id !== uid);
      st.recipes = st.recipes.filter((x) => x.user_id !== uid);
      Object.keys(st.sessions).forEach((k) => { if (st.sessions[k].user_id === uid) delete st.sessions[k]; });
      saveStore(st);
      return jsonRes({ ok: true, deleted: true });
    }
    if (path.startsWith("/api/auth/mfa/") || path.startsWith("/api/auth/verify-email/")) {
      return jsonRes({ error: "Email verification & server 2FA require an online Sync Server connection." }, 400);
    }
    if (path === "/api/auth/upgrade-guest" && method === "POST") {
      if (!auth.user.is_guest) return jsonRes({ error: "Account is already permanent" }, 400);
      const email = (body.email || "").trim().toLowerCase();
      if (!email || !email.includes("@")) return jsonRes({ error: "Valid email is required" }, 400);
      if ((body.password || "").length < 6) return jsonRes({ error: "Password must be at least 6 characters" }, 400);
      if (st.users.some((u) => u.id !== uid && u.email === email)) return jsonRes({ error: "Email already in use" }, 409);
      auth.user.email = email;
      auth.user.name = (body.name || auth.user.name).trim().slice(0, 60);
      auth.user.password = body.password;
      auth.user.is_guest = false;
      if (st.users.filter((u) => !u.is_guest && u.is_admin).length === 0) auth.user.is_admin = true;
      saveStore(st);
      return jsonRes({ user: { id: uid, email: auth.user.email, name: auth.user.name, is_admin: Boolean(auth.user.is_admin), is_guest: false } });
    }
    if (path === "/api/auth/logout") { delete st.sessions[auth.token]; saveStore(st); return jsonRes({ ok: true }); }
    if (path === "/api/auth/logout-all") { Object.keys(st.sessions).forEach((k) => { if (st.sessions[k].user_id === uid) delete st.sessions[k]; }); saveStore(st); return jsonRes({ ok: true }); }
    if (path === "/api/network-info") return jsonRes({ lan_url: "Standalone Offline Mode (Tap Switch Server in Settings)" });
    if (path === "/api/sync/status") return jsonRes({ server_time: new Date().toISOString(), last_updated: new Date().toISOString(), connected_devices: 1 });

    if (path === "/api/settings") {
      if (method === "PUT") {
        const inc = body.preferences || body;
        prof.preferences = { ...DEFAULT_PREFS, ...prof.preferences, ...inc };
        saveStore(st);
      }
      return jsonRes({ preferences: { ...DEFAULT_PREFS, ...prof.preferences }, profile: sanitizeProf(prof) });
    }

    if (path === "/api/profile") {
      if (method === "PUT") {
        Object.assign(prof, {
          age: Number(body.age ?? prof.age), gender: body.gender || prof.gender, height_cm: Number(body.height_cm ?? prof.height_cm),
          weight_kg: Number(body.weight_kg ?? prof.weight_kg), target_weight_kg: Number(body.target_weight_kg ?? prof.target_weight_kg),
          activity_level: body.activity_level || prof.activity_level, goal: body.goal || prof.goal,
          steps_target: Number(body.steps_target ?? prof.steps_target),
          fasting_goal_hours: Number(body.fasting_goal_hours ?? prof.fasting_goal_hours ?? 16),
          dietary_preference: body.dietary_preference || prof.dietary_preference || "omnivore",
          allergies: body.allergies !== undefined ? String(body.allergies) : (prof.allergies || ""),
          avatar_data: body.avatar_data !== undefined ? String(body.avatar_data) : (prof.avatar_data || ""),
          consent_analytics: body.consent_analytics !== undefined ? Boolean(body.consent_analytics) : (prof.consent_analytics !== false),
          consent_notifications: body.consent_notifications !== undefined ? Boolean(body.consent_notifications) : (prof.consent_notifications !== false),
          onboarding_completed: body.onboarding_completed === false ? prof.onboarding_completed : true,
        });
        if (body.preferences) prof.preferences = { ...DEFAULT_PREFS, ...prof.preferences, ...body.preferences };
        if (body.name) auth.user.name = String(body.name).trim();
        if (body.recalculate !== false) {
          Object.assign(prof, calcTargets(prof.age, prof.gender, prof.height_cm, prof.weight_kg, prof.activity_level, prof.goal));
        } else {
          if (body.daily_calories) prof.daily_calories = Number(body.daily_calories);
          if (body.protein_g) prof.protein_g = Number(body.protein_g);
          if (body.carbs_g) prof.carbs_g = Number(body.carbs_g);
          if (body.fat_g) prof.fat_g = Number(body.fat_g);
          if (body.water_ml_target) prof.water_ml_target = Number(body.water_ml_target);
        }
        saveStore(st);
      }
      return jsonRes({ profile: sanitizeProf(prof) });
    }

    if (path === "/api/fasting" && method === "POST") {
      prof.fasting_start_iso = body.action === "stop" ? "" : new Date().toISOString();
      if (body.goal_hours) prof.fasting_goal_hours = Number(body.goal_hours);
      saveStore(st);
      return jsonRes({ fasting_start_iso: prof.fasting_start_iso, fasting_goal_hours: prof.fasting_goal_hours });
    }

    if (path === "/api/foods/suggestions") {
      const q = (url.searchParams.get("q") || "").trim().toLowerCase();
      const qTokens = tok(q);
      const sugs = (window.AURAFIT_CURATED_FOODS || [])
        .map((f) => ({ name: f.name, cuisine: f.cuisine || "global", calories: f.calories, serving: f.serving, score: scoreFood(f, qTokens, q) }))
        .filter((x) => x.score > 0)
        .sort((a, b) => b.score - a.score)
        .slice(0, 8);
      return jsonRes({ suggestions: sugs });
    }

    if (path === "/api/foods/recent") {
      if (method === "DELETE") {
        st.recent_searches = st.recent_searches.filter((x) => x.user_id !== uid);
        saveStore(st);
        return jsonRes({ ok: true, recent_searches: [] });
      }
      const recents = st.recent_searches.filter((x) => x.user_id === uid).slice(0, 10).map((x) => x.query);
      return jsonRes({ recent_searches: recents, frequent_foods: [] });
    }

    if (path === "/api/foods/search") {
      const q = (url.searchParams.get("q") || "").trim().toLowerCase();
      const cuisine = (url.searchParams.get("cuisine") || "all").toLowerCase();
      const region = (url.searchParams.get("region") || "all").toLowerCase();
      const foodGroup = (url.searchParams.get("food_group") || "all").toLowerCase();
      const sortBy = (url.searchParams.get("sort") || "relevance").toLowerCase();
      const allowOnline = url.searchParams.get("online") === "1" && prof.preferences.online_search_enabled !== false;

      if (q.length >= 2) {
        st.recent_searches = [{ user_id: uid, query: q }, ...st.recent_searches.filter((x) => !(x.user_id === uid && x.query === q))].slice(0, 12);
        saveStore(st);
      }

      const qTokens = tok(q);
      const filterLocal = (relaxed) => (window.AURAFIT_CURATED_FOODS || []).map((f) => {
        if (!relaxed && cuisine !== "all" && (f.cuisine || "global") !== cuisine) return null;
        if (!relaxed && region !== "all" && (f.region || "") !== region) return null;
        if (foodGroup !== "all" && (f.food_group || "mains") !== foodGroup) return null;
        const rel = scoreFood(f, qTokens, q);
        if (qTokens.length && rel <= 0) return null;
        return { ...f, name: f.name || f.food_name, _rel: rel, verified: true, verification: "verified_curated", verification_label: "Verified Curated", source: f.cuisine || "curated" };
      }).filter(Boolean);

      let localMatches = filterLocal(false);
      if (!localMatches.length && qTokens.length) localMatches = filterLocal(true);

      let remoteMatches = [];
      const extQ = qTokens.length ? qTokens.join(" ") : q;
      if (allowOnline && extQ.length >= 2 && navigator.onLine !== false) {
        const offHost = cuisine === "indian" ? "in.openfoodfacts.org" : "world.openfoodfacts.org";
        const fetchT = (u) => { const c = new AbortController(); const tid = setTimeout(() => c.abort(), 3500); return origFetch(u, { signal: c.signal }).finally(() => clearTimeout(tid)); };
        const [offRes] = await Promise.allSettled([fetchT(`https://${offHost}/cgi/search.pl?search_terms=${encodeURIComponent(extQ)}&search_simple=1&action=process&json=1&page_size=8&fields=product_name,brands,serving_size,quantity,nutriments,code`)]);
        if (offRes.status === "fulfilled" && offRes.value.ok) {
          try { const oj = await offRes.value.json(); remoteMatches.push(...(oj.products || []).map((p) => buildOffProduct(p, offHost)).filter(Boolean)); } catch {}
        }
      }

      let combined = localMatches.concat(remoteMatches).map((item) => ({
        ...item,
        allergen_warnings: matchAllergens(item, prof.allergies),
      }));
      if (sortBy === "protein_desc") combined.sort((a, b) => Number(b.protein_g || 0) - Number(a.protein_g || 0));
      else if (sortBy === "calories_asc") combined.sort((a, b) => Number(a.calories || 0) - Number(b.calories || 0));
      else if (sortBy === "name_asc") combined.sort((a, b) => String(a.name || "").localeCompare(String(b.name || "")));
      else if (sortBy === "indian_first") combined.sort((a, b) => (Number(b._rel || 0) - Number(a._rel || 0)) || ((a.cuisine === "indian" ? 0 : 1) - (b.cuisine === "indian" ? 0 : 1)));
      else combined.sort((a, b) => Number(b._rel || 0) - Number(a._rel || 0));
      return jsonRes({ results: combined.slice(0, 35).map(({ _rel, ...r }) => r), source: remoteMatches.length ? "hybrid" : "curated" });
    }

    if (path.startsWith("/api/foods/barcode/")) {
      const code = path.split("/").pop().replace(/\D/g, "");
      const local = (window.AURAFIT_CURATED_FOODS || []).find((f) => f.barcode === code);
      if (local) return jsonRes({ food: { ...local, verification_label: "Verified Curated", verified: true } });
      return jsonRes({ error: "Barcode not found offline" }, 404);
    }

    if (path === "/api/food-logs" && method === "POST") {
      const entry = { ...body, id: ++st.nextId, user_id: uid, log_date: body.log_date || todayIso(0), is_favorite: 0 };
      st.food_logs.unshift(entry);
      saveStore(st);
      return jsonRes({ food_log: entry }, 201);
    }
    if (path.startsWith("/api/food-logs/") && method === "DELETE") {
      const id = Number(path.split("/").pop());
      st.food_logs = st.food_logs.filter((f) => !(f.id === id && f.user_id === uid));
      saveStore(st);
      return jsonRes({ ok: true });
    }
    if (path.startsWith("/api/food-logs/") && method === "PATCH") {
      const id = Number(path.split("/").pop());
      const f = st.food_logs.find((x) => x.id === id && x.user_id === uid);
      if (f) {
        if (body.scale) {
          const k = Number(body.scale);
          ["calories", "protein_g", "carbs_g", "fat_g", "fiber_g", ...MICRO_COLS].forEach((c) => { if (f[c] != null) f[c] = Math.round(Number(f[c]) * k * 10) / 10; });
          f.calories = Math.round(f.calories || 0);
        }
        if (body.serving) f.serving = body.serving;
        if (body.meal_type) f.meal_type = body.meal_type;
        saveStore(st);
      }
      return jsonRes({ food_log: f });
    }
    if (path.endsWith("/favorite") && method === "POST") {
      const id = Number(path.split("/")[3]);
      const f = st.food_logs.find((x) => x.id === id && x.user_id === uid);
      if (f) f.is_favorite = f.is_favorite ? 0 : 1;
      saveStore(st);
      return jsonRes({ is_favorite: Boolean(f?.is_favorite) });
    }

    if (path === "/api/metrics" && method === "PUT") {
      const d = body.log_date || todayIso(0);
      let m = st.metrics.find((x) => x.user_id === uid && x.log_date === d);
      if (!m) { m = { user_id: uid, log_date: d, water_ml: 0, weight_kg: prof.weight_kg, mood: "locked_in" }; st.metrics.push(m); }
      const wd = Number(body.add_water_ml || 0);
      if (wd) m.water_ml = Math.max(0, (m.water_ml || 0) + wd);
      if (body.water_ml != null) m.water_ml = Number(body.water_ml);
      if (body.mood) m.mood = String(body.mood).slice(0, 30);
      saveStore(st);
      return jsonRes({ metrics: m });
    }

    if (path === "/api/wearable" && method === "PUT") {
      const d = body.log_date || todayIso(0);
      let w = st.wearables.find((x) => x.user_id === uid && x.log_date === d);
      if (!w) { w = { user_id: uid, log_date: d }; st.wearables.push(w); }
      Object.assign(w, body);
      saveStore(st);
      return jsonRes({ wearable: w });
    }
    if (path === "/api/wearable/simulate" && method === "POST") {
      const d = body.log_date || todayIso(0);
      const w = { user_id: uid, log_date: d, steps: 9650, active_calories: 415, avg_hr: 78, resting_hr: 57, sleep_hours: 7.6, workout_minutes: 42, workout_type: "HIIT", device_name: "Offline Watch Sim" };
      st.wearables = st.wearables.filter((x) => !(x.user_id === uid && x.log_date === d));
      st.wearables.push(w);
      saveStore(st);
      return jsonRes({ wearable: w });
    }

    if (path === "/api/dashboard") {
      const selDate = url.searchParams.get("date") || todayIso(0);
      const rangeDays = Number(url.searchParams.get("range") || 14);
      const foods = st.food_logs.filter((f) => f.user_id === uid && f.log_date === selDate);
      const totals = {
        calories: foods.reduce((s, f) => s + Number(f.calories || 0), 0),
        protein_g: Math.round(foods.reduce((s, f) => s + Number(f.protein_g || 0), 0) * 10) / 10,
        carbs_g: Math.round(foods.reduce((s, f) => s + Number(f.carbs_g || 0), 0) * 10) / 10,
        fat_g: Math.round(foods.reduce((s, f) => s + Number(f.fat_g || 0), 0) * 10) / 10,
        fiber_g: Math.round(foods.reduce((s, f) => s + Number(f.fiber_g || 0), 0) * 10) / 10,
      };
      const micronutrients = [];
      const exceeded_limits = [];
      for (const col of MICRO_COLS) {
        const [target, unit, label, ul, kind] = RDA[col];
        const value = Math.round(foods.reduce((s, f) => s + Number(f[col] || 0), 0) * 10) / 10;
        totals[col] = value;
        const pct = Math.round((value / Math.max(0.1, target)) * 100);
        const status = ul != null && value > ul ? "over" : (pct >= 80 ? "optimal" : (pct >= 40 ? "moderate" : "low"));
        if (status === "over") exceeded_limits.push({ key: col, label, value, limit: ul, excess: Math.round((value - ul) * 10) / 10, unit, pct, top_sources: [] });
        micronutrients.push({ key: col, label, value, target, upper_limit: ul, unit, kind, status, pct, contributors: [] });
      }
      const dayMeals = { breakfast: 0, lunch: 0, dinner: 0, snack: 0 };
      foods.forEach((f) => { dayMeals[f.meal_type || "snack"] += Number(f.calories || 0); });
      const timeline = [];
      for (let i = rangeDays - 1; i >= 0; i--) {
        const d = todayIso(-i);
        const df = st.food_logs.filter((f) => f.user_id === uid && f.log_date === d);
        const dw = st.wearables.find((w) => w.user_id === uid && w.log_date === d) || {};
        timeline.push({ date: d, label: d.slice(5), calories_in: df.reduce((s, f) => s + Number(f.calories || 0), 0), active_calories: dw.active_calories || 0, steps: dw.steps || 0, avg_hr: dw.avg_hr || 0, weight_kg: prof.weight_kg });
      }
      const heatmap = [];
      for (let i = 27; i >= 0; i--) {
        const d = todayIso(-i);
        const kcal = st.food_logs.filter((f) => f.user_id === uid && f.log_date === d).reduce((s, f) => s + Number(f.calories || 0), 0);
        heatmap.push({ date: d, calories: kcal, level: kcal > 1400 ? 3 : kcal > 500 ? 2 : kcal > 0 ? 1 : 0 });
      }
      return jsonRes({
        selected_date: selDate,
        profile: sanitizeProf(prof),
        totals, week_totals: totals,
        meal_calories: { day: dayMeals, week: dayMeals },
        micronutrients, exceeded_limits, foods,
        favorites: foods.filter((f) => f.is_favorite),
        frequent_foods: [],
        recent_searches: st.recent_searches.filter((x) => x.user_id === uid).slice(0, 8).map((x) => x.query),
        metrics: st.metrics.find((m) => m.user_id === uid && m.log_date === selDate) || { water_ml: 0, weight_kg: prof.weight_kg },
        wearable: st.wearables.find((w) => w.user_id === uid && w.log_date === selDate) || { steps: 0, active_calories: 0, avg_hr: 72, resting_hr: 58, sleep_hours: 7.2, workout_minutes: 0 },
        timeline, heatmap, streak_days: 0,
        devices: [{ device_name: auth.sess.device_name, platform: "android", last_seen: auth.sess.last_seen, is_current: 1 }],
        nutrient_recommendations: []
      });
    }

    if (path === "/api/recipes") {
      if (method === "GET") {
        const q = (url.searchParams.get("q") || "").trim().toLowerCase();
        const cu = (url.searchParams.get("cuisine") || "all").toLowerCase();
        let list = st.recipes.filter((r) => r.user_id === uid);
        if (cu !== "all") list = list.filter((r) => (r.cuisine || "indian").toLowerCase() === cu);
        if (q) list = list.filter((r) => r.recipe_name.toLowerCase().includes(q));
        return jsonRes({ recipes: list });
      }
      if (method === "POST") {
        const { total, per, normIngs } = computeRecipeNutrition(body.ingredients || [], body.servings || 1);
        const rec = {
          id: ++st.nextId, user_id: uid, recipe_name: body.recipe_name || "Custom Recipe",
          description: body.description || "", cuisine: body.cuisine || "indian", meal_type: body.meal_type || "lunch",
          prep_minutes: Number(body.prep_minutes || 10), cook_minutes: Number(body.cook_minutes || 15),
          servings: Math.max(1, Number(body.servings || 1)), instructions: body.instructions || "",
          image_data: body.image_data || "", ingredients: normIngs, total_nutrition: total, per_serving: per,
          times_logged: 0, total_servings_logged: 0, created_at: new Date().toISOString(), updated_at: new Date().toISOString()
        };
        st.recipes.unshift(rec);
        saveStore(st);
        return jsonRes({ recipe: rec }, 201);
      }
    }
    if (path.startsWith("/api/recipes/") && path.endsWith("/duplicate") && method === "POST") {
      const rid = Number(path.split("/")[3]);
      const src = st.recipes.find((r) => r.id === rid && r.user_id === uid);
      if (!src) return jsonRes({ error: "Not found" }, 404);
      const copy = { ...src, id: ++st.nextId, recipe_name: `Copy of ${src.recipe_name}`, times_logged: 0 };
      st.recipes.unshift(copy);
      saveStore(st);
      return jsonRes({ recipe: copy }, 201);
    }
    if (path.startsWith("/api/recipes/") && path.endsWith("/log") && method === "POST") {
      const rid = Number(path.split("/")[3]);
      const rec = st.recipes.find((r) => r.id === rid && r.user_id === uid);
      if (rec) {
        const mult = Number(body.servings_consumed || body.multiplier || 1);
        const ps = rec.per_serving || {};
        st.food_logs.unshift({
          id: ++st.nextId, user_id: uid, log_date: body.log_date || todayIso(0), meal_type: body.meal_type || "lunch",
          food_name: rec.recipe_name, serving: `${mult} serving`, calories: Math.round((ps.calories || 0) * mult),
          protein_g: Math.round((ps.protein_g || 0) * mult * 10) / 10, carbs_g: Math.round((ps.carbs_g || 0) * mult * 10) / 10,
          fat_g: Math.round((ps.fat_g || 0) * mult * 10) / 10, fiber_g: Math.round((ps.fiber_g || 0) * mult * 10) / 10,
          source: "recipe", is_favorite: 0
        });
        rec.times_logged = (rec.times_logged || 0) + 1;
        saveStore(st);
      }
      return jsonRes({ ok: true });
    }
    if (path.startsWith("/api/recipes/") && method === "PUT") {
      const rid = Number(path.split("/").pop());
      const rec = st.recipes.find((r) => r.id === rid && r.user_id === uid);
      if (!rec) return jsonRes({ error: "Not found" }, 404);
      const { total, per, normIngs } = computeRecipeNutrition(body.ingredients || rec.ingredients, body.servings || rec.servings);
      Object.assign(rec, body, { ingredients: normIngs, total_nutrition: total, per_serving: per, updated_at: new Date().toISOString() });
      saveStore(st);
      return jsonRes({ recipe: rec });
    }
    if (path.startsWith("/api/recipes/") && method === "DELETE") {
      const rid = Number(path.split("/").pop());
      st.recipes = st.recipes.filter((r) => !(r.id === rid && r.user_id === uid));
      saveStore(st);
      return jsonRes({ ok: true });
    }

    if (path === "/api/reports/history") return jsonRes({ reports: st.reports });
    if (path === "/api/reports/generate" && method === "POST") {
      const rep = {
        id: ++st.nextId, period_days: Number(body.period_days || 7), engine: "AuraFit Offline Analytics",
        report: { wellness_score: 80, headline: "Offline Tracking Summary", summary: `Logged analytics for ${auth.user.name} (BMI ${calcBmi(prof.height_cm, prof.weight_kg).bmi}).`, action_items: ["Stay consistent daily", "Hydrate thoroughly", "Track gym progress"] }
      };
      st.reports.unshift(rep);
      saveStore(st);
      return jsonRes(rep);
    }
    if (path === "/api/reports/grocery-plan" && method === "POST") {
      return jsonRes({ plan: { plan_title: "Offline Weekly Prep List", daily_targets_summary: `${prof.daily_calories} kcal · ${prof.protein_g}g P`, categories: [{ name: "Staples", items: ["Paneer / Tofu / Eggs", "Oats & Brown Rice", "Moong Dal & Fresh Veg", "Chia & Pumpkin Seeds"] }], meal_prep_ideas: ["Batch prepare dal and protein bowls"] } });
    }

    if (path === "/api/sync/export") {
      return jsonRes({
        exported_at: new Date().toISOString(),
        profile: sanitizeProf(prof),
        food_logs: st.food_logs.filter((f) => f.user_id === uid),
        recipes: st.recipes.filter((r) => r.user_id === uid),
        metrics: st.metrics.filter((m) => m.user_id === uid),
      });
    }
    if (path === "/api/notifications") {
      const readMap = st.read_notifs?.[uid] || {};
      const items = [
        { id: 1, title: "Welcome to FitNetics v5.0", message: "Explore Paper, Cream, OLED & Sage themes, Daily Vibe tracker, Weekly Wrapped & offline search.", is_read: Boolean(readMap[1]) },
      ];
      return jsonRes({ notifications: items, unread_count: items.filter((x) => !x.is_read).length, maintenance_banner: "" });
    }
    if (path.startsWith("/api/notifications/") && path.endsWith("/read") && method === "POST") {
      const nid = Number(path.split("/")[3]);
      if (!st.read_notifs) st.read_notifs = {};
      if (!st.read_notifs[uid]) st.read_notifs[uid] = {};
      st.read_notifs[uid][nid] = true;
      saveStore(st);
      return jsonRes({ ok: true });
    }
    if (path === "/api/app/update-event") return jsonRes({ ok: true });

    if (path === "/api/app/update-check") {
      const curVer = url.searchParams.get("current_version") || "5.1.0";
      const curBuild = Number(url.searchParams.get("current_build") || 20);
      const channel = url.searchParams.get("channel") || "direct_apk";
      const platform = url.searchParams.get("platform") || "android";
      if (channel === "play_store") {
        return jsonRes({
          channel, platform, current_version: curVer, current_build: curBuild,
          latest_version: curVer, latest_build: curBuild, update_available: false,
          is_mandatory: false, release_notes: "Updates for this build are delivered through Google Play.",
          release_url: "https://play.google.com/store/apps/details?id=com.aurafit.mobile", assets: {},
        });
      }
      try {
        const relRes = await origFetch("https://api.github.com/repos/rokan27/aurafit/releases/latest");
        const rel = await relRes.json();
        let latestVer = curVer;
        const m = String(rel.tag_name || rel.name || "").match(/v?(\d+\.\d+\.\d+)/);
        if (m) latestVer = m[1];
        return jsonRes({
          channel, platform, current_version: curVer, current_build: curBuild,
          latest_version: latestVer, latest_build: curBuild,
          release_title: `FitNetics v${latestVer}`,
          release_notes: rel.body || "Performance, theme palettes & recipe builder improvements.",
          update_available: latestVer !== curVer, is_mandatory: false,
          release_url: rel.html_url || "https://github.com/rokan27/aurafit/releases/latest", assets: {},
        });
      } catch {
        return jsonRes({ channel, platform, current_version: curVer, current_build: curBuild, latest_version: curVer, latest_build: curBuild, update_available: false, offline: true, assets: {} });
      }
    }

    return jsonRes({ ok: true, results: [] });
  };
})();
