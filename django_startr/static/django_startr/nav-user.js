// The user menu's behaviour: a plain <details> that closes on Escape (focus
// back on its button), on a click or tap outside it, and once a link inside is
// followed or a page swaps in. Attributes only; looks live in the template.
(() => {
  "use strict";
  const menu = document.querySelector("[data-user-menu]");
  if (!menu) return;
  const close = () => menu.removeAttribute("open");
  addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menu.open) {
      close();
      menu.querySelector("summary").focus();
    }
  });
  addEventListener("pointerdown", (event) => {
    if (menu.open && !menu.contains(event.target)) close();
  });
  menu.addEventListener("click", (event) => {
    if (event.target.closest("a[href]")) close();
  });
  // The server decides which nav item is current (django_startr.nav.current_url)
  // and the page carries its URL as data-nav-current, inside the region a swap
  // replaces. null when the page carries none: then the marks stand.
  const named = () => {
    const el = document.querySelector("[data-nav-current]");
    return el ? el.getAttribute("data-nav-current") : null;
  };
  const isTo = (a, url) => {
    const to = new URL(a.getAttribute("href"), location.href);
    return Boolean(url) && to.origin === location.origin && to.pathname === url;
  };
  // A swap keeps the header: mark the menu's link to the page's nav item, if it has one.
  const mark = (url) => {
    let here = "";
    for (const a of menu.querySelectorAll("a[href]")) {
      if (isTo(a, url)) {
        a.setAttribute("aria-current", "page");
        here = a.textContent.trim();
      } else a.removeAttribute("aria-current");
    }
    showHere(here);
  };
  // The avatar says when the page on screen lives in this menu: a ring
  // (data-on) and the page's name, cloned from the template's own markup.
  const summary = menu.querySelector("summary");
  const shape = menu.querySelector("template[data-user-here-template]");
  const person = summary.getAttribute("title") || "";
  const showHere = (label) => {
    const old = summary.querySelector("[data-user-here]");
    if (old) old.remove();
    if (label && shape) {
      const span = shape.content.firstElementChild.cloneNode(true);
      span.textContent = label;
      summary.prepend(span);
    }
    if (label) summary.setAttribute("data-on", "");
    else summary.removeAttribute("data-on");
    summary.setAttribute("aria-label", label ? `Account: ${person}, on ${label}` : `Account: ${person}`);
  };
  document.addEventListener("swap:after", () => {
    close();
    const url = named();
    if (url !== null) mark(url);
  });
})();
