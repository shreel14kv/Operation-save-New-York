/**
 * Core interactive helpers for Operation: Save New York
 */
document.addEventListener("DOMContentLoaded", () => {
  // 1. Cascading Borough -> Locality selector with optional custom locality input
  document.querySelectorAll("[data-locality-group]").forEach((container) => {
    const boroughSelect = container.querySelector("[data-borough-select]");
    const localitySelect = container.querySelector("[data-locality-select]");
    const customWrap = container.querySelector("[data-custom-locality-wrap]");
    const customInput = container.querySelector("[data-custom-locality-input]");
    if (!boroughSelect || !localitySelect) return;

    const filterLocalities = () => {
      const selectedBorough = boroughSelect.value;
      const options = Array.from(localitySelect.options);
      let currentValid = false;
      options.forEach((opt) => {
        if (!opt.value || opt.value === "__custom__") {
          opt.hidden = false;
          return;
        }
        const optBorough = opt.dataset.borough || "";
        const matches = !selectedBorough || optBorough === selectedBorough;
        opt.hidden = !matches;
        if (matches && opt.selected) {
          currentValid = true;
        }
      });
      if (!currentValid && localitySelect.value !== "__custom__") {
        const firstMatch = options.find((o) => !o.hidden && o.value && o.value !== "__custom__");
        if (firstMatch) localitySelect.value = firstMatch.value;
      }
      toggleCustom();
      localitySelect.dispatchEvent(new CustomEvent("osny:locality-changed", { bubbles: true }));
    };

    const toggleCustom = () => {
      if (!customWrap) return;
      const isCustom = localitySelect.value === "__custom__";
      customWrap.classList.toggle("d-none", !isCustom);
      if (customInput) customInput.required = isCustom;
    };

    boroughSelect.addEventListener("change", filterLocalities);
    localitySelect.addEventListener("change", () => {
      toggleCustom();
      localitySelect.dispatchEvent(new CustomEvent("osny:locality-changed", { bubbles: true }));
    });
    filterLocalities();
  });

  // 2. Demo quick-fill buttons on Login page
  document.querySelectorAll("[data-demo-user]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const identifierInput = document.getElementById("loginIdentifier");
      const passwordInput = document.getElementById("loginPassword");
      if (identifierInput && passwordInput) {
        identifierInput.value = btn.dataset.demoUser;
        passwordInput.value = btn.dataset.demoPass || "SaveNY2026!";
        identifierInput.focus();
      }
    });
  });

  // 3. Role-specific Squad dropdown toggle on Registration page
  const regRoleSelect = document.getElementById("registerRole");
  const squadWrap = document.getElementById("responderSquadWrap");
  const squadSelect = document.getElementById("registerTeamId");
  if (regRoleSelect && squadWrap) {
    const syncRoleUI = () => {
      const isResponder = regRoleSelect.value === "responder";
      squadWrap.classList.toggle("d-none", !isResponder);
      if (squadSelect) squadSelect.required = isResponder;
    };
    regRoleSelect.addEventListener("change", syncRoleUI);
    syncRoleUI();
  }

  // 4. Optional Volunteer Registration toggle on Emergency Reporting Form
  const volRadios = document.querySelectorAll('input[name="volunteer_choice"]');
  const volSection = document.getElementById("volunteerRegistrationSection");
  if (volRadios.length && volSection) {
    const reqFields = volSection.querySelectorAll("[data-vol-required]");
    const syncVolunteerSection = () => {
      const selected = document.querySelector('input[name="volunteer_choice"]:checked');
      const isYes = selected && selected.value === "yes";
      volSection.classList.toggle("d-none", !isYes);
      reqFields.forEach((el) => {
        el.required = isYes;
      });
    };
    volRadios.forEach((r) => r.addEventListener("change", syncVolunteerSection));
    syncVolunteerSection();
  }

  // 5. Coordinator Assign Team Modal population
  const assignModal = document.getElementById("assignTeamModal");
  if (assignModal) {
    assignModal.addEventListener("show.bs.modal", (event) => {
      const trigger = event.relatedTarget;
      if (!trigger) return;
      const incidentId = trigger.dataset.incidentId;
      const trackingCode = trigger.dataset.trackingCode;
      const incidentTitle = trigger.dataset.incidentTitle;
      const form = assignModal.querySelector("form");
      const titleEl = assignModal.querySelector("[data-modal-incident-title]");
      if (form) form.action = `/coordinator/incidents/${incidentId}/assign`;
      if (titleEl) titleEl.textContent = `${trackingCode}: ${incidentTitle}`;
    });
  }

  // 6. Coordinator Assign Volunteer Task Modal population
  const assignVolModal = document.getElementById("assignVolunteerModal");
  if (assignVolModal) {
    assignVolModal.addEventListener("show.bs.modal", (event) => {
      const trigger = event.relatedTarget;
      if (!trigger) return;
      const appId = trigger.dataset.appId;
      const volName = trigger.dataset.volName;
      const locality = trigger.dataset.locality;
      const incidentId = trigger.dataset.incidentId;
      const form = assignVolModal.querySelector("form");
      const nameEl = assignVolModal.querySelector("[data-modal-vol-name]");
      const locInput = assignVolModal.querySelector('input[name="task_location"]');
      const incSelect = assignVolModal.querySelector('select[name="incident_id"]');
      if (form) form.action = `/coordinator/volunteers/${appId}/assign`;
      if (nameEl) nameEl.textContent = `${volName} (${locality})`;
      if (locInput && !locInput.value) locInput.value = `${locality}, New York, NY`;
      if (incSelect && incidentId) incSelect.value = incidentId;
    });
  }
});
