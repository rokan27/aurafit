/* Crisp SVG Calorie Ring & Chart.js Analytics Helpers */

const AuraCharts = (() => {
  const instances = {};

  function getPalette() {
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    return {
      text: dark ? "#e5e7eb" : "#374151",
      muted: dark ? "#9ca3af" : "#6b7280",
      grid: dark ? "rgba(255,255,255,0.07)" : "rgba(0,0,0,0.06)",
      accent: dark ? "#34d399" : "#10b981",
      indigo: "#6366f1",
      amber: "#f59e0b",
      rose: "#ec4899",
      track: dark ? "#1f242d" : "#eceae4",
    };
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
          cx="70" cy="70" r="${r}"
          fill="none"
          stroke="${strokeColor}"
          stroke-width="11"
          stroke-linecap="round"
          stroke-dasharray="${dash.toFixed(1)} ${circ.toFixed(1)}"
          transform="rotate(-90 70 70)"
        />
        <text x="70" y="65" text-anchor="middle" fill="${p.text}" font-size="22" font-weight="700">
          ${centerVal}
        </text>
        <text x="70" y="84" text-anchor="middle" fill="${p.muted}" font-size="11" font-weight="600">
          ${centerSub}
        </text>
      </svg>
    `;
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

  return { renderCalorieRing, renderAllCharts, renderMfpCaloriesChart, renderMfpMacrosChart };
})();
