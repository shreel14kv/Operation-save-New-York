/**
 * Leaflet + OpenStreetMap Integrations for Operation: Save New York
 * Category-distinct markers + severity color coding + skeleton loading & tile fallback
 */
(function () {
  const SEVERITY_COLORS = {
    Critical: "#B91C1C",
    High: "#B45309",
    Medium: "#0F4C81",
    Low: "#475569",
  };

  const CATEGORY_ICONS = {
    "Fire": "bi-fire",
    "Explosion": "bi-exclamation-diamond-fill",
    "Structural Collapse": "bi-building-exclamation",
    "Gas Leak / Hazmat": "bi-droplet-half",
    "Flood / Power Outage": "bi-lightning-charge-fill",
    "Medical / Mass Casualty": "bi-heart-pulse-fill",
    "Traffic / Transit Disruption": "bi-cone-striped",
    "Earthquake / Severe Weather": "bi-tsunami",
  };

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function makeCategoryIcon(incidentType, severity, status) {
    const bg = status === "Resolved" ? "#15803D" : (SEVERITY_COLORS[severity] || "#475569");
    const iconCls = CATEGORY_ICONS[incidentType] || "bi-exclamation-circle-fill";
    const size = severity === "Critical" && status !== "Resolved" ? 30 : 26;
    return L.divIcon({
      className: "osny-category-marker",
      html: `<div style="display:flex;align-items:center;justify-content:center;width:${size}px;height:${size}px;border-radius:4px;background:${bg};color:#ffffff;border:2px solid #ffffff;box-shadow:0 2px 6px rgba(11,23,38,0.4);font-size:13px;"><i class="bi ${iconCls}"></i></div>`,
      iconSize: [size, size],
      iconAnchor: [size / 2, size / 2],
    });
  }

  function makeTeamIcon(isFree) {
    const bg = isFree ? "#15803D" : "#334155";
    return L.divIcon({
      className: "osny-team-marker",
      html: `<div style="display:flex;align-items:center;justify-content:center;width:24px;height:24px;border-radius:50%;background:${bg};color:#fff;font-size:11px;font-weight:700;border:2px solid #fff;box-shadow:0 2px 5px rgba(11,23,38,0.4);"><i class="bi bi-shield-fill"></i></div>`,
      iconSize: [24, 24],
      iconAnchor: [12, 12],
    });
  }

  function attachTileLayer(map, container) {
    const tiles = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
    });
    let tileFailed = false;
    tiles.on("tileerror", () => {
      if (tileFailed) return;
      tileFailed = true;
      const note = container.parentElement?.querySelector("[data-map-tile-warning]");
      if (note) note.classList.remove("d-none");
    });
    tiles.addTo(map);
  }

  function hideSkeleton(container) {
    const skel = container.parentElement?.querySelector("[data-map-skeleton]");
    if (skel) skel.classList.add("d-none");
  }

  // 1) Report Form Interactive Pin Picker
  const pickerEl = document.getElementById("reportMapPicker");
  if (pickerEl && typeof L !== "undefined") {
    const latInput = document.getElementById("latitudeInput");
    const lngInput = document.getElementById("longitudeInput");
    const localitySelect = document.getElementById("reportLocality");
    const initLat = parseFloat(latInput?.value) || 40.7549;
    const initLng = parseFloat(lngInput?.value) || -73.9840;

    const map = L.map(pickerEl).setView([initLat, initLng], 12);
    attachTileLayer(map, pickerEl);

    const marker = L.marker([initLat, initLng], { draggable: true }).addTo(map);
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
    hideSkeleton(pickerEl);
  }

  // 2) Incident Detail Read-only Map
  const detailMapEl = document.getElementById("incidentDetailMap");
  if (detailMapEl && typeof L !== "undefined") {
    const lat = parseFloat(detailMapEl.dataset.lat) || 40.7128;
    const lng = parseFloat(detailMapEl.dataset.lng) || -74.0060;
    const severity = detailMapEl.dataset.severity || "High";
    const incType = detailMapEl.dataset.type || "Fire";
    const status = detailMapEl.dataset.status || "Reported";
    const title = detailMapEl.dataset.title || "Incident Location";

    const map = L.map(detailMapEl).setView([lat, lng], 14);
    attachTileLayer(map, detailMapEl);

    L.marker([lat, lng], {
      icon: makeCategoryIcon(incType, severity, status),
    })
      .addTo(map)
      .bindPopup(`<strong>${escapeHtml(title)}</strong><br>${escapeHtml(incType)} &bull; ${escapeHtml(severity)}`)
      .openPopup();
    hideSkeleton(detailMapEl);
  }

  // 3) Reusable Live Emergency Map Initializer (Homepage Public Map, Coordinator Map, Full /map)
  function initOperationsMap(mapEl, options = {}) {
    if (!mapEl || typeof L === "undefined") return;
    const endpoint = mapEl.dataset.apiEndpoint || "/api/incidents/map";
    const isPublic = mapEl.dataset.publicMap === "true";

    const map = L.map(mapEl).setView([40.7306, -73.9352], 11);
    attachTileLayer(map, mapEl);

    const incidentLayer = L.layerGroup().addTo(map);
    const teamLayer = L.layerGroup().addTo(map);

    const statusSel = options.statusSel || null;
    const severitySel = options.severitySel || null;
    const typeSel = options.typeSel || null;
    const showTeamsChk = options.showTeamsChk || null;
    const countLabel = options.countLabel || null;
    const selectedPanel = options.selectedPanel || null;

    const renderSelectedPanel = (inc) => {
      if (!selectedPanel) return;
      const tag = inc.is_demo ? "DEMO DATA" : "LIVE REPORT";
      selectedPanel.innerHTML = `
        <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
          <span class="font-mono small fw-bold text-dark">${escapeHtml(inc.tracking_code)}</span>
          <span class="${inc.is_demo ? "badge-demo" : "badge-live"}">${tag}</span>
        </div>
        <h3 class="h6 fw-bold mb-1">${escapeHtml(inc.title)}</h3>
        <div class="small text-secondary mb-2">
          <div><strong>Category:</strong> ${escapeHtml(inc.incident_type)}</div>
          <div><strong>Severity:</strong> ${escapeHtml(inc.severity)} | <strong>Status:</strong> ${escapeHtml(inc.status)}</div>
          <div><strong>Affected Locality:</strong> ${escapeHtml(inc.locality)}, ${escapeHtml(inc.borough)}</div>
          <div><strong>Address:</strong> ${escapeHtml(inc.address)}</div>
          <div><strong>Assigned Squad:</strong> ${escapeHtml(inc.assigned_team_name || "Awaiting dispatch")}</div>
          ${typeof inc.volunteer_count === "number" ? `<div><strong>Assigned Volunteers:</strong> ${inc.volunteer_count}</div>` : ""}
        </div>
        ${isPublic ? `<a href="/auth/login" class="btn btn-sm btn-navy w-100">Sign In to Manage or Volunteer</a>` : `<a href="/incidents/${inc.id}" class="btn btn-sm btn-navy w-100">Open Full Incident Record</a>`}
      `;
    };

    const loadMapData = async () => {
      try {
        const params = new URLSearchParams();
        if (statusSel?.value) params.set("status", statusSel.value);
        if (severitySel?.value) params.set("severity", severitySel.value);
        if (typeSel?.value) params.set("incident_type", typeSel.value);

        const res = await fetch(`${endpoint}?${params.toString()}`, { credentials: "same-origin" });
        if (!res.ok) return;
        const data = await res.json();

        incidentLayer.clearLayers();
        teamLayer.clearLayers();

        const bounds = [];
        const incidents = data.incidents || [];
        incidents.forEach((inc) => {
          const marker = L.marker([inc.latitude, inc.longitude], {
            icon: makeCategoryIcon(inc.incident_type, inc.severity, inc.status),
          });
          const dataBadge = inc.is_demo ? "[DEMO]" : "[LIVE]";
          const volLine =
            typeof inc.volunteer_count === "number"
              ? `<div><strong>Volunteers Assigned:</strong> ${inc.volunteer_count}</div>`
              : "";
          const actionLink = isPublic
            ? `<a href="/auth/login" class="btn btn-sm btn-dark text-white w-100 mt-2">Sign In for Operations View</a>`
            : `<a href="/incidents/${inc.id}" class="btn btn-sm btn-dark text-white w-100 mt-2">Open Incident Details</a>`;

          marker.bindPopup(`
            <div style="min-width:225px;font-family:inherit;">
              <div style="font-size:11px;font-weight:700;color:#526071;">${escapeHtml(inc.tracking_code)} &bull; ${escapeHtml(dataBadge)}</div>
              <div style="font-weight:700;font-size:14px;margin:2px 0 6px;">${escapeHtml(inc.title)}</div>
              <div style="font-size:12px;line-height:1.45;">
                <div><strong>Category:</strong> ${escapeHtml(inc.incident_type)}</div>
                <div><strong>Severity:</strong> ${escapeHtml(inc.severity)} | <strong>Status:</strong> ${escapeHtml(inc.status)}</div>
                <div><strong>Locality:</strong> ${escapeHtml(inc.locality)} (${escapeHtml(inc.borough)})</div>
                <div><strong>Squad:</strong> ${escapeHtml(inc.assigned_team_name || "Unassigned")}</div>
                ${volLine}
              </div>
              ${actionLink}
            </div>
          `);
          marker.on("click", () => renderSelectedPanel(inc));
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
                `Base: ${escapeHtml(team.base_locality)}`
            );
            tMarker.addTo(teamLayer);
          });
        }

        if (countLabel) {
          countLabel.textContent = `${incidents.length} location(s) plotted`;
        }
        if (bounds.length > 0) {
          map.fitBounds(bounds, { padding: [32, 32], maxZoom: 13 });
        }
      } finally {
        hideSkeleton(mapEl);
      }
    };

    [statusSel, severitySel, typeSel, showTeamsChk].forEach((el) => {
      if (el) el.addEventListener("change", loadMapData);
    });
    loadMapData();
  }

  // Homepage Public Map
  const publicMapEl = document.getElementById("publicNycMap");
  if (publicMapEl) {
    initOperationsMap(publicMapEl, {
      selectedPanel: document.getElementById("publicMapSelectedDetail"),
      countLabel: document.getElementById("publicMapCount"),
    });
  }

  // Coordinator Embedded Operations Map
  const coordMapEl = document.getElementById("coordinatorOpsMap");
  if (coordMapEl) {
    initOperationsMap(coordMapEl, {
      countLabel: document.getElementById("coordMapCount"),
    });
  }

  // Full Live NYC Map (/map)
  const fullMapEl = document.getElementById("nycLiveMap");
  if (fullMapEl) {
    initOperationsMap(fullMapEl, {
      statusSel: document.getElementById("mapFilterStatus"),
      severitySel: document.getElementById("mapFilterSeverity"),
      typeSel: document.getElementById("mapFilterType"),
      showTeamsChk: document.getElementById("mapToggleTeams"),
      countLabel: document.getElementById("mapIncidentCount"),
      selectedPanel: document.getElementById("fullMapSelectedDetail"),
    });
  }
})();
