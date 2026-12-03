/**
 * Chart.js Analytics Dashboard visualizations for Operation: Save New York
 */
document.addEventListener("DOMContentLoaded", () => {
  const dataEl = document.getElementById("analyticsDataJson");
  if (!dataEl || typeof Chart === "undefined") return;

  const payload = JSON.parse(dataEl.textContent || "{}");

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
            borderColor: "#2563eb",
            backgroundColor: "rgba(37, 99, 235, 0.14)",
            fill: true,
            tension: 0.35,
            borderWidth: 2.5,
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
              "#dc2626",
              "#ea580c",
              "#ca8a04",
              "#0284c7",
              "#7c3aed",
              "#16a34a",
              "#475569",
            ],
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
            backgroundColor: "#0ea5e9",
            borderRadius: 6,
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
            backgroundColor: "#2563eb",
            borderRadius: 6,
          },
          {
            label: "Avg Resolution Time (min)",
            data: payload.response_times.avg_resolve_minutes,
            backgroundColor: "#16a34a",
            borderRadius: 6,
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
            backgroundColor: ["#64748b", "#2563eb", "#f59e0b", "#16a34a"],
            borderRadius: 6,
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
