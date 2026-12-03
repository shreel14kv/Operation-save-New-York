/**
 * ResQ AI — Intelligent Emergency Assistance Chatbot UI Controller
 */
(function () {
  const WELCOME_TEXT = {
    en: "Hello! I am ResQ AI, your emergency assistance companion. You can ask me about disaster preparedness, basic safety measures, emergency response and how to help people around you. If you are facing an immediate emergency, contact local emergency services first.",
    hi: "नमस्ते! मैं ResQ AI हूँ, आपका आपातकालीन सहायता साथी। आप मुझसे आपदा तैयारी, बुनियादी सुरक्षा उपायों, आपातकालीन प्रतिक्रिया और आसपास के लोगों की सुरक्षित मदद करने के बारे में पूछ सकते हैं। यदि आप तत्काल खतरे में हैं, तो पहले स्थानीय आपातकालीन सेवाओं (112 / 911) से संपर्क करें।",
  };

  document.addEventListener("DOMContentLoaded", () => {
    const fab = document.getElementById("resqFabBtn");
    const drawer = document.getElementById("resqDrawer");
    const closeBtn = document.getElementById("resqCloseBtn");
    const clearBtn = document.getElementById("resqClearBtn");
    const msgBox = document.getElementById("resqMessages");
    const form = document.getElementById("resqChatForm");
    const input = document.getElementById("resqInput");
    const sendBtn = document.getElementById("resqSendBtn");
    const langSel = document.getElementById("resqLanguage");
    const regionSel = document.getElementById("resqRegion");
    const catSel = document.getElementById("resqCategory");
    const consentChk = document.getElementById("resqConsentChk");
    const shareLocChk = document.getElementById("resqShareLocChk");
    const suggestionsBar = document.getElementById("resqSuggestions");
    const emergencyCallBadge = document.getElementById("resqEmergencyNumBadge");
    if (!fab || !drawer || !msgBox || !form || !input) return;

    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";
    let suggestedByLang = { en: [], hi: [] };
    let loadedInitial = false;

    const updateEmergencyBadge = () => {
      if (!emergencyCallBadge || !regionSel) return;
      const reg = regionSel.value;
      if (reg === "IN") {
        emergencyCallBadge.textContent = "Emergency: 112 (India)";
      } else {
        emergencyCallBadge.textContent = "Emergency: 911 (NYC)";
      }
    };

    const renderSuggestions = () => {
      if (!suggestionsBar) return;
      const lang = langSel?.value || "en";
      const list = suggestedByLang[lang] || suggestedByLang.en || [];
      suggestionsBar.innerHTML = "";
      list.forEach((q) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "resq-chip flex-shrink-0";
        btn.textContent = q;
        btn.addEventListener("click", () => {
          input.value = q;
          form.requestSubmit();
        });
        suggestionsBar.appendChild(btn);
      });
    };

    const sendFeedback = async (rating, messageId, excerpt, btnEl) => {
      let reason = "";
      if (rating === "unsafe_report") {
        reason = window.prompt("Briefly describe why this answer seems incorrect or unsafe (optional):") || "Reported via UI";
      }
      try {
        const res = await fetch("/api/resq-ai/feedback", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({ rating, message_id: messageId, excerpt, reason }),
        });
        if (res.ok) {
          if (btnEl) btnEl.classList.add("fw-bold", "border-dark");
          if (window.osnyToast) {
            window.osnyToast(
              rating === "unsafe_report"
                ? "Thank you. Safety feedback logged for review."
                : "Feedback recorded.",
              rating === "unsafe_report" ? "warning" : "success"
            );
          }
        }
      } catch (_e) {
        // Ignore transient network errors
      }
    };

    const appendMessage = (msg) => {
      const wrap = document.createElement("div");
      const isUser = msg.role === "user";
      wrap.className = `resq-msg ${isUser ? "resq-msg-user" : "resq-msg-ai"} ${
        msg.unavailable ? "resq-msg-warn" : ""
      }`;

      const textDiv = document.createElement("div");
      textDiv.textContent = msg.content;
      wrap.appendChild(textDiv);

      if (!isUser && !msg.isWelcome) {
        const actions = document.createElement("div");
        actions.className = "resq-msg-actions";

        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "btn btn-sm btn-link p-0 text-decoration-none text-secondary small";
        copyBtn.innerHTML = '<i class="bi bi-clipboard me-1"></i>Copy';
        copyBtn.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(msg.content);
            if (window.osnyToast) window.osnyToast("Response copied to clipboard.", "info");
          } catch (_err) {
            // Clipboard fallback ignored
          }
        });

        const helpfulBtn = document.createElement("button");
        helpfulBtn.type = "button";
        helpfulBtn.className = "btn btn-sm btn-link p-0 text-decoration-none text-success small ms-2";
        helpfulBtn.innerHTML = '<i class="bi bi-hand-thumbs-up me-1"></i>Helpful';
        helpfulBtn.addEventListener("click", () =>
          sendFeedback("helpful", msg.message_id || null, msg.content, helpfulBtn)
        );

        const notHelpfulBtn = document.createElement("button");
        notHelpfulBtn.type = "button";
        notHelpfulBtn.className = "btn btn-sm btn-link p-0 text-decoration-none text-secondary small ms-2";
        notHelpfulBtn.innerHTML = '<i class="bi bi-hand-thumbs-down me-1"></i>Not Helpful';
        notHelpfulBtn.addEventListener("click", () =>
          sendFeedback("not_helpful", msg.message_id || null, msg.content, notHelpfulBtn)
        );

        const reportBtn = document.createElement("button");
        reportBtn.type = "button";
        reportBtn.className = "btn btn-sm btn-link p-0 text-decoration-none text-danger small ms-auto";
        reportBtn.innerHTML = '<i class="bi bi-flag me-1"></i>Report Unsafe';
        reportBtn.addEventListener("click", () =>
          sendFeedback("unsafe_report", msg.message_id || null, msg.content, reportBtn)
        );

        actions.appendChild(copyBtn);
        actions.appendChild(helpfulBtn);
        actions.appendChild(notHelpfulBtn);
        actions.appendChild(reportBtn);
        wrap.appendChild(actions);
      }

      msgBox.appendChild(wrap);
      msgBox.scrollTop = msgBox.scrollHeight;
    };

    const appendWelcome = () => {
      const lang = langSel?.value || "en";
      appendMessage({
        role: "assistant",
        content: WELCOME_TEXT[lang] || WELCOME_TEXT.en,
        isWelcome: true,
      });
    };

    const loadInitialState = async () => {
      if (loadedInitial) return;
      loadedInitial = true;
      try {
        const res = await fetch("/api/resq-ai/config", { credentials: "same-origin" });
        if (!res.ok) {
          appendWelcome();
          return;
        }
        const data = await res.json();
        suggestedByLang = data.suggested_questions || suggestedByLang;
        if (langSel && data.language) langSel.value = data.language;
        if (regionSel && data.region) regionSel.value = data.region;
        if (consentChk) consentChk.checked = Boolean(data.consent_saved);
        if (shareLocChk) shareLocChk.checked = Boolean(data.share_location);
        updateEmergencyBadge();
        renderSuggestions();

        msgBox.innerHTML = "";
        appendWelcome();
        (data.history || []).forEach((item) => appendMessage(item));
      } catch (_err) {
        msgBox.innerHTML = "";
        appendWelcome();
      }
    };

    const toggleDrawer = (forceOpen) => {
      const shouldOpen = typeof forceOpen === "boolean" ? forceOpen : drawer.classList.contains("d-none");
      drawer.classList.toggle("d-none", !shouldOpen);
      fab.setAttribute("aria-expanded", String(shouldOpen));
      if (shouldOpen) {
        loadInitialState();
        input.focus();
      }
    };

    fab.addEventListener("click", () => toggleDrawer());
    if (closeBtn) closeBtn.addEventListener("click", () => toggleDrawer(false));

    if (langSel) {
      langSel.addEventListener("change", () => {
        renderSuggestions();
        if (msgBox.children.length <= 1) {
          msgBox.innerHTML = "";
          appendWelcome();
        }
      });
    }
    if (regionSel) {
      regionSel.addEventListener("change", updateEmergencyBadge);
    }

    if (clearBtn) {
      clearBtn.addEventListener("click", async () => {
        try {
          await fetch("/api/resq-ai/clear", {
            method: "POST",
            credentials: "same-origin",
            headers: { "X-CSRFToken": csrfToken },
          });
        } catch (_e) {
          // ignore
        }
        msgBox.innerHTML = "";
        appendWelcome();
        if (window.osnyToast) window.osnyToast("ResQ AI conversation cleared.", "info");
      });
    }

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const text = input.value.trim();
      if (!text) return;

      appendMessage({ role: "user", content: text });
      input.value = "";
      input.disabled = true;
      if (sendBtn) sendBtn.disabled = true;

      const loadingEl = document.createElement("div");
      loadingEl.className = "resq-msg resq-msg-ai text-muted small";
      loadingEl.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>ResQ AI is preparing safe guidance...';
      msgBox.appendChild(loadingEl);
      msgBox.scrollTop = msgBox.scrollHeight;

      try {
        const res = await fetch("/api/resq-ai/chat", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({
            message: text,
            language: langSel?.value || "en",
            region: regionSel?.value || "NYC",
            category: catSel?.value || "General Safety",
            consent_saved: Boolean(consentChk?.checked),
            share_location: Boolean(shareLocChk?.checked),
          }),
        });
        loadingEl.remove();
        const data = await res.json();
        if (res.status === 429) {
          appendMessage({
            role: "assistant",
            content: data.error || "Rate limit exceeded. Please wait briefly before sending another question.",
            unavailable: true,
          });
        } else {
          appendMessage({
            role: "assistant",
            content: data.reply || data.error || "Service temporarily unavailable.",
            message_id: data.message_id || null,
            unavailable: Boolean(data.unavailable || !data.ok),
          });
        }
      } catch (_err) {
        loadingEl.remove();
        appendMessage({
          role: "assistant",
          content: "Network error reaching ResQ AI. If this is an active emergency, contact local emergency services (911 / 112) immediately.",
          unavailable: true,
        });
      } finally {
        input.disabled = false;
        if (sendBtn) sendBtn.disabled = false;
        input.focus();
      }
    });
  });
})();
