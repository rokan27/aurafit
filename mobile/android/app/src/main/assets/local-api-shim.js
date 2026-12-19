(function () {
  if (location.protocol !== "file:") return;

  const DB_KEY = "aurafit_offline_db_v1";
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
    const raw = localStorage.getItem(DB_KEY);
    if (raw) {
      try { return JSON.parse(raw); } catch {}
    }
    const demoTargets = calcTargets(21, "male", 174, 72.4, "moderate", "lean_lose");
    const curated = window.AURAFIT_CURATED_FOODS || [];
    const sampleFood = (idx, slot, offset) => {
      const f = curated[idx % Math.max(1, curated.length)] || { name: "Paneer Bhurji", serving: "150 g", calories: 280, protein_g: 18, carbs_g: 6, fat_g: 20, fiber_g: 1 };
      return Object.assign({ id: Math.floor(Math.random() * 1e9), user_id: 1, log_date: todayIso(offset), meal_type: slot, food_name: f.food_name || f.name, source: "curated", is_favorite: offset === 0 ? 1 : 0 }, f);
    };
    const seed = {
      nextId: 100,
      users: [{ id: 1, email: "demo@aurafit.app", name: "Aarav Sharma", password: "demo1234" }],
      sessions: {},
      profiles: {
        1: {
          user_id: 1, age: 21, gender: "male", height_cm: 174, weight_kg: 72.4, target_weight_kg: 68.5,
          activity_level: "moderate", goal: "lean_lose", ...demoTargets, steps_target: 9500,
          fasting_start_iso: "", fasting_goal_hours: 16, onboarding_completed: true, openrouter_model: "meta-llama/llama-3.3-70b-instruct:free"
        }
      },
      food_logs: [sampleFood(0, "breakfast", 0), sampleFood(5, "lunch", 0), sampleFood(4, "dinner", 0)],
      metrics: [{ user_id: 1, log_date: todayIso(0), water_ml: 2000, weight_kg: 72.4, mood: "energized", notes: "" }],
      wearables: [{ user_id: 1, log_date: todayIso(0), steps: 8420, active_calories: 340, avg_hr: 76, resting_hr: 58, sleep_hours: 7.4, workout_minutes: 35, workout_type: "Strength", device_name: "Phone Offline", synced_at: new Date().toISOString() }],
      workouts: [],
      measurements: [],
      recipes: [],
      challenges: [{ id: 1, title: "10K Daily Steps Streak", metric: "steps", target_value: 70000, invite_code: "STEP70K", joined: [1] }],
      reports: []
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
    return u ? { user: u, sess, token: tok } : null;
  }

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
      if (!email || st.users.some((u) => u.email === email)) return jsonRes({ error: "Account exists or invalid email" }, 400);
      const id = ++st.nextId;
      st.users.push({ id, email, name: (body.name || "Athlete").trim(), password: body.password || "" });
      const t = calcTargets(22, "male", 172, 70, "moderate", "maintain");
      st.profiles[id] = { user_id: id, age: 22, gender: "male", height_cm: 172, weight_kg: 70, target_weight_kg: 68, activity_level: "moderate", goal: "maintain", ...t, steps_target: 9000, fasting_start_iso: "", fasting_goal_hours: 16, onboarding_completed: false };
      const token = "offline_" + id + "_" + Date.now();
      st.sessions[token] = { user_id: id, device_name: body.device_name || "Android Offline", platform: "android", last_seen: new Date().toISOString() };
      saveStore(st);
      return jsonRes({ token, user: { id, email, name: st.users[st.users.length - 1].name }, platform: "android", onboarding_completed: false }, 201);
    }

    if (path === "/api/auth/login" && method === "POST") {
      const email = (body.email || "").trim().toLowerCase();
      const u = st.users.find((x) => x.email === email && x.password === body.password);
      if (!u) return jsonRes({ error: "Invalid email or password" }, 401);
      const token = "offline_" + u.id + "_" + Date.now();
      st.sessions[token] = { user_id: u.id, device_name: body.device_name || "Android Offline", platform: "android", last_seen: new Date().toISOString() };
      saveStore(st);
      const prof = st.profiles[u.id] || {};
      return jsonRes({ token, user: { id: u.id, email: u.email, name: u.name }, platform: "android", onboarding_completed: prof.onboarding_completed !== false });
    }

    const auth = getUser(st, init.headers);
    if (!auth) return jsonRes({ error: "Authentication required" }, 401);
    const uid = auth.user.id;
    const prof = st.profiles[uid];

    if (path === "/api/auth/me") {
      return jsonRes({ user: { id: uid, email: auth.user.email, name: auth.user.name }, device: auth.sess, onboarding_completed: prof.onboarding_completed !== false });
    }
    if (path === "/api/auth/logout" || path === "/api/auth/logout-all") {
      delete st.sessions[auth.token];
      saveStore(st);
      return jsonRes({ ok: true });
    }
    if (path === "/api/network-info") {
      return jsonRes({ lan_url: "Offline Standalone Mode (Use Server Setup in Settings to sync)" });
    }
    if (path === "/api/sync/status") {
      return jsonRes({ server_time: new Date().toISOString(), last_updated: new Date().toISOString(), connected_devices: 1 });
    }

    if (path === "/api/profile") {
      if (method === "PUT") {
        Object.assign(prof, {
          age: Number(body.age ?? prof.age),
          gender: body.gender || prof.gender,
          height_cm: Number(body.height_cm ?? prof.height_cm),
          weight_kg: Number(body.weight_kg ?? prof.weight_kg),
          target_weight_kg: Number(body.target_weight_kg ?? prof.target_weight_kg),
          activity_level: body.activity_level || prof.activity_level,
          goal: body.goal || prof.goal,
          steps_target: Number(body.steps_target ?? prof.steps_target),
          onboarding_completed: body.onboarding_completed === false ? prof.onboarding_completed : true,
        });
        if (body.name) auth.user.name = String(body.name).trim();
        if (body.recalculate !== false) {
          Object.assign(prof, calcTargets(prof.age, prof.gender, prof.height_cm, prof.weight_kg, prof.activity_level, prof.goal));
        } else {
          if (body.daily_calories) prof.daily_calories = Number(body.daily_calories);
          if (body.protein_g) prof.protein_g = Number(body.protein_g);
          if (body.carbs_g) prof.carbs_g = Number(body.carbs_g);
          if (body.fat_g) prof.fat_g = Number(body.fat_g);
        }
        if (body.log_initial_weight) {
          const td = todayIso(0);
          const m = st.metrics.find((x) => x.user_id === uid && x.log_date === td);
          if (m) m.weight_kg = prof.weight_kg;
          else st.metrics.push({ user_id: uid, log_date: td, water_ml: 0, weight_kg: prof.weight_kg, mood: "energized", notes: "" });
        }
        saveStore(st);
      }
      return jsonRes({ profile: { ...prof, ...calcBmi(prof.height_cm, prof.weight_kg), has_openrouter_key: false } });
    }

    if (path === "/api/fasting" && method === "POST") {
      prof.fasting_start_iso = body.action === "stop" ? "" : new Date().toISOString();
      if (body.goal_hours) prof.fasting_goal_hours = Number(body.goal_hours);
      saveStore(st);
      return jsonRes({ fasting_start_iso: prof.fasting_start_iso, fasting_goal_hours: prof.fasting_goal_hours });
    }

    if (path === "/api/foods/search") {
      const q = (url.searchParams.get("q") || "").trim().toLowerCase();
      const sort = url.searchParams.get("sort") || "";
      const rem = Number(url.searchParams.get("remaining_kcal") || 0);
      let items = (window.AURAFIT_CURATED_FOODS || []).filter((f) => {
        const nm = (f.food_name || f.name || "").toLowerCase();
        return !q || nm.includes(q) || (f.food_group || "").toLowerCase().includes(q);
      });
      if (sort === "fits_remaining" && rem > 0) {
        items = items.filter((f) => f.calories <= rem).sort((a, b) => b.protein_g - a.protein_g);
      }
      return jsonRes({ items: items.slice(0, 40) });
    }

    if (path.startsWith("/api/foods/barcode/")) {
      const code = path.split("/").pop();
      const host = code.startsWith("890") ? "in.openfoodfacts.org" : "world.openfoodfacts.org";
      try {
        const res = await origFetch(`https://${host}/api/v2/product/${encodeURIComponent(code)}.json`);
        const d = await res.json();
        const p = d.product || {};
        const n = p.nutriments || {};
        if (!p.product_name) return jsonRes({ error: "Barcode not found" }, 404);
        return jsonRes({
          item: {
            food_name: p.product_name, serving: p.serving_size || "100 g",
            calories: Math.round(n["energy-kcal_100g"] || 0), protein_g: Number(n.proteins_100g || 0),
            carbs_g: Number(n.carbohydrates_100g || 0), fat_g: Number(n.fat_100g || 0), fiber_g: Number(n.fiber_100g || 0),
            source: "openfoodfacts"
          }
        });
      } catch {
        return jsonRes({ error: "Offline — barcode lookup requires internet" }, 503);
      }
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
      if (f) Object.assign(f, body);
      saveStore(st);
      return jsonRes({ item: f });
    }

    if (path === "/api/metrics" && method === "PUT") {
      const d = body.log_date || todayIso(0);
      let m = st.metrics.find((x) => x.user_id === uid && x.log_date === d);
      if (!m) { m = { user_id: uid, log_date: d, water_ml: 0, weight_kg: prof.weight_kg, mood: "energized", notes: "" }; st.metrics.push(m); }
      if (body.water_delta_ml) m.water_ml = Math.max(0, (m.water_ml || 0) + Number(body.water_delta_ml));
      if (body.water_ml != null) m.water_ml = Number(body.water_ml);
      if (body.weight_kg != null) { m.weight_kg = Number(body.weight_kg); prof.weight_kg = m.weight_kg; }
      saveStore(st);
      return jsonRes({ metrics: m });
    }

    if (path === "/api/wearable" && method === "PUT") {
      const d = body.log_date || todayIso(0);
      let w = st.wearables.find((x) => x.user_id === uid && x.log_date === d);
      if (!w) { w = { user_id: uid, log_date: d }; st.wearables.push(w); }
      Object.assign(w, body, { synced_at: new Date().toISOString() });
      saveStore(st);
      return jsonRes({ wearable: w });
    }

    if (path === "/api/wearable/simulate" && method === "POST") {
      const d = body.log_date || todayIso(0);
      const w = { user_id: uid, log_date: d, steps: 9650, active_calories: 415, avg_hr: 78, resting_hr: 57, sleep_hours: 7.6, workout_minutes: 42, workout_type: "HIIT", device_name: "Offline Watch Demo", synced_at: new Date().toISOString() };
      st.wearables = st.wearables.filter((x) => !(x.user_id === uid && x.log_date === d));
      st.wearables.push(w);
      saveStore(st);
      return jsonRes({ wearable: w });
    }

    if (path === "/api/dashboard") {
      const selDate = url.searchParams.get("date") || todayIso(0);
      const rangeDays = Number(url.searchParams.get("range") || 7);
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
        let status = "low";
        if (ul != null && value > ul) {
          status = "over";
          exceeded_limits.push({
            key: col, label, value, limit: ul,
            excess: Math.round((value - ul) * 10) / 10,
            unit, pct: Math.round((value / ul) * 100), top_sources: []
          });
        } else if (kind === "max") {
          status = pct >= 80 ? "warn" : "optimal";
        } else {
          status = pct >= 80 ? "optimal" : (pct >= 40 ? "moderate" : "low");
        }
        micronutrients.push({ key: col, label, value, target, upper_limit: ul, unit, kind, status, pct, contributors: [] });
      }
      const dayMeals = { breakfast: 0, lunch: 0, dinner: 0, snack: 0 };
      foods.forEach((f) => {
        const mt = f.meal_type || "snack";
        dayMeals[mt] = (dayMeals[mt] || 0) + Number(f.calories || 0);
      });
      const metrics = st.metrics.find((m) => m.user_id === uid && m.log_date === selDate) || { log_date: selDate, water_ml: 0, weight_kg: prof.weight_kg };
      const wearable = st.wearables.find((w) => w.user_id === uid && w.log_date === selDate) || { steps: 0, active_calories: 0, avg_hr: 72, resting_hr: 58, sleep_hours: 7.2, workout_minutes: 0 };
      const timeline = [];
      for (let i = rangeDays - 1; i >= 0; i--) {
        const dStr = todayIso(-i);
        const dayF = st.food_logs.filter((f) => f.user_id === uid && f.log_date === dStr);
        const dayW = st.wearables.find((w) => w.user_id === uid && w.log_date === dStr) || {};
        const dayM = st.metrics.find((m) => m.user_id === uid && m.log_date === dStr) || {};
        timeline.push({
          date: dStr, label: dStr.slice(5),
          calories_in: dayF.reduce((s, f) => s + Number(f.calories || 0), 0),
          protein_g: dayF.reduce((s, f) => s + Number(f.protein_g || 0), 0),
          carbs_g: dayF.reduce((s, f) => s + Number(f.carbs_g || 0), 0),
          fat_g: dayF.reduce((s, f) => s + Number(f.fat_g || 0), 0),
          active_calories: dayW.active_calories || 0, steps: dayW.steps || 0,
          avg_hr: dayW.avg_hr || 0, sleep_hours: dayW.sleep_hours || 0,
          weight_kg: dayM.weight_kg || prof.weight_kg, water_ml: dayM.water_ml || 0
        });
      }
      const heatmap = [];
      for (let i = 27; i >= 0; i--) {
        const dStr = todayIso(-i);
        const kcal = st.food_logs.filter((f) => f.user_id === uid && f.log_date === dStr).reduce((s, f) => s + Number(f.calories || 0), 0);
        heatmap.push({ date: dStr, level: kcal > 1400 ? 3 : kcal > 500 ? 2 : kcal > 0 ? 1 : 0 });
      }
      return jsonRes({
        selected_date: selDate,
        profile: { ...prof, ...calcBmi(prof.height_cm, prof.weight_kg), has_openrouter_key: false },
        totals, week_totals: totals,
        meal_calories: { day: dayMeals, week: dayMeals },
        micronutrients, exceeded_limits, foods, favorites: foods.filter((f) => f.is_favorite),
        metrics, wearable, timeline, heatmap,
        devices: [{ device_name: "Android Offline Mode", platform: "android", last_seen: new Date().toISOString(), is_current: 1 }],
        nutrient_recommendations: []
      });
    }

    if (path === "/api/workouts") {
      if (method === "POST") {
        const sets = Number(body.sets || 3), reps = Number(body.reps || 10), wt = Number(body.weight_kg || 20);
        st.workouts.unshift({ id: ++st.nextId, user_id: uid, ...body, volume_kg: Math.round(sets * reps * wt), est_1rm_kg: Math.round(wt * (1 + reps / 30) * 10) / 10 });
        saveStore(st);
      }
      return jsonRes({ logs: st.workouts.filter((w) => w.user_id === uid), prs: [] });
    }
    if (path === "/api/measurements") {
      if (method === "PUT") { st.measurements.unshift({ id: ++st.nextId, user_id: uid, ...body }); saveStore(st); }
      return jsonRes({ history: st.measurements.filter((m) => m.user_id === uid) });
    }
    if (path === "/api/recipes") {
      if (method === "POST") { st.recipes.unshift({ id: ++st.nextId, user_id: uid, ...body }); saveStore(st); }
      return jsonRes({ recipes: st.recipes.filter((r) => r.user_id === uid) });
    }
    if (path === "/api/challenges") {
      return jsonRes({ challenges: st.challenges.map((c) => ({ ...c, members: [{ name: auth.user.name, score: 8420, is_me: true }] })) });
    }
    if (path === "/api/ai/reports") return jsonRes({ reports: st.reports });
    if (path === "/api/ai/report" && method === "POST") {
      const rep = {
        id: ++st.nextId, period_days: Number(body.days || 7), model_used: "Offline Local Analyzer",
        created_at: new Date().toISOString(),
        report: {
          score: 82, summary: `Offline local summary for ${auth.user.name} (BMI ${calcBmi(prof.height_cm, prof.weight_kg).bmi}).`,
          wins: ["Consistent local meal tracking", "BMI & TDEE goals active"],
          risks: ["Connect to AuraFit server for cloud OpenRouter LLM analysis"],
          action_plan: ["Hit protein target daily", "Drink 2.5L+ water", "Sync smartwatch steps"]
        }
      };
      st.reports.unshift(rep);
      saveStore(st);
      return jsonRes(rep);
    }

    return jsonRes({ ok: true, items: [] });
  };
})();
