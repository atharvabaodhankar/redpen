// Small helpers on top of plain HTML forms. Every button also works without this file,
// except search and "Review a PR".
const $ = (q, within = document) => within.querySelector(q);
const $$ = (q, within = document) => [...within.querySelectorAll(q)];

document.cookie = `tz=${new Date().getTimezoneOffset()}; path=/; max-age=31536000; samesite=lax; secure`;

// ---- light or dark ----
// Kept in a cookie so the server sends the right one and the page never flashes.
const root = document.documentElement;
const setTheme = (theme) => {
  document.cookie = `theme=${theme}; path=/; max-age=${theme ? 31536000 : 0}; samesite=lax; secure`;
  if (theme) root.dataset.theme = theme;
  else delete root.dataset.theme;
  for (const radio of $$("[name=theme]")) radio.checked = radio.value === theme;
};
$("[data-flip]")?.addEventListener("click", () => {
  const now = root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  setTheme(now === "dark" ? "light" : "dark");
});
for (const radio of $$("[name=theme]")) radio.addEventListener("change", () => setTheme(radio.value));

// Someone without a GitHub picture: the first letter behind it stays.
for (const img of $$(".face img")) {
  const drop = () => img.remove();
  if (img.complete && !img.naturalWidth) drop();
  else img.addEventListener("error", drop);
}

// ---- forms ----
let ok = null; // the form someone just said yes to
const confirmBox = $("#confirm");

document.addEventListener("submit", (e) => {
  const form = e.target;
  if (form.dataset.confirm && ok !== form) {
    e.preventDefault();
    $("#ask").textContent = form.dataset.confirm;
    const yes = $("[data-yes]", confirmBox);
    yes.textContent = form.dataset.yes;
    yes.onclick = () => {
      ok = form;
      confirmBox.close();
      form.requestSubmit(e.submitter);
    };
    confirmBox.showModal();
    return;
  }
  sessionStorage.setItem("scroll", JSON.stringify([location.pathname, scrollY]));
  dirty.clear();
  e.submitter?.classList.add("busy");
});
$("[data-close]")?.addEventListener("click", () => confirmBox.close());
for (const box of $$("dialog")) {
  box.addEventListener("click", (e) => e.target === box && box.close()); // click outside
}

for (const form of $$("[data-auto]")) form.addEventListener("change", () => form.requestSubmit());

// Saving is only offered once something changed, and leaving with changes asks first.
const dirty = new Set();
const state = (form) => new URLSearchParams(new FormData(form)).toString();
for (const form of $$("[data-dirty]")) {
  const before = state(form);
  const save = $(".save .btn", form);
  save.disabled = true;
  form.addEventListener("input", () => {
    const changed = state(form) !== before;
    save.disabled = !changed;
    dirty[changed ? "add" : "delete"](form);
  });
}
addEventListener("beforeunload", (e) => dirty.size && e.preventDefault());

// After saving, stay where you were.
const [page, y] = JSON.parse(sessionStorage.getItem("scroll") || "[]");
sessionStorage.removeItem("scroll");
if (page === location.pathname) scrollTo({ top: y, behavior: "instant" });

// ---- message from the last action ----
const toast = $(".toast");
if (toast) {
  const hide = () => {
    toast.classList.add("gone");
    setTimeout(() => toast.remove(), 250);
  };
  $("button", toast).addEventListener("click", hide);
  if (!toast.classList.contains("error")) setTimeout(hide, 6000);
}

// ---- filters ----
for (const bar of $$("[data-filters]")) {
  const list = $(bar.dataset.filters);
  const inputs = $$("[data-by]", bar);
  const apply = () => {
    let shown = 0;
    for (const item of list.children) {
      const fits = inputs.every(({ value, dataset: { by } }) =>
        by === "text"
          ? item.dataset.text.includes(value.trim().toLowerCase())
          : !value || item.dataset[by] === value,
      );
      item.hidden = !fits;
      shown += fits;
    }
    $("[data-tally]", bar).textContent = shown;
    $("[data-none]").hidden = shown > 0;
  };
  bar.addEventListener("input", apply);
  apply();
}

// ---- quick search ----
const jump = $("#jump");
if (jump) {
  const input = $("input", jump);
  const results = $(".results", jump);
  const go = $(".go", jump);
  const isPR = /^(https:\/\/github\.com\/)?[\w-]+\/[\w.-]+(\/pull\/|#)\d+([/?#].*)?$/;
  let at = 0;

  const visible = () => $$("a", results).filter((a) => !a.hidden);
  const pick = (i) => {
    const items = visible();
    at = Math.max(0, Math.min(i, items.length - 1));
    $$("a", results).forEach((a) => a.setAttribute("aria-selected", a === items[at]));
    items[at]?.scrollIntoView({ block: "nearest" });
  };
  const search = () => {
    const words = input.value.trim().toLowerCase().split(/\s+/);
    const pr = isPR.test(input.value.trim());
    go.hidden = !pr;
    results.hidden = pr;
    for (const a of $$("a", results)) a.hidden = !words.every((w) => a.dataset.text.includes(w));
    pick(0);
  };
  const open = async () => {
    if (jump.open) return;
    jump.showModal();
    input.select();
    if (results.children.length) return;
    try {
      const page = await fetch("/dashboard/jump");
      if (!page.ok || page.redirected) throw new Error(page.status);
      results.innerHTML = await page.text();
      search();
    } catch {
      results.innerHTML = "<p>Search could not load. Pasting a pull request link still works.</p>";
    }
  };
  input.addEventListener("input", search);
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      pick(at + (e.key === "ArrowDown" ? 1 : -1));
    } else if (e.key === "Enter" && go.hidden) {
      e.preventDefault();
      visible()[at]?.click();
    }
  });
  for (const b of $$("[data-open=jump]")) b.addEventListener("click", open);
  addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      open();
    }
  });
  if (/Mac|iPhone|iPad/.test(navigator.platform)) $(".find kbd").textContent = "⌘ K";
}

// ---- keep the page fresh ----
// Asks whether a review started or ended, but only while someone is looking: an open tab
// left alone must not keep the server busy.
if (document.body.dataset.pulse !== undefined) {
  const live = $(".live-strip, .reading, .state.live");
  let used = Date.now();
  for (const kind of ["pointermove", "keydown", "scroll"]) {
    addEventListener(kind, () => (used = Date.now()), { passive: true });
  }
  setInterval(async () => {
    if (document.hidden || Date.now() - used > (live ? 600_000 : 180_000)) return;
    const typing = $("dialog[open]") || document.activeElement?.matches("input, textarea, select");
    if (typing) return;
    try {
      const { pulse } = await (await fetch("/dashboard/pulse")).json();
      if (pulse !== document.body.dataset.pulse) location.reload();
    } catch {
      // Offline or signed out. The next click shows it.
    }
  }, live ? 6_000 : 20_000);
}
