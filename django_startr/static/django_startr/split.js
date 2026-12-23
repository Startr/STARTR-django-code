// The split: a list and, once an item opens, the item beside it; on a phone the
// item slides over the list. startr-swap does the fetching (a row is a swap
// link into #split-pane, Back is a swap of main) and the server renders the
// state (data-on on the split, aria-current on the open row). This script
// restores that state after a sub-swap, which replaces the pane's children and
// nothing else: data-on, the current rows (aria-current on the link, data-on on
// its [data-split-item] container), the layout, the title, focus.
//
// An open split lays out differently, and the kit has no on-state for layout,
// so the template writes the declarations in data-split-open (and data-split-wide
// for a rail past data-split-wide-at), and this script sets or clears them on the
// split: inherited variables its children read. The width is geometry: the
// [data-split-handle] drags it, the keyboard nudges it, and it is remembered per
// browser under the split's name. Looks live in the template's inline props; the
// slide is the kit's --t-in-on. Without the script every row is a plain link to
// the item's page, and the split opens at its default width.
(() => {
  "use strict";
  const SNAP = 12; // px either side of a snap point
  const STEP = 20; // px per arrow key
  const MIN_PANE = 360; // the item keeps at least this much

  const storeKey = (split) => `split-width:${split.dataset.split}`;

  const recall = (split) => {
    try {
      return Number(localStorage.getItem(storeKey(split))) || null;
    } catch {
      return null; // a private window, or blocked site data
    }
  };

  const remember = (split, width) => {
    try {
      if (width === null) localStorage.removeItem(storeKey(split));
      else localStorage.setItem(storeKey(split), String(width));
    } catch {
      // Nowhere to keep it: the width lasts until the page goes.
    }
  };

  const setAll = (split, declarations, on) => {
    (declarations || "").split(";").forEach((declaration) => {
      const colon = declaration.indexOf(":");
      if (colon < 0) return;
      const name = declaration.slice(0, colon).trim();
      if (on) split.style.setProperty(name, declaration.slice(colon + 1).trim());
      else split.style.removeProperty(name);
    });
  };

  // The width the handle allows here: inside its limits, leaving the item room.
  const fit = (split, handle, width) => {
    const min = Number(handle.getAttribute("aria-valuemin"));
    const max = Number(handle.getAttribute("aria-valuemax"));
    const room = split.clientWidth - handle.offsetWidth - MIN_PANE;
    return Math.round(Math.max(min, Math.min(width, max, room)));
  };

  const draw = (split, asked) => {
    const open = split.hasAttribute("data-on");
    setAll(split, split.dataset.splitOpen, open);
    const handle = split.querySelector("[data-split-handle]");
    if (!handle) return;
    const width = fit(split, handle, asked || recall(split) || Number(handle.dataset.splitDefault));
    split.style.setProperty("--_split-w", `${width}px`);
    handle.setAttribute("aria-valuenow", String(width));
    if (open && width >= Number(handle.dataset.splitWideAt)) setAll(split, split.dataset.splitWide, true);
  };

  const sync = (split, url) => {
    const pane = split.querySelector("[data-split-pane]");
    const open = pane && pane.querySelector("[data-pane]");
    split.toggleAttribute("data-on", Boolean(open));
    draw(split);
    const here = new URL(url || location.href, location.href).href;
    // An item can appear more than once (a card and a table row for one lead),
    // so every row link is marked, and so is its [data-split-item] container
    // when it has one: a <tr> cannot carry the link's aria-current.
    split.querySelectorAll("[data-split-row]").forEach((a) => {
      const current = a.href === here;
      if (current) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
      const item = a.closest("[data-split-item]");
      if (item) item.toggleAttribute("data-on", current);
    });
    // The rail may have just narrowed from a long table: keep the open row in view.
    const list = split.querySelector("[data-split-list]");
    const row = [...split.querySelectorAll("[data-split-row][aria-current]")].find((a) => a.offsetParent);
    if (list && row) {
      const gap = row.getBoundingClientRect().top - list.getBoundingClientRect().top;
      list.scrollTop += gap - list.clientHeight / 2;
    }
    const title = open && open.querySelector("[data-pane-title]");
    if (!title) return;
    const name = title.textContent.trim();
    const parts = document.title.split(" — ");
    document.title = parts.length > 1 ? `${name} — ${parts[parts.length - 1]}` : name;
    title.focus();
  };

  const snapped = (handle, width) => {
    const points = (handle.dataset.splitSnaps || "").split(" ").map(Number);
    return points.find((point) => Math.abs(point - width) <= SNAP) || width;
  };

  document.addEventListener("pointerdown", (event) => {
    const handle = event.target instanceof Element && event.target.closest("[data-split-handle]");
    if (!handle || event.button !== 0) return;
    event.preventDefault();
    const split = handle.closest("[data-split]");
    const left = split.getBoundingClientRect().left;
    const move = (moved) => draw(split, snapped(handle, moved.clientX - left));
    const noSelecting = (selecting) => selecting.preventDefault();
    const stop = () => {
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", stop);
      handle.removeEventListener("pointercancel", stop);
      document.removeEventListener("selectstart", noSelecting);
      remember(split, Number(handle.getAttribute("aria-valuenow")));
    };
    document.addEventListener("selectstart", noSelecting);
    handle.setPointerCapture(event.pointerId);
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", stop);
    handle.addEventListener("pointercancel", stop);
  });

  const reset = (handle) => {
    const split = handle.closest("[data-split]");
    remember(split, null);
    draw(split);
  };

  document.addEventListener("dblclick", (event) => {
    const handle = event.target instanceof Element && event.target.closest("[data-split-handle]");
    if (handle) reset(handle);
  });

  document.addEventListener("keydown", (event) => {
    const handle = event.target instanceof Element && event.target.closest("[data-split-handle]");
    if (!handle) return;
    const now = Number(handle.getAttribute("aria-valuenow"));
    const asked = {
      ArrowLeft: now - STEP,
      ArrowRight: now + STEP,
      Home: Number(handle.getAttribute("aria-valuemin")),
      End: Number(handle.getAttribute("aria-valuemax")),
    }[event.key];
    if (event.key === "Enter") reset(handle);
    if (asked === undefined) return;
    event.preventDefault();
    const split = handle.closest("[data-split]");
    draw(split, fit(split, handle, asked));
    remember(split, Number(handle.getAttribute("aria-valuenow")));
  });

  document.addEventListener("swap:after", (event) => {
    const region = event.target;
    if (!(region instanceof Element)) return;
    if (region.matches("[data-split-pane]")) {
      const split = region.closest("[data-split]");
      if (split) sync(split, event.detail && event.detail.url);
    } else {
      region.querySelectorAll("[data-split]").forEach((split) => draw(split));
    }
  });

  const drawAll = () => document.querySelectorAll("[data-split]").forEach((split) => draw(split));
  window.addEventListener("resize", drawAll); // a narrower window keeps the item its room
  drawAll();
})();
