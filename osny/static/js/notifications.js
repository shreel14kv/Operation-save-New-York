/**
 * Live Notification Bell polling & safe DOM updates for Operation: Save New York
 */
document.addEventListener("DOMContentLoaded", () => {
  const bellBadge = document.getElementById("notifBellBadge");
  const notifList = document.getElementById("notifDropdownList");
  if (!bellBadge || !notifList) return;

  const refreshUnread = async () => {
    try {
      const res = await fetch("/api/notifications/unread", { credentials: "same-origin" });
      if (!res.ok) return;
      const data = await res.json();
      const count = Number(data.unread_count || 0);
      bellBadge.textContent = count > 99 ? "99+" : String(count);
      bellBadge.classList.toggle("d-none", count === 0);

      notifList.innerHTML = "";
      if (!data.recent || data.recent.length === 0) {
        const empty = document.createElement("div");
        empty.className = "px-3 py-3 text-muted small text-center";
        empty.textContent = "No alerts in your notification feed.";
        notifList.appendChild(empty);
        return;
      }

      data.recent.forEach((item) => {
        const link = document.createElement("a");
        link.href = `/notifications/${item.id}`;
        const sevCls = item.severity ? `notif-priority-${item.severity}` : "";
        link.className = `dropdown-item py-2 px-3 border-bottom text-wrap ${sevCls} ${
          item.is_read ? "" : "notif-item-unread"
        }`;

        const topRow = document.createElement("div");
        topRow.className = "d-flex justify-content-between align-items-center gap-2";

        const titleSpan = document.createElement("strong");
        titleSpan.className = "small text-dark";
        titleSpan.textContent = item.title;

        const sevSpan = document.createElement("span");
        const badgeStyle =
          item.severity === "Critical"
            ? "badge-critical"
            : item.severity === "High"
            ? "badge-high"
            : item.notification_type === "volunteer_update"
            ? "status-dispatched"
            : "badge-low";
        sevSpan.className = `osny-badge ${badgeStyle}`;
        sevSpan.textContent =
          item.notification_type === "volunteer_update" ? "Volunteer" : (item.severity || "Update");

        topRow.appendChild(titleSpan);
        topRow.appendChild(sevSpan);

        const bodyP = document.createElement("div");
        bodyP.className = "small text-secondary mt-1";
        bodyP.textContent = item.message;

        link.appendChild(topRow);
        link.appendChild(bodyP);
        notifList.appendChild(link);
      });
    } catch (_err) {
      // Ignore transient background poll errors
    }
  };

  setInterval(refreshUnread, 25000);
});
