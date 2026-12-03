/**
 * Chart.js Analytics Dashboard visualizations for Operation: Save New York
 */
document.addEventListener("DOMContentLoaded", () => {
  const dataEl = document.getElementById("analyticsDataJson");
  if (!dataEl || typeof Chart === "undefined") return;

  const payload = JSON.parse(dataEl.textContent || "{}");
  Chart.defaults.font.family = "'IBM Plex Sans', sans-serif";
  Chart.defaults.color = "#475569";

  const trendCtx = document.getElementById("trendChart");
  if (trendCtx && payload.trends) {
    new Chart(trendCtx, {
      type: "line",
      data: {
        labels: payload.trends.labels,
        datasets: [
          {
            label: "Reported Incidents",
            data: payload.trends.counts,
            borderColor: "#0B1726",
            backgroundColor: "rgba(11, 23, 38, 0.08)",
            fill: true,
            tension: 0.25,
            borderWidth: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }

  const typeCtx = document.getElementById("typeChart");
  if (typeCtx && payload.by_type) {
    new Chart(typeCtx, {
      type: "doughnut",
      data: {
        labels: payload.by_type.labels,
        datasets: [
          {
            data: payload.by_type.counts,
            backgroundColor: [
              "#B91C1C",
              "#B45309",
              "#0F4C81",
              "#15803D",
              "#475569",
              "#1E293B",
              "#94A3B8",
              "#0D9488",
            ],
            borderWidth: 1,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
      },
    });
  }

  const boroughCtx = document.getElementById("boroughChart");
  if (boroughCtx && payload.by_borough) {
    new Chart(boroughCtx, {
      type: "bar",
      data: {
        labels: payload.by_borough.labels,
        datasets: [
          {
            label: "Incidents",
            data: payload.by_borough.counts,
            backgroundColor: "#0F4C81",
            borderRadius: 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }

  const responseCtx = document.getElementById("responseTimeChart");
  if (responseCtx && payload.response_times) {
    new Chart(responseCtx, {
      type: "bar",
      data: {
        labels: payload.response_times.labels,
        datasets: [
          {
            label: "Avg Dispatch Time (min)",
            data: payload.response_times.avg_dispatch_minutes,
            backgroundColor: "#1D4ED8",
            borderRadius: 3,
          },
          {
            label: "Avg Resolution Time (min)",
            data: payload.response_times.avg_resolve_minutes,
            backgroundColor: "#15803D",
            borderRadius: 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { y: { beginAtZero: true } },
      },
    });
  }

  const statusCtx = document.getElementById("statusChart");
  if (statusCtx && payload.by_status) {
    new Chart(statusCtx, {
      type: "bar",
      data: {
        labels: payload.by_status.labels,
        datasets: [
          {
            label: "Lifecycle Count",
            data: payload.by_status.counts,
            backgroundColor: ["#475569", "#1D4ED8", "#B45309", "#15803D"],
            borderRadius: 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      },
    });
  }
});
