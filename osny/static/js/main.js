/**
 * Core interactions, form loading indicators, confirmation dialogs, and toast alerts
 * for Operation: Save New York
 */
(function () {
  window.osnyToast = function (message, category = "info") {
    const stack = document.getElementById("osnyToastStack");
    if (!stack || typeof bootstrap === "undefined") return;

    const palette = {
      success: "text-bg-success",
      danger: "text-bg-danger",
      warning: "text-bg-warning",
      info: "text-bg-dark",
    };
    const cls = palette[category] || "text-bg-dark";

    const toastEl = document.createElement("div");
    toastEl.className = `toast align-items-center border-0 ${cls}`;
    toastEl.setAttribute("role", "status");
    toastEl.setAttribute("aria-live", "polite");

    const flex = document.createElement("div");
    flex.className = "d-flex";

    const body = document.createElement("div");
    body.className = "toast-body small fw-semibold";
    body.textContent = message;

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn-close btn-close-white me-2 m-auto";
    closeBtn.setAttribute("data-bs-dismiss", "toast");
    closeBtn.setAttribute("aria-label", "Close");

    flex.appendChild(body);
    flex.appendChild(closeBtn);
    toastEl.appendChild(flex);
    stack.appendChild(toastEl);

    const toast = new bootstrap.Toast(toastEl, { delay: 4500 });
    toastEl.addEventListener("hidden.bs.toast", () => toastEl.remove());
    toast.show();
  };

  document.addEventListener("DOMContentLoaded", () => {
    // 1. Cascading Borough -> Locality selector with optional custom locality input
    document.querySelectorAll("[data-locality-group]").forEach((container) => {
      const boroughSelect = container.querySelector("[data-borough-select]");
      const localitySelect = container.querySelector("[data-locality-select]");
      const customWrap = container.querySelector("[data-custom-locality-wrap]");
      const customInput = container.querySelector("[data-custom-locality-input]");
      if (!boroughSelect || !localitySelect) return;

      const toggleCustom = () => {
        if (!customWrap) return;
        const isCustom = localitySelect.value === "__custom__";
        customWrap.classList.toggle("d-none", !isCustom);
        if (customInput) customInput.required = isCustom;
      };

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
          if (matches && opt.selected) currentValid = true;
        });
        if (!currentValid && localitySelect.value !== "__custom__") {
          const firstMatch = options.find((o) => !o.hidden && o.value && o.value !== "__custom__");
          if (firstMatch) localitySelect.value = firstMatch.value;
        }
        toggleCustom();
        localitySelect.dispatchEvent(new CustomEvent("osny:locality-changed", { bubbles: true }));
      };

      boroughSelect.addEventListener("change", filterLocalities);
      localitySelect.addEventListener("change", () => {
        toggleCustom();
        localitySelect.dispatchEvent(new CustomEvent("osny:locality-changed", { bubbles: true }));
      });
      filterLocalities();
    });

    // 2. Demo role quick-fill buttons on Login page
    document.querySelectorAll("[data-demo-user]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const identifierInput = document.getElementById("loginIdentifier");
        const passwordInput = document.getElementById("loginPassword");
        if (identifierInput && passwordInput) {
          identifierInput.value = btn.dataset.demoUser;
          passwordInput.value = btn.dataset.demoPass || "SaveNY2026!";
          identifierInput.focus();
          window.osnyToast(`Loaded demo credentials for ${btn.dataset.demoUser}.`, "info");
        }
      });
    });

    // 3. Role-specific Squad selector on Registration page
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

    // 4. Optional Volunteer Registration progressive toggle on Reporting Form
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

    // 5. Coordinator Assign Response Squad Modal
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

    // 6. Coordinator Assign Volunteer Task Modal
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
        if (locInput) locInput.value = `${locality}, New York, NY`;
        if (incSelect && incidentId) incSelect.value = incidentId;
      });
    }

    // 7. Confirmation Dialog Handler for Critical Actions
    const confirmModalEl = document.getElementById("osnyConfirmModal");
    let pendingForm = null;
    if (confirmModalEl && typeof bootstrap !== "undefined") {
      const confirmModal = new bootstrap.Modal(confirmModalEl);
      const confirmMsgEl = document.getElementById("osnyConfirmMessage");
      const confirmProceedBtn = document.getElementById("osnyConfirmProceed");

      document.querySelectorAll("form[data-confirm]").forEach((form) => {
        form.addEventListener("submit", (e) => {
          if (form.dataset.confirmed === "true") return;
          e.preventDefault();
          pendingForm = form;
          if (confirmMsgEl) confirmMsgEl.textContent = form.dataset.confirm;
          confirmModal.show();
        });
      });

      if (confirmProceedBtn) {
        confirmProceedBtn.addEventListener("click", () => {
          if (pendingForm) {
            pendingForm.dataset.confirmed = "true";
            confirmModal.hide();
            pendingForm.requestSubmit();
            pendingForm = null;
          }
        });
      }
    }

    // 8. Form Submit Loading Spinner (prevents accidental double submissions)
    document.querySelectorAll("form[data-submit-loading]").forEach((form) => {
      form.addEventListener("submit", () => {
        if (form.dataset.confirm && form.dataset.confirmed !== "true") return;
        const btn = form.querySelector('button[type="submit"]');
        if (btn && !btn.disabled) {
          btn.disabled = true;
          const label = btn.dataset.loadingText || "Processing...";
          btn.innerHTML = `<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>${label}`;
        }
      });
    });

    // 9. Surface server flash alerts as non-intrusive toast hints as well if flagged
    document.querySelectorAll("[data-flash-toast]").forEach((el) => {
      window.osnyToast(el.dataset.flashToast, el.dataset.flashCategory || "info");
    });

    // 10. Graceful fallback for any image load failure
    document.querySelectorAll("img[data-fallback-src]").forEach((img) => {
      img.addEventListener("error", function handleImgErr() {
        const fb = img.dataset.fallbackSrc;
        if (fb && img.getAttribute("src") !== fb) {
          img.removeEventListener("error", handleImgErr);
          img.src = fb;
        }
      });
    });
  });
})();
