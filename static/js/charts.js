/* Crisp SVG Calorie Ring, Sparkline & Chart.js Analytics Helpers (Palette-Aware) */

const AuraCharts = (() => {
  const instances = {};

  function getPalette() {
    const cs = getComputedStyle(document.documentElement);
    const dark = document.documentElement.getAttribute("data-theme") === "dark" ||
      document.documentElement.getAttribute("data-palette") === "oled";
    return {
      text: cs.getPropertyValue("--text").trim() || (dark ? "#e5e7eb" : "#15211a"),
      muted: cs.getPropertyValue("--muted").trim() || (dark ? "#9ca3af" : "#5c6b61"),
      grid: dark ? "rgba(255,255,255,0.08)" : "rgba(0,0,0,0.06)",
      accent: cs.getPropertyValue("--accent").trim() || (dark ? "#52b788" : "#1b3b2b"),
      indigo: "#6366f1",
      amber: "#d97706",
      rose: "#db2777",
      track: cs.getPropertyValue("--surface-alt").trim() || (dark ? "#1f242d" : "#e5ece6"),
    };
  }

  function renderMiniSparkline(container, values = [], activeIdx = -1, labels = [], onHover = null, onClick = null) {
    if (!container) return;
    const p = getPalette();
    const pts = values.length ? values : [0, 0, 0, 0, 0, 0, 0];
    const w = 320;
    const h = 72;
    const padX = 14;
    const padY = 14;
    const maxV = Math.max(100, ...pts);
    const minV = Math.min(0, ...pts);
    const span = Math.max(1, maxV - minV);
    const coords = pts.map((v, i) => {
      const x = pts.length === 1 ? w / 2 : padX + (i * (w - padX * 2)) / (pts.length - 1);
      const y = h - padY - ((v - minV) / span) * (h - padY * 2);
      return [Number(x.toFixed(1)), Number(y.toFixed(1))];
    });
    let d = `M ${coords[0][0]} ${coords[0][1]}`;
    for (let i = 1; i < coords.length; i++) {
      const [x0, y0] = coords[i - 1];
      const [x1, y1] = coords[i];
      const cx = ((x0 + x1) / 2).toFixed(1);
      d += ` C ${cx} ${y0}, ${cx} ${y1}, ${x1} ${y1}`;
    }
    const areaD = `${d} L ${coords[coords.length - 1][0]} ${h - 2} L ${coords[0][0]} ${h - 2} Z`;
    const hi = activeIdx >= 0 && activeIdx < coords.length ? activeIdx : coords.length - 1;
    const [ax, ay] = coords[hi];
    const hitDots = coords
      .map(([cx, cy], i) => `<circle class="spark-hit-dot" data-sp-i="${i}" cx="${cx}" cy="${cy}" r="${i === hi ? 5 : 10}" fill="${i === hi ? p.text : "transparent"}" stroke="${i === hi ? p.track : "transparent"}" stroke-width="2" />`)
      .join("");

    container.innerHTML = `
      <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none" role="img" aria-label="7-day trend curve">
        <defs>
          <linearGradient id="fn-spark-grad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${p.accent}" stop-opacity="0.22" />
            <stop offset="100%" stop-color="${p.accent}" stop-opacity="0" />
          </linearGradient>
        </defs>
        <path d="${areaD}" fill="url(#fn-spark-grad)" />
        <path d="${d}" fill="none" stroke="${p.text}" stroke-width="2.3" stroke-linecap="round" />
        <line id="spark-guide-line" x1="${ax}" y1="${ay}" x2="${ax}" y2="${h - 4}" stroke="${p.muted}" stroke-dasharray="2 3" stroke-width="1.4" />
        ${hitDots}
      </svg>
    `;
    container.querySelectorAll("[data-sp-i]").forEach((dot) => {
      const idx = Number(dot.dataset.spI);
      dot.addEventListener("mouseenter", () => {
        const guide = container.querySelector("#spark-guide-line");
        if (guide) {
          guide.setAttribute("x1", coords[idx][0]);
          guide.setAttribute("x2", coords[idx][0]);
          guide.setAttribute("y1", coords[idx][1]);
        }
        if (typeof onHover === "function") onHover(idx, pts[idx], labels[idx] || "");
      });
      dot.addEventListener("click", () => {
        if (typeof onClick === "function") onClick(idx, labels[idx] || "");
      });
    });
  }

  function renderCalorieRing(container, remaining, target, consumed, burned, calMode = "remaining") {
    if (!container) return;
    const p = getPalette();
    const effectiveTarget = Math.max(1, target + burned);
    const ratio = Math.min(1, Math.max(0, consumed / effectiveTarget));
    const r = 56;
    const circ = 2 * Math.PI * r;
    const dash = circ * ratio;
    const over = remaining < 0;
    const strokeColor = over ? "#ef4444" : p.accent;
    const centerVal = calMode === "consumed" ? consumed : Math.abs(remaining);
    const centerSub = calMode === "consumed" ? "kcal eaten" : (over ? "kcal over" : "kcal left");

    container.innerHTML = `
      <svg viewBox="0 0 140 140" width="136" height="136" role="img" aria-label="Calorie balance ring">
        <circle cx="70" cy="70" r="${r}" fill="none" stroke="${p.track}" stroke-width="11" />
        <circle
          class="cal-ring-arc"
          cx="70" cy="70" r="${r}"
          fill="none"
          stroke="${strokeColor}"
          stroke-width="11"
          stroke-linecap="round"
          stroke-dasharray="0 ${circ.toFixed(1)}"
          transform="rotate(-90 70 70)"
          style="transition: stroke-dasharray 0.72s cubic-bezier(0.22, 1, 0.36, 1);"
        />
        <text x="70" y="65" text-anchor="middle" fill="${p.text}" font-size="22" font-weight="700">
          ${centerVal}
        </text>
        <text x="70" y="84" text-anchor="middle" fill="${p.muted}" font-size="11" font-weight="600">
          ${centerSub}
        </text>
      </svg>
    `;
    const arc = container.querySelector(".cal-ring-arc");
    if (arc) {
      requestAnimationFrame(() => {
        arc.setAttribute("stroke-dasharray", `${dash.toFixed(1)} ${circ.toFixed(1)}`);
      });
    }
  }

  function destroyChart(key) {
    if (instances[key]) {
      instances[key].destroy();
      delete instances[key];
    }
  }

  function renderAllCharts(timeline, profile) {
    if (typeof Chart === "undefined") {
      return;
    }
    const p = getPalette();
    const labels = timeline.map((d) => d.label);

    // 1. Calorie Intake vs Smartwatch Active Burn
    destroyChart("calories");
    const calCtx = document.getElementById("calories-chart");
    if (calCtx) {
      instances.calories = new Chart(calCtx, {
        type: "bar",
        data: {
          labels,
          datasets: [
            {
              label: "Food Intake (kcal)",
              data: timeline.map((d) => d.calories_in),
              backgroundColor: "rgba(99, 102, 241, 0.78)",
              borderRadius: 6,
            },
            {
              label: "Watch Burn (kcal)",
              data: timeline.map((d) => d.active_calories),
              backgroundColor: p.accent,
              borderRadius: 6,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { labels: { color: p.text, boxWidth: 10 } },
          },
          scales: {
            x: { ticks: { color: p.muted }, grid: { display: false } },
            y: { ticks: { color: p.muted }, grid: { color: p.grid } },
          },
        },
      });
    }

    // 2. Weight Progression
    destroyChart("weight");
    const weightCtx = document.getElementById("weight-chart");
    if (weightCtx) {
      const isImp = profile?.units === "imperial" || profile?.preferences?.unit_system === "imperial";
      const factor = isImp ? 2.20462 : 1;
      const unitLbl = isImp ? "lb" : "kg";
      const targetLine = timeline.map(() => Number((profile.target_weight_kg * factor).toFixed(1)));
      instances.weight = new Chart(weightCtx, {
        type: "line",
        data: {
          labels,
          datasets: [
            {
              label: `Weight (${unitLbl})`,
              data: timeline.map((d) => Number((d.weight_kg * factor).toFixed(1))),
              borderColor: p.accent,
              backgroundColor: "rgba(16, 185, 129, 0.14)",
              fill: true,
              tension: 0.35,
              pointRadius: 3,
            },
            {
              label: `Target (${unitLbl})`,
              data: targetLine,
              borderColor: p.amber,
              borderDash: [5, 5],
              pointRadius: 0,
              fill: false,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { labels: { color: p.text, boxWidth: 10 } },
          },
          scales: {
            x: { ticks: { color: p.muted }, grid: { display: false } },
            y: { ticks: { color: p.muted }, grid: { color: p.grid } },
          },
        },
      });
    }

    // 3. Smartwatch Steps & Heart Rate Dual-Axis
    destroyChart("watch");
    const watchCtx = document.getElementById("watch-chart");
    if (watchCtx) {
      instances.watch = new Chart(watchCtx, {
        type: "bar",
        data: {
          labels,
          datasets: [
            {
              label: "Steps",
              data: timeline.map((d) => d.steps),
              backgroundColor: "rgba(16, 185, 129, 0.45)",
              borderRadius: 6,
              yAxisID: "y",
            },
            {
              label: "Avg HR (bpm)",
              data: timeline.map((d) => d.avg_hr),
              type: "line",
              borderColor: p.rose,
              backgroundColor: p.rose,
              tension: 0.35,
              pointRadius: 3,
              yAxisID: "y1",
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { labels: { color: p.text, boxWidth: 10 } },
          },
          scales: {
            x: { ticks: { color: p.muted }, grid: { display: false } },
            y: {
              position: "left",
              ticks: { color: p.muted },
              grid: { color: p.grid },
            },
            y1: {
              position: "right",
              ticks: { color: p.rose },
              grid: { drawOnChartArea: false },
              suggestedMin: 55,
              suggestedMax: 110,
            },
          },
        },
      });
    }
  }

  function renderMfpCaloriesChart(mealCalories, period, timeline, goalKcal) {
    if (typeof Chart === "undefined") return;
    destroyChart("mfpCalories");
    const ctx = document.getElementById("mfp-calories-chart");
    if (!ctx) return;
    const p = getPalette();

    if (period === "week") {
      const weekSlice = timeline.slice(-7);
      instances.mfpCalories = new Chart(ctx, {
        type: "bar",
        data: {
          labels: weekSlice.map((d) => d.label),
          datasets: [
            {
              label: "Calories",
              data: weekSlice.map((d) => d.calories_in),
              backgroundColor: weekSlice.map((d) =>
                d.calories_in > goalKcal ? "#ef4444" : p.accent
              ),
              borderRadius: 6,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            x: { ticks: { color: p.muted }, grid: { display: false } },
            y: { ticks: { color: p.muted }, grid: { color: p.grid } },
          },
        },
      });
      return;
    }

    const vals = [
      mealCalories.breakfast || 0,
      mealCalories.lunch || 0,
      mealCalories.dinner || 0,
      mealCalories.snack || 0,
    ];
    const hasAny = vals.some((v) => v > 0);
    instances.mfpCalories = new Chart(ctx, {
      type: "doughnut",
      data: {
        labels: ["Breakfast", "Lunch", "Dinner", "Snacks"],
        datasets: [
          {
            data: hasAny ? vals : [1, 0, 0, 0],
            backgroundColor: hasAny
              ? ["#3b82f6", p.accent, p.amber, p.indigo]
              : [p.track, p.track, p.track, p.track],
            borderWidth: 0,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "66%",
        plugins: { legend: { display: false } },
      },
    });
  }

  function renderMfpMacrosChart(carbsG, fatG, proteinG) {
    if (typeof Chart === "undefined") return;
    destroyChart("mfpMacros");
    const ctx = document.getElementById("mfp-macros-chart");
    if (!ctx) return;
    const p = getPalette();
    const kcalVals = [carbsG * 4, fatG * 9, proteinG * 4];
    const hasAny = kcalVals.some((v) => v > 0);

    instances.mfpMacros = new Chart(ctx, {
      type: "doughnut",
      data: {
        labels: ["Carbohydrates", "Fat", "Protein"],
        datasets: [
          {
            data: hasAny ? kcalVals : [1, 0, 0],
            backgroundColor: hasAny ? [p.amber, p.rose, p.indigo] : [p.track, p.track, p.track],
            borderWidth: 0,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "66%",
        plugins: { legend: { display: false } },
      },
    });
  }

  return { renderCalorieRing, renderAllCharts, renderMfpCaloriesChart, renderMfpMacrosChart, renderMiniSparkline };
})();
