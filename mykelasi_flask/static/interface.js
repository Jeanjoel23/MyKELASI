document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-password]").forEach(button => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.password);
      const visible = input.type === "password";
      input.type = visible ? "text" : "password";
      button.setAttribute("aria-pressed", String(visible));
      button.setAttribute("aria-label", visible ? "Masquer le mot de passe" : "Afficher le mot de passe");
    });
  });

  const tabs = document.querySelector("[data-tabs]");
  if (tabs) {
    const panels = [...tabs.querySelectorAll("[data-panel]")];
    const tabLinks = [...document.querySelectorAll(".navigation [data-tab]")];
    const actions = [...tabs.querySelectorAll("[data-for-tab]")];
    const names = panels.map(panel => panel.dataset.panel);
    function activate(name) {
      const selected = names.includes(name) ? name : tabs.dataset.defaultTab;
      panels.forEach(panel => { panel.hidden = panel.dataset.panel !== selected; });
      actions.forEach(action => { action.hidden = action.dataset.forTab !== selected; });
      tabLinks.forEach(link => {
        const active = link.dataset.tab === selected;
        link.classList.toggle("est-actif", active);
        if (active) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
      });
    }
    function fromHash() {
      const hash = decodeURIComponent(location.hash.slice(1));
      activate(hash === "nouvelle-classe" ? "classes" :
        hash === "nouveau-compte" ? "comptes" :
        hash === "enregistrer-paiement" ? "paiements" :
        hash === "nouvelle-note" ? "resultats" :
        hash === "publication" ? "devoirs" : hash);
    }
    tabLinks.forEach(link => link.addEventListener("click", event => {
      const url = new URL(link.href, location.href);
      if (url.pathname === location.pathname && url.search === location.search) {
        event.preventDefault();
        activate(link.dataset.tab);
        history.pushState(null, "", url.hash);
        tabs.querySelectorAll("details[open]").forEach(detail => { detail.open = false; });
      }
    }));
    window.addEventListener("hashchange", fromHash);
    window.addEventListener("popstate", fromHash);
    fromHash();
  }

  document.querySelectorAll("[data-open]").forEach(link => {
    link.addEventListener("click", event => {
      const target = document.getElementById(link.dataset.open);
      if (!target) return;
      event.preventDefault();
      if (link.dataset.publicationType) {
        const select = document.getElementById("type-publication");
        if (select) select.value = link.dataset.publicationType;
      }
      target.open = true;
      target.scrollIntoView({behavior: "smooth", block: "nearest"});
      const field = target.querySelector("input:not([type=hidden]), select, textarea");
      if (field) field.focus({preventScroll: true});
    });
  });
  document.querySelectorAll("[data-confirm]").forEach(form => {
    form.addEventListener("submit", event => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });
  const payment = document.getElementById("form-paiement");
  if (payment) {
    payment.addEventListener("change", () => {
      const price = payment.querySelector("[name=formule]:checked");
      const operator = payment.querySelector("[name=operateur]:checked");
      if (price) document.querySelector("[data-recap-total]").textContent = price.dataset.price + " $";
      if (operator) document.querySelector("[data-recap-operateur]").textContent = operator.value;
    });
  }

  const liveThread = document.querySelector("[data-live-feed]");
  const liveForm = document.querySelector("[data-live-chat]");
  if (liveThread && liveForm) {
    const currentUser = Number(liveThread.dataset.currentUser);
    const feedback = liveForm.querySelector("[data-chat-feedback]");
    const knownMessages = new Set(
      [...liveThread.querySelectorAll("[data-message-id]")].map(item => Number(item.dataset.messageId))
    );
    let lastMessageId = Math.max(0, ...knownMessages);
    const nearBottom = () => liveThread.scrollHeight - liveThread.scrollTop - liveThread.clientHeight < 120;

    function addMessage(message) {
      if (knownMessages.has(message.id)) return false;
      knownMessages.add(message.id);
      lastMessageId = Math.max(lastMessageId, message.id);
      liveThread.querySelector(".vide")?.remove();
      const article = document.createElement("article");
      article.className = "bulle-message " + (message.sender_id === currentUser ? "message-moi" : "message-autre");
      article.dataset.messageId = String(message.id);
      if (liveThread.dataset.liveKind === "group" && message.sender_id !== currentUser) {
        const author = document.createElement("strong");
        author.className = "auteur-groupe";
        author.textContent = message.sender_name;
        article.append(author);
      }
      const content = document.createElement("p");
      content.textContent = message.content;
      const time = document.createElement("time");
      time.dateTime = message.iso_time || "";
      time.textContent = message.created_at;
      article.append(content, time);
      liveThread.append(article);
      return true;
    }

    async function refreshMessages() {
      if (document.visibilityState !== "visible") return;
      try {
        const feedUrl = new URL(liveThread.dataset.liveFeed, window.location.href);
        if (lastMessageId) feedUrl.searchParams.set("after", String(lastMessageId));
        const response = await fetch(feedUrl, {
          headers: {"Accept": "application/json"},
          cache: "no-store"
        });
        if (!response.ok) return;
        const data = await response.json();
        const shouldScroll = nearBottom();
        let changed = false;
        data.messages.forEach(message => { changed = addMessage(message) || changed; });
        if (changed && shouldScroll) liveThread.scrollTop = liveThread.scrollHeight;
      } catch (_) {
        // Une prochaine vérification réessaiera si la connexion revient.
      }
    }

    liveThread.scrollTop = liveThread.scrollHeight;
    window.setInterval(refreshMessages, 2000);
    liveForm.addEventListener("submit", async event => {
      event.preventDefault();
      const button = liveForm.querySelector("button[type=submit], button:not([type])");
      const textarea = liveForm.querySelector("textarea[name=contenu]");
      if (!textarea.value.trim()) return;
      if (button) button.disabled = true;
      if (feedback) feedback.textContent = "";
      try {
        const response = await fetch(liveForm.action || window.location.href, {
          method: "POST",
          body: new FormData(liveForm),
          headers: {"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"}
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || "Le message n’a pas pu être envoyé.");
        textarea.value = "";
        await refreshMessages();
        liveThread.scrollTop = liveThread.scrollHeight;
        textarea.focus();
      } catch (error) {
        if (feedback) feedback.textContent = error.message || "Envoi impossible. Vérifie ta connexion.";
      } finally {
        if (button) button.disabled = false;
      }
    });
  }
});
