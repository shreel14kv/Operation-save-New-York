/**
 * Leaflet + OpenStreetMap integrations:
 * 1) Full NYC Incident & Team Map (/map)
 * 2) Interactive Location Pin Picker (/reporter/report)
 * 3) Incident Detail Mini-Map (/incidents/<id>)
 */
(function () {
  const SEVERITY_COLORS = {
    Critical: "#dc2626",
    High: "#ea580c",
    Medium: "#ca8a04",
    Low: "#0284c7",
  };

  function makeCircleIcon(color, size = 16) {
    return L.divIcon({
      className: "osny-map-marker",
      html: `<span style="display:block;width:${size}px;height:${size}px;border-radius:50%;background:${color};border:3px solid #ffffff;box-shadow:0 2px 6px rgba(0,0,0,0.45);"></span>`,
      iconSize: [size, size],
      iconAnchor: [size / 2, size / 2],
    });
  }

  function makeTeamIcon(isFree) {
    const bg = isFree ? "#16a34a" : "#64748b";
    return L.divIcon({
      className: "osny-team-marker",
      html: `<span style="display:flex;align-items:center;justify-content:center;width:24px;height:24px;border-radius:6px;background:${bg};color:#fff;font-size:11px;font-weight:800;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.45);">4</span>`,
      iconSize: [24, 24],
      iconAnchor: [12, 12],
    });
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // 1) Report Incident Pin Picker Map
  const pickerEl = document.getElementById("reportMapPicker");
  if (pickerEl && typeof L !== "undefined") {
    const latInput = document.getElementById("latitudeInput");
    const lngInput = document.getElementById("longitudeInput");
    const localitySelect = document.getElementById("reportLocality");
    const initLat = parseFloat(latInput?.value) || 40.7549;
    const initLng = parseFloat(lngInput?.value) || -73.9840;

    const map = L.map(pickerEl).setView([initLat, initLng], 12);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);

    let marker = L.marker([initLat, initLng], { draggable: true }).addTo(map);
    const updateCoords = (lat, lng) => {
      if (latInput) latInput.value = lat.toFixed(5);
      if (lngInput) lngInput.value = lng.toFixed(5);
    };

    map.on("click", (e) => {
      marker.setLatLng(e.latlng);
      updateCoords(e.latlng.lat, e.latlng.lng);
    });

    marker.on("dragend", () => {
      const pos = marker.getLatLng();
      updateCoords(pos.lat, pos.lng);
    });

    if (localitySelect) {
      localitySelect.addEventListener("osny:locality-changed", () => {
        const opt = localitySelect.options[localitySelect.selectedIndex];
        if (opt && opt.dataset.lat && opt.dataset.lng) {
          const lat = parseFloat(opt.dataset.lat);
          const lng = parseFloat(opt.dataset.lng);
          marker.setLatLng([lat, lng]);
          map.setView([lat, lng], 13);
          updateCoords(lat, lng);
        }
      });
    }
  }

  // 2) Incident Detail Read-only Mini-Map
  const detailMapEl = document.getElementById("incidentDetailMap");
  if (detailMapEl && typeof L !== "undefined") {
    const lat = parseFloat(detailMapEl.dataset.lat) || 40.7128;
    const lng = parseFloat(detailMapEl.dataset.lng) || -74.0060;
    const severity = detailMapEl.dataset.severity || "High";
    const title = detailMapEl.dataset.title || "Incident Location";

    const map = L.map(detailMapEl).setView([lat, lng], 14);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);

    L.marker([lat, lng], {
      icon: makeCircleIcon(SEVERITY_COLORS[severity] || "#dc2626", 18),
    })
      .addTo(map)
      .bindPopup(`<strong>${escapeHtml(title)}</strong><br>${escapeHtml(severity)} Severity`)
      .openPopup();
  }

  // 3) Full NYC Command Map (/map)
  const fullMapEl = document.getElementById("nycLiveMap");
  if (fullMapEl && typeof L !== "undefined") {
    const map = L.map(fullMapEl).setView([40.7306, -73.9352], 11);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);

    const incidentLayer = L.layerGroup().addTo(map);
    const teamLayer = L.layerGroup().addTo(map);

    const statusSel = document.getElementById("mapFilterStatus");
    const severitySel = document.getElementById("mapFilterSeverity");
    const typeSel = document.getElementById("mapFilterType");
    const showTeamsChk = document.getElementById("mapToggleTeams");
    const countLabel = document.getElementById("mapIncidentCount");

    const loadMapData = async () => {
      const params = new URLSearchParams();
      if (statusSel?.value) params.set("status", statusSel.value);
      if (severitySel?.value) params.set("severity", severitySel.value);
      if (typeSel?.value) params.set("incident_type", typeSel.value);

      const res = await fetch(`/api/incidents/map?${params.toString()}`, {
        credentials: "same-origin",
      });
      if (!res.ok) return;
      const data = await res.json();

      incidentLayer.clearLayers();
      teamLayer.clearLayers();

      const bounds = [];
      (data.incidents || []).forEach((inc) => {
        const color =
          inc.status === "Resolved"
            ? "#16a34a"
            : SEVERITY_COLORS[inc.severity] || "#0284c7";
        const marker = L.marker([inc.latitude, inc.longitude], {
          icon: makeCircleIcon(color, inc.severity === "Critical" ? 18 : 15),
        });

        const popupHtml = `
          <div style="min-width:220px;">
            <div style="font-size:11px;font-weight:700;color:#64748b;">${escapeHtml(inc.tracking_code)} &bull; ${escapeHtml(inc.incident_type)}</div>
            <div style="font-weight:700;font-size:14px;margin:2px 0;">${escapeHtml(inc.title)}</div>
            <div style="font-size:12px;margin-bottom:6px;">
              <strong>Severity:</strong> ${escapeHtml(inc.severity)} |
              <strong>Status:</strong> ${escapeHtml(inc.status)}<br>
              <strong>Locality:</strong> ${escapeHtml(inc.locality)} (${escapeHtml(inc.borough)})<br>
              <strong>Priority Score:</strong> ${escapeHtml(inc.priority_score)}<br>
              <strong>Team:</strong> ${escapeHtml(inc.assigned_team_name || "Unassigned")}
            </div>
            <a href="/incidents/${inc.id}" class="btn btn-sm btn-primary text-white w-100">Open Incident Details</a>
          </div>
        `;
        marker.bindPopup(popupHtml);
        marker.addTo(incidentLayer);
        bounds.push([inc.latitude, inc.longitude]);
      });

      if (!showTeamsChk || showTeamsChk.checked) {
        (data.teams || []).forEach((team) => {
          const tMarker = L.marker([team.base_lat, team.base_lng], {
            icon: makeTeamIcon(team.status === "Free"),
          });
          tMarker.bindPopup(
            `<strong>${escapeHtml(team.name)} (${escapeHtml(team.code)})</strong><br>` +
              `Status: <strong>${escapeHtml(team.status)}</strong><br>` +
              `Leader: ${escapeHtml(team.leader_name)}<br>` +
              `Base: ${escapeHtml(team.base_locality)}`
          );
          tMarker.addTo(teamLayer);
        });
      }

      if (countLabel) {
        countLabel.textContent = `${(data.incidents || []).length} incident(s) plotted`;
      }
      if (bounds.length > 0) {
        map.fitBounds(bounds, { padding: [40, 40], maxZoom: 14 });
      }
    };

    [statusSel, severitySel, typeSel, showTeamsChk].forEach((el) => {
      if (el) el.addEventListener("change", loadMapData);
    });
    loadMapData();
  }
})();
