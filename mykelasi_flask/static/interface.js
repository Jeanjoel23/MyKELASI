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
});
