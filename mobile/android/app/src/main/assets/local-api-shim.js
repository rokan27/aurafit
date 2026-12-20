(function () {
  if (location.protocol !== "file:") return;

  const DB_KEY = "aurafit_offline_db_v2";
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
    localStorage.removeItem("aurafit_offline_db_v1");
    const raw = localStorage.getItem(DB_KEY);
    if (raw) {
      try { return JSON.parse(raw); } catch {}
    }
    const seed = {
      nextId: 100,
      users: [],
      sessions: {},
      profiles: {},
      food_logs: [],
      metrics: [],
      wearables: [],
      workouts: [],
      measurements: [],
      recipes: [],
      challenges: [
        { id: 1, title: "10K Daily Steps Streak", metric: "steps", target_value: 70000, invite_code: "STEP70K", joined: [] }
      ],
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
    if (!u) return null;
    if (u.is_guest && sess.created_at && (Date.now() - new Date(sess.created_at).getTime()) > 24 * 3600 * 1000) {
      delete st.sessions[tok];
      saveStore(st);
      return null;
    }
    sess.last_seen = new Date().toISOString();
    return { user: u, sess, token: tok };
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
    const isLiquid = /(\d+\s*(ltr|ltrs|litre|litres|liter|liters|ml|l)\b|\d+(ltr|ml)|\bmilk\b|\blassi\b|\bchaas\b|\bjuice\b|\bcoffee\b|\bchai\b|\btea\b|\boil\b|\bghee\b|\bamul gold\b|\bamul taaza\b)/.test(rawText);
    return {
      name: label,
      serving: isLiquid ? "100 ml" : "100 g",
      package_serving: p.serving_size || p.quantity || "",
      cuisine: offHost.startsWith("in.") ? "indian" : "global",
      food_group: isLiquid ? "beverages" : "packaged",
      calories: kcal,
      protein_g: prot,
      carbs_g: carbs,
      fat_g: fat,
      fiber_g: Math.round(Number(n.fiber_100g || 0) * 10) / 10,
      sugar_g: Math.round(Number(n.sugars_100g || 0) * 10) / 10,
      sodium_mg: Math.round(Number(n.sodium_100g || 0) * 1000),
      barcode: p.code || "",
      source: offHost.startsWith("in.") ? "openfoodfacts_in" : "openfoodfacts",
    };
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
      if (!email || !email.includes("@")) return jsonRes({ error: "Valid email is required" }, 400);
      if ((body.password || "").length < 6) return jsonRes({ error: "Password must be at least 6 characters" }, 400);
      if (st.users.some((u) => u.email === email)) return jsonRes({ error: "An account with this email already exists" }, 409);
      const id = ++st.nextId;
      const isAdmin = st.users.filter((u) => !u.is_guest && u.is_admin).length === 0;
      const userObj = {
        id, email, name: (body.name || "Athlete").trim().slice(0, 60),
        password: body.password, is_admin: isAdmin, is_guest: false, created_at: new Date().toISOString()
      };
      st.users.push(userObj);
      const t = calcTargets(22, "male", 172, 70, "moderate", "maintain");
      st.profiles[id] = {
        user_id: id, age: 22, gender: "male", height_cm: 172, weight_kg: 70, target_weight_kg: 68,
        activity_level: "moderate", goal: "maintain", ...t, steps_target: 9000,
        fasting_start_iso: "", fasting_goal_hours: 16, onboarding_completed: false
      };
      const token = "offline_" + id + "_" + Date.now();
      st.sessions[token] = {
        user_id: id, device_name: body.device_name || "Android Device", platform: "android",
        created_at: new Date().toISOString(), last_seen: new Date().toISOString()
      };
      saveStore(st);
      return jsonRes({
        token,
        user: { id, email, name: userObj.name, is_admin: isAdmin, is_guest: false },
        platform: "android", onboarding_completed: false
      }, 201);
    }

    if (path === "/api/auth/guest" && method === "POST") {
      const id = ++st.nextId;
      const randTag = Math.random().toString(36).slice(2, 7).toUpperCase();
      const userObj = {
        id, email: `guest_${randTag.toLowerCase()}@guest.aurafit.local`,
        name: `Guest ${randTag}`, password: "", is_admin: false, is_guest: true, created_at: new Date().toISOString()
      };
      st.users.push(userObj);
      const t = calcTargets(22, "male", 172, 70, "moderate", "maintain");
      st.profiles[id] = {
        user_id: id, age: 22, gender: "male", height_cm: 172, weight_kg: 70, target_weight_kg: 68,
        activity_level: "moderate", goal: "maintain", ...t, steps_target: 9000,
        fasting_start_iso: "", fasting_goal_hours: 16, onboarding_completed: false
      };
      const token = "guest_" + id + "_" + Date.now();
      st.sessions[token] = {
        user_id: id, device_name: body.device_name || "Android Guest", platform: "android",
        created_at: new Date().toISOString(), last_seen: new Date().toISOString()
      };
      saveStore(st);
      return jsonRes({
        token,
        user: { id, email: userObj.email, name: userObj.name, is_admin: false, is_guest: true },
        platform: "android", onboarding_completed: false, guest_expires_hours: 24
      }, 201);
    }

    if (path === "/api/auth/login" && method === "POST") {
      const email = (body.email || "").trim().toLowerCase();
      const u = st.users.find((x) => !x.is_guest && x.email === email && x.password === body.password);
      if (!u) return jsonRes({ error: "Invalid email or password" }, 401);
      const token = "offline_" + u.id + "_" + Date.now();
      st.sessions[token] = {
        user_id: u.id, device_name: body.device_name || "Android Device", platform: "android",
        created_at: new Date().toISOString(), last_seen: new Date().toISOString()
      };
      saveStore(st);
      const prof = st.profiles[u.id] || {};
      return jsonRes({
        token,
        user: { id: u.id, email: u.email, name: u.name, is_admin: Boolean(u.is_admin), is_guest: Boolean(u.is_guest) },
        platform: "android", onboarding_completed: prof.onboarding_completed !== false
      });
    }

    const auth = getUser(st, init.headers);
    if (!auth) return jsonRes({ error: "Authentication required" }, 401);
    const uid = auth.user.id;
    const prof = st.profiles[uid];

    if (path === "/api/auth/me") {
      saveStore(st);
      return jsonRes({
        user: { id: uid, email: auth.user.email, name: auth.user.name, is_admin: Boolean(auth.user.is_admin), is_guest: Boolean(auth.user.is_guest) },
        device: auth.sess,
        onboarding_completed: prof.onboarding_completed !== false
      });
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
      if (st.users.filter((u) => !u.is_guest && u.is_admin).length === 0) {
        auth.user.is_admin = true;
      }
      saveStore(st);
      return jsonRes({ user: { id: uid, email: auth.user.email, name: auth.user.name, is_admin: Boolean(auth.user.is_admin), is_guest: false } });
    }
    if (path === "/api/auth/logout") {
      delete st.sessions[auth.token];
      saveStore(st);
      return jsonRes({ ok: true });
    }
    if (path === "/api/auth/logout-all") {
      Object.keys(st.sessions).forEach((k) => { if (st.sessions[k].user_id === uid) delete st.sessions[k]; });
      saveStore(st);
      return jsonRes({ ok: true });
    }
    if (path === "/api/network-info") {
      return jsonRes({ lan_url: "Phone Standalone Mode (Tap Switch / Connect Sync Server below to link PC)" });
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
      const cuisine = (url.searchParams.get("cuisine") || "all").toLowerCase();
      const region = (url.searchParams.get("region") || "all").toLowerCase();
      const foodGroup = (url.searchParams.get("food_group") || "all").toLowerCase();
      const sortBy = (url.searchParams.get("sort") || "indian_first").toLowerCase();
      const rem = Math.max(50, Number(url.searchParams.get("remaining_kcal") || 500));

      const syn = {
        panner: "paneer", panir: "paneer", paner: "paneer", pneer: "paneer",
        sabji: "sabzi", subji: "sabzi", subzi: "sabzi", bhaji: "sabzi",
        alu: "aloo", aaloo: "aloo", batata: "aloo", daal: "dal", dahl: "dal",
        rotis: "roti", chapati: "roti", chapathi: "roti", phulka: "roti",
        parantha: "paratha", parotta: "paratha", pratha: "paratha",
        chawal: "rice", chaval: "rice", bhat: "rice", chhole: "chole",
        curd: "dahi", yogurt: "dahi", doodh: "milk", dudh: "milk",
        anda: "egg", ande: "egg", omelet: "omelette", murgh: "chicken",
        murg: "chicken", chiken: "chicken", biriyani: "biryani", pau: "pav",
        pao: "pav", khichadi: "khichdi", bhujiya: "bhujia", tea: "chai", kela: "banana"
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
      const qTokens = tok(q);
      const scoreFood = (f) => {
        if (!qTokens.length) return 1;
        const nm = (f.name || f.food_name || "").toLowerCase();
        if (q && nm.includes(q)) return 100;
        const hayTokens = tok(`${nm} ${f.food_group || ""} ${(f.region || "").replace(/_/g, " ")} ${f.serving || ""}`);
        let sc = 0, mCnt = 0;
        for (const qt of qTokens) {
          if (hayTokens.some((ht) => ht.includes(qt))) { sc += 35; mCnt++; }
          else {
            const best = hayTokens.reduce((mx, ht) => Math.max(mx, bigramSim(qt, ht)), 0);
            if (best >= 0.58) { sc += best * 28; mCnt++; }
          }
        }
        if (mCnt === qTokens.length) sc += 35;
        return sc;
      };

      const filterLocal = (allowGlobal) => (window.AURAFIT_CURATED_FOODS || []).map((f) => {
        if (!allowGlobal && cuisine !== "all" && (f.cuisine || "global") !== cuisine) return null;
        if (!allowGlobal && region !== "all" && (f.region || "") !== region) return null;
        if (foodGroup !== "all" && (f.food_group || "mains") !== foodGroup) return null;
        const rel = scoreFood(f);
        if (qTokens.length && rel <= 0) return null;
        return {
          ...f,
          name: f.name || f.food_name,
          _rel: rel,
          source: f.cuisine === "indian" ? (f.region ? f.region.replace(/_/g, " ") : "indian_db") : "curated",
        };
      }).filter(Boolean);

      let localMatches = filterLocal(false);
      if (!localMatches.length && qTokens.length) {
        localMatches = filterLocal(true);
      }

      let remoteMatches = [];
      const extQ = qTokens.length ? qTokens.join(" ") : q;
      if (extQ.length >= 2 && navigator.onLine !== false) {
        const offHost = cuisine === "indian" ? "in.openfoodfacts.org" : "world.openfoodfacts.org";
        const fetchWithTimeout = (u, ms = 3500) => {
          const ctrl = new AbortController();
          const tid = setTimeout(() => ctrl.abort(), ms);
          return origFetch(u, { signal: ctrl.signal }).finally(() => clearTimeout(tid));
        };
        const parseUsda = (f) => {
          const desc = (f.description || "").trim();
          if (!desc) return null;
          const nm = {};
          (f.foodNutrients || []).forEach((n) => { if (n.nutrientNumber && n.value != null) nm[String(n.nutrientNumber)] = Number(n.value); });
          const kcal = Math.round(nm["208"] || nm["957"] || 0);
          const prot = Math.round((nm["203"] || 0) * 10) / 10;
          const carbs = Math.round((nm["205"] || 0) * 10) / 10;
          const fat = Math.round((nm["204"] || 0) * 10) / 10;
          if (kcal <= 0 && prot <= 0 && carbs <= 0 && fat <= 0) return null;
          const brand = (f.brandOwner || "").trim();
          const label = brand && !desc.toLowerCase().includes(brand.toLowerCase()) ? `${desc} (${brand})` : desc;
          return {
            name: label.slice(0, 80), serving: "100 g", cuisine: "global", food_group: "mains",
            calories: kcal, protein_g: prot, carbs_g: carbs, fat_g: fat,
            fiber_g: Math.round((nm["291"] || 0) * 10) / 10,
            sugar_g: Math.round((nm["269"] || 0) * 10) / 10,
            sodium_mg: Math.round(nm["307"] || 0),
            calcium_mg: Math.round(nm["301"] || 0),
            iron_mg: Math.round((nm["303"] || 0) * 10) / 10,
            potassium_mg: Math.round(nm["306"] || 0),
            vitamin_c_mg: Math.round((nm["401"] || 0) * 10) / 10,
            source: "usda_fdc", _rel: 28
          };
        };
        const [usdaRes, offRes] = await Promise.allSettled([
          fetchWithTimeout(`https://api.nal.usda.gov/fdc/v1/foods/search?api_key=DEMO_KEY&query=${encodeURIComponent(extQ)}&pageSize=8`),
          fetchWithTimeout(`https://${offHost}/cgi/search.pl?search_terms=${encodeURIComponent(extQ)}&search_simple=1&action=process&json=1&page_size=8&fields=product_name,brands,serving_size,quantity,nutriments,code`)
        ]);
        if (usdaRes.status === "fulfilled" && usdaRes.value.ok) {
          try {
            const uj = await usdaRes.value.json();
            remoteMatches.push(...(uj.foods || []).map(parseUsda).filter(Boolean));
          } catch {}
        }
        if (offRes.status === "fulfilled" && offRes.value.ok) {
          try {
            const oj = await offRes.value.json();
            remoteMatches.push(...(oj.products || []).map((p) => buildOffProduct(p, offHost)).filter(Boolean));
          } catch {}
        }
      }

      let combined = localMatches.concat(remoteMatches);
      if (sortBy === "fits_remaining") {
        const fitting = combined.filter((x) => Number(x.calories || 0) <= rem);
        if (fitting.length) combined = fitting;
        combined.sort((a, b) => (Number(b.protein_g || 0) / Math.max(10, Number(b.calories || 50))) - (Number(a.protein_g || 0) / Math.max(10, Number(a.calories || 50))));
      } else if (sortBy === "protein_desc") {
        combined.sort((a, b) => Number(b.protein_g || 0) - Number(a.protein_g || 0));
      } else if (sortBy === "calories_asc") {
        combined.sort((a, b) => Number(a.calories || 0) - Number(b.calories || 0));
      } else if (sortBy === "name_asc") {
        combined.sort((a, b) => String(a.name || "").localeCompare(String(b.name || "")));
      } else {
        combined.sort((a, b) => (Number(b._rel || 0) - Number(a._rel || 0)) || ((a.cuisine === "indian" ? 0 : 1) - (b.cuisine === "indian" ? 0 : 1)) || (Number(b.protein_g || 0) - Number(a.protein_g || 0)));
      }
      const cleaned = combined.slice(0, 24).map(({ _rel, ...rest }) => rest);
      return jsonRes({ results: cleaned, source: remoteMatches.length ? "hybrid_in" : "curated" });
    }

    if (path.startsWith("/api/foods/barcode/")) {
      const code = path.split("/").pop().replace(/\D/g, "");
      const localMatch = (window.AURAFIT_CURATED_FOODS || []).find((f) => f.barcode === code);
      if (localMatch) {
        return jsonRes({ food: { ...localMatch, source: localMatch.cuisine === "indian" ? "indian_db" : "curated" } });
      }
      const hosts = code.startsWith("890") ? ["in.openfoodfacts.org", "world.openfoodfacts.org"] : ["world.openfoodfacts.org", "in.openfoodfacts.org"];
      for (const host of hosts) {
        try {
          const res = await origFetch(`https://${host}/api/v2/product/${encodeURIComponent(code)}.json`);
          if (!res.ok) continue;
          const d = await res.json();
          if (d.status === 1 && d.product) {
            const built = buildOffProduct(d.product, host);
            if (built) return jsonRes({ food: built });
          }
        } catch {}
      }
      return jsonRes({ error: "Barcode not found (check internet or use + Custom)" }, 404);
    }

    if (path === "/api/food-logs" && method === "POST") {
      const entry = { ...body, id: ++st.nextId, user_id: uid, log_date: body.log_date || todayIso(0), is_favorite: 0 };
      st.food_logs.unshift(entry);
      saveStore(st);
      return jsonRes({ food_log: entry }, 201);
    }
    if (path === "/api/food-logs/copy-yesterday" && method === "POST") {
      const targetD = body.date || todayIso(0);
      const dt = new Date(targetD + "T00:00:00");
      dt.setDate(dt.getDate() - 1);
      const yD = dt.toISOString().slice(0, 10);
      const yItems = st.food_logs.filter((f) => f.user_id === uid && f.log_date === yD);
      yItems.forEach((f) => st.food_logs.unshift({ ...f, id: ++st.nextId, log_date: targetD }));
      saveStore(st);
      return jsonRes({ copied: yItems.length });
    }
    if (path.endsWith("/favorite") && method === "POST") {
      const id = Number(path.split("/")[3]);
      const f = st.food_logs.find((x) => x.id === id && x.user_id === uid);
      if (f) f.is_favorite = f.is_favorite ? 0 : 1;
      saveStore(st);
      return jsonRes({ is_favorite: Boolean(f?.is_favorite) });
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
          const factor = Number(body.scale);
          ["calories", "protein_g", "carbs_g", "fat_g", "fiber_g", ...MICRO_COLS].forEach((k) => {
            if (f[k] != null) f[k] = Math.round(Number(f[k]) * factor * 10) / 10;
          });
          f.calories = Math.round(Number(f.calories || 0));
        }
        if (body.serving) f.serving = body.serving;
        if (body.meal_type) f.meal_type = body.meal_type;
      }
      saveStore(st);
      return jsonRes({ food_log: f });
    }

    if (path === "/api/metrics" && method === "PUT") {
      const d = body.log_date || todayIso(0);
      let m = st.metrics.find((x) => x.user_id === uid && x.log_date === d);
      if (!m) { m = { user_id: uid, log_date: d, water_ml: 0, weight_kg: prof.weight_kg, mood: "energized", notes: "" }; st.metrics.push(m); }
      const waterDelta = Number(body.add_water_ml ?? body.water_delta_ml ?? 0);
      if (waterDelta) m.water_ml = Math.max(0, (m.water_ml || 0) + waterDelta);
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
      const w = { user_id: uid, log_date: d, steps: 9650, active_calories: 415, avg_hr: 78, resting_hr: 57, sleep_hours: 7.6, workout_minutes: 42, workout_type: "HIIT", device_name: "Phone Watch Sim", synced_at: new Date().toISOString() };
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
        const dayF = st.food_logs.filter((f) => f.user_id === uid && f.log_date === dStr);
        const kcal = dayF.reduce((s, f) => s + Number(f.calories || 0), 0);
        const dayW = st.wearables.find((w) => w.user_id === uid && w.log_date === dStr) || {};
        heatmap.push({ date: dStr, calories: kcal, steps: dayW.steps || 0, level: kcal > 1400 ? 3 : kcal > 500 ? 2 : kcal > 0 ? 1 : 0 });
      }
      let streakDays = 0;
      for (let i = heatmap.length - 1; i >= 0; i--) {
        if (heatmap[i].calories > 0) streakDays++;
        else if (i < heatmap.length - 1) break;
      }
      return jsonRes({
        selected_date: selDate,
        profile: { ...prof, ...calcBmi(prof.height_cm, prof.weight_kg), has_openrouter_key: false },
        totals, week_totals: totals,
        meal_calories: { day: dayMeals, week: dayMeals },
        micronutrients, exceeded_limits, foods, favorites: foods.filter((f) => f.is_favorite),
        metrics, wearable, timeline, heatmap, streak_days: streakDays,
        devices: [{ device_name: auth.sess.device_name, platform: "android", last_seen: auth.sess.last_seen, is_current: 1 }],
        nutrient_recommendations: []
      });
    }

    if (path === "/api/workouts") {
      if (method === "POST") {
        const sets = Number(body.sets || 3), reps = Number(body.reps || 10), wt = Number(body.weight_kg || 20);
        st.workouts.unshift({ id: ++st.nextId, user_id: uid, log_date: body.log_date || todayIso(0), ...body, volume_kg: Math.round(sets * reps * wt), est_1rm_kg: Math.round(wt * (1 + reps / 30) * 10) / 10 });
        saveStore(st);
      }
      return jsonRes({ logs: st.workouts.filter((w) => w.user_id === uid), prs: [] });
    }
    if (path === "/api/measurements") {
      if (method === "PUT") { st.measurements.unshift({ id: ++st.nextId, user_id: uid, ...body }); saveStore(st); }
      return jsonRes({ history: st.measurements.filter((m) => m.user_id === uid) });
    }
    if (path === "/api/recipes") {
      if (method === "POST") {
        const per = body.per_serving || { calories: 250, protein_g: 12, carbs_g: 25, fat_g: 10, fiber_g: 3 };
        st.recipes.unshift({ id: ++st.nextId, user_id: uid, recipe_name: body.recipe_name || "Custom Recipe", servings: Number(body.servings || 1), per_serving: per });
        saveStore(st);
      }
      return jsonRes({ recipes: st.recipes.filter((r) => r.user_id === uid) });
    }
    if (path.startsWith("/api/recipes/") && path.endsWith("/log") && method === "POST") {
      const rid = Number(path.split("/")[3]);
      const rec = st.recipes.find((r) => r.id === rid && r.user_id === uid);
      if (rec) {
        const mult = Number(body.servings || 1);
        const ps = rec.per_serving || {};
        st.food_logs.unshift({
          id: ++st.nextId, user_id: uid, log_date: body.log_date || todayIso(0), meal_type: body.meal_type || "snack",
          food_name: rec.recipe_name, serving: `${mult} serving`, calories: Math.round((ps.calories || 0) * mult),
          protein_g: Math.round((ps.protein_g || 0) * mult * 10) / 10, carbs_g: Math.round((ps.carbs_g || 0) * mult * 10) / 10,
          fat_g: Math.round((ps.fat_g || 0) * mult * 10) / 10, fiber_g: Math.round((ps.fiber_g || 0) * mult * 10) / 10,
          source: "recipe", is_favorite: 0
        });
        saveStore(st);
      }
      return jsonRes({ ok: true });
    }
    if (path === "/api/meals/save-preset" && method === "POST") {
      const slot = body.meal_type || "breakfast";
      const mDate = body.log_date || todayIso(0);
      const items = st.food_logs.filter((f) => f.user_id === uid && f.log_date === mDate && f.meal_type === slot);
      const per = {
        calories: items.reduce((s, f) => s + Number(f.calories || 0), 0),
        protein_g: Math.round(items.reduce((s, f) => s + Number(f.protein_g || 0), 0) * 10) / 10,
        carbs_g: Math.round(items.reduce((s, f) => s + Number(f.carbs_g || 0), 0) * 10) / 10,
        fat_g: Math.round(items.reduce((s, f) => s + Number(f.fat_g || 0), 0) * 10) / 10,
        fiber_g: Math.round(items.reduce((s, f) => s + Number(f.fiber_g || 0), 0) * 10) / 10,
      };
      st.recipes.unshift({ id: ++st.nextId, user_id: uid, recipe_name: body.preset_name || `Saved ${slot}`, servings: 1, per_serving: per });
      saveStore(st);
      return jsonRes({ id: st.recipes[0].id, per_serving: per }, 201);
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
          score: 82, summary: `Offline summary for ${auth.user.name} (BMI ${calcBmi(prof.height_cm, prof.weight_kg).bmi}).`,
          wins: ["Consistent local tracking", "BMI & TDEE goals active"],
          risks: ["Connect to AuraFit server for cloud OpenRouter LLM analysis"],
          action_plan: ["Hit protein target daily", "Drink 2.5L+ water", "Sync smartwatch steps"]
        }
      };
      st.reports.unshift(rep);
      saveStore(st);
      return jsonRes(rep);
    }

    // Admin Users Endpoint in Offline Mode
    if (path === "/api/admin/users") {
      if (!auth.user.is_admin) return jsonRes({ error: "Admin access required" }, 403);
      const q = (url.searchParams.get("q") || "").trim().toLowerCase();
      const flt = (url.searchParams.get("filter") || "all").toLowerCase();
      const list = st.users.map((u) => {
        const p = st.profiles[u.id] || {};
        const bmi = calcBmi(p.height_cm, p.weight_kg);
        const sessions = Object.values(st.sessions).filter((s) => s.user_id === u.id);
        return {
          id: u.id, name: u.name, email: u.email, is_admin: Boolean(u.is_admin), is_guest: Boolean(u.is_guest),
          created_at: u.created_at, goal: p.goal || "maintain", weight_kg: p.weight_kg || 70, height_cm: p.height_cm || 170,
          bmi: bmi.bmi, bmi_category: bmi.bmi_category, daily_calories: p.daily_calories || 2000,
          onboarding_completed: Boolean(p.onboarding_completed),
          food_count: st.food_logs.filter((f) => f.user_id === u.id).length,
          workout_count: st.workouts.filter((w) => w.user_id === u.id).length,
          active_sessions: sessions.length,
          platforms: [...new Set(sessions.map((s) => s.platform))].join(", ") || "offline",
          last_seen: sessions[0]?.last_seen || u.created_at
        };
      }).filter((u) => {
        if (flt === "guest" && !u.is_guest) return false;
        if (flt === "permanent" && u.is_guest) return false;
        if (flt === "admin" && !u.is_admin) return false;
        return !q || u.name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q);
      });
      return jsonRes({
        stats: {
          total_users: st.users.length,
          permanent_users: st.users.filter((u) => !u.is_guest).length,
          guest_users: st.users.filter((u) => u.is_guest).length,
          admin_users: st.users.filter((u) => u.is_admin).length,
          active_sessions: Object.keys(st.sessions).length,
          total_food_logs: st.food_logs.length,
        },
        users: list
      });
    }
    if (path.startsWith("/api/admin/users/") && method === "DELETE") {
      if (!auth.user.is_admin) return jsonRes({ error: "Admin access required" }, 403);
      const targetId = Number(path.split("/").pop());
      if (targetId === uid) return jsonRes({ error: "Cannot delete current admin account" }, 400);
      st.users = st.users.filter((u) => u.id !== targetId);
      delete st.profiles[targetId];
      saveStore(st);
      return jsonRes({ ok: true });
    }

    if (path === "/api/app/update-check") {
      const curVer = url.searchParams.get("current_version") || (window.AuraFitNative?.getAppVersion?.() || "2.5.0");
      const curBuild = Number(url.searchParams.get("current_build") || (window.AuraFitNative?.getAppVersionCode?.() || 15));
      const parseVer = (v) => String(v || "0.0.0").split(".").map((n) => parseInt(n, 10) || 0);
      const isHigher = (a, b) => {
        const pa = parseVer(a), pb = parseVer(b);
        for (let i = 0; i < 3; i++) {
          if ((pa[i] || 0) !== (pb[i] || 0)) return (pa[i] || 0) > (pb[i] || 0);
        }
        return false;
      };
      const fallbackAssets = {
        universal: "https://github.com/rokan27/aurafit/releases/download/mobile-latest/AuraFit-universal.apk",
        arm64_v8a: "https://github.com/rokan27/aurafit/releases/download/mobile-latest/AuraFit-arm64-v8a.apk",
        armeabi_v7a: "https://github.com/rokan27/aurafit/releases/download/mobile-latest/AuraFit-armeabi-v7a.apk",
        x86_64: "https://github.com/rokan27/aurafit/releases/download/mobile-latest/AuraFit-x86_64.apk",
      };
      try {
        const relRes = await origFetch("https://api.github.com/repos/rokan27/aurafit/releases/tags/mobile-latest");
        const rel = await relRes.json();
        let latestVer = curVer;
        let latestBuild = curBuild;
        const assets = { ...fallbackAssets };
        let verUrl = null;
        (rel.assets || []).forEach((a) => {
          if (a.name === "version.json") verUrl = a.browser_download_url;
          else if (a.name.includes("arm64-v8a")) assets.arm64_v8a = a.browser_download_url;
          else if (a.name.includes("armeabi-v7a")) assets.armeabi_v7a = a.browser_download_url;
          else if (a.name.includes("x86_64")) assets.x86_64 = a.browser_download_url;
          else if (a.name.includes("universal")) assets.universal = a.browser_download_url;
        });
        if (verUrl) {
          try {
            const vRes = await origFetch(verUrl);
            const vJson = await vRes.json();
            latestVer = vJson.version || latestVer;
            latestBuild = Number(vJson.version_code || latestBuild);
          } catch {}
        } else {
          const m = String(rel.name || "").match(/v(\d+\.\d+\.\d+)/);
          if (m) latestVer = m[1];
        }
        return jsonRes({
          current_version: curVer, current_build: curBuild,
          latest_version: latestVer, latest_build: latestBuild,
          update_available: isHigher(latestVer, curVer) || latestBuild > curBuild,
          published_at: rel.published_at || "",
          release_url: rel.html_url || "https://github.com/rokan27/aurafit/releases/tag/mobile-latest",
          release_notes: rel.body || "",
          assets
        });
      } catch {
        return jsonRes({
          current_version: curVer, current_build: curBuild,
          latest_version: curVer, latest_build: curBuild,
          update_available: false, offline: true,
          release_url: "https://github.com/rokan27/aurafit/releases/tag/mobile-latest",
          release_notes: "Offline — connect to internet to check for updates.",
          assets: fallbackAssets
        });
      }
    }

    return jsonRes({ ok: true, results: [] });
  };
})();
