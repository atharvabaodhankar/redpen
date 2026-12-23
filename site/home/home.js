// The pen: strokes that draw themselves with redpen's nib riding along, and the scenes they mark.
const $ = (s, el = document) => el.querySelector(s);
const NS = "http://www.w3.org/2000/svg";
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
document.documentElement.classList.add("js");

const NIB = `<path fill="#d1201c" d="M240 698L380 364Q480 335 561 263L681 380Q620 455 587 564L257 712Z"/><path stroke="#fff" stroke-width="16" d="M262 690L462 486"/><circle cx="470" cy="478" r="30" fill="#fff"/><path fill="#d1201c" stroke="#d1201c" stroke-width="22" stroke-linejoin="round" d="M580 212L733 359L720 373L567 226Z"/>`;
const n = (x) => x.toFixed(1);

function ring(b) {
  const [cx, cy, rx, ry] = [b.x + b.w / 2, b.y + b.h / 2, b.w / 2 + Math.min(10, b.h * 0.3), b.h / 2 + 4];
  const P = [[-0.81, -0.61], [-0.42, -1.17], [0.85, -1.06], [0.96, -0.06], [1.06, 0.89], [0, 1.22], [-0.65, 0.83], [-1.1, 0.56], [-1.08, -0.44], [-0.46, -0.78]];
  const q = P.map(([x, y]) => `${n(cx + x * rx)} ${n(cy + y * ry)}`);
  return `M${q[0]}C${q.slice(1, 4).join(" ")}C${q.slice(4, 7).join(" ")}C${q.slice(7).join(" ")}`;
}
function underline(b) {
  const [x, y, w, k] = [b.x, b.y + b.h * 0.93, b.w * 0.9, b.h / 100];
  return `M${n(x)} ${n(y + 3)}C${n(x + w * 0.3)} ${n(y - 4)} ${n(x + w * 0.65)} ${n(y + 8)} ${n(x + w)} ${n(y)}c${n(30 * k)} ${n(-3 * k)} ${n(30 * k)} ${n(-22 * k)} ${n(14 * k)} ${n(-20 * k)}c${n(-16 * k)} ${n(2 * k)} ${n(-6 * k)} ${n(26 * k)} ${n(34 * k)} ${n(16 * k)}`;
}

const marks = [];
/** Draw a stroke around `target`, inside `box`. It is measured again whenever the page resizes. */
function mark(box, target, shape, { ms = 700, width, nib = 0.13 } = {}) {
  let svg = $(":scope > .ink", box);
  if (!svg) {
    svg = document.createElementNS(NS, "svg");
    svg.setAttribute("class", "ink");
    svg.setAttribute("aria-hidden", "true");
    box.append(svg);
  }
  const path = document.createElementNS(NS, "path");
  path.setAttribute("class", "s");
  svg.append(path);
  const place = () => {
    const a = svg.getBoundingClientRect(), b = target.getBoundingClientRect();
    path.setAttribute("stroke-width", width ?? n(b.height * 0.05));
    path.setAttribute("d", shape({ x: b.x - a.x, y: b.y - a.y, w: b.width, h: b.height }));
  };
  place();
  marks.push(place);
  if (still) return Promise.resolve();

  const pen = document.createElementNS(NS, "g");
  pen.innerHTML = `<g transform="scale(${nib}) translate(-248 -705)">${NIB}</g>`;
  svg.append(pen);
  const length = path.getTotalLength();
  path.style.strokeDasharray = length;
  return new Promise((done) => {
    let start;
    requestAnimationFrame(function step(now) {
      start ??= now;
      const t = Math.min((now - start) / ms, 1), eased = 1 - (1 - t) ** 2.2;
      path.style.strokeDashoffset = length * (1 - eased);
      const p = path.getPointAtLength(length * eased);
      pen.setAttribute("transform", `translate(${n(p.x)} ${n(p.y)})`);
      if (t < 1) return requestAnimationFrame(step);
      path.style.strokeDasharray = path.style.strokeDashoffset = "";
      pen.animate({ opacity: [1, 0], transform: [`translate(${p.x}px, ${p.y}px)`, `translate(${p.x + 26}px, ${p.y - 34}px)`] }, { duration: 320, easing: "ease-in", fill: "forwards" }).finished.then(() => pen.remove());
      done();
    });
  });
}
new ResizeObserver(() => marks.forEach((place) => place())).observe(document.body);

/** Run once, when the element is well inside the window. */
function seen(el, run, share = 0.5) {
  new IntersectionObserver(([e], io) => e.isIntersecting && (io.disconnect(), run()), { threshold: share }).observe(el);
}

// ---- the puzzle ----
const puzzle = $("#puzzle"), note = $("#note"), bug = $("#bug"), peek = $("#peek");
function say(text) {
  note.textContent = text;
  note.classList.remove("write");
  void note.offsetWidth; // restarts the handwriting
  note.classList.add("write");
}
let found = false;
async function reveal(text) {
  if (found) return;
  found = true;
  const code = $(".code");
  if (code.scrollWidth > code.clientWidth) code.scrollLeft = bug.offsetLeft - code.clientWidth / 2;
  peek.textContent = "See how redpen proves it";
  await mark(puzzle, bug, ring, { width: innerWidth > 860 ? 4 : 3 });
  puzzle.classList.add("found");
  say(text);
}
bug.addEventListener("click", () => reveal("Yes. 500 paise is Rs 5, not Rs 500. Almost every order ships free."));
peek.addEventListener("click", () => {
  if (found) $("#case").scrollIntoView();
  else reveal("500 paise is Rs 5, not Rs 500. Almost every order ships free.");
});
for (const b of puzzle.querySelectorAll("[data-no]"))
  b.addEventListener("click", () => {
    if (found) return;
    say(b.dataset.no);
    b.classList.remove("no");
    void b.offsetWidth;
    b.classList.add("no");
  });
$(".code").addEventListener("scroll", () => marks.forEach((place) => place()), { passive: true });

// ---- the proof: the step nearest the middle of the window sets the scene ----
const stage = $("#stage"), steps = [...document.querySelectorAll("[data-step] > h2")].map((h) => h.parentElement);
function show(step) {
  for (const s of steps) s.classList.toggle("on", s === step);
  if (stage.dataset.step === step.dataset.step && stage.classList.contains("run")) return;
  stage.dataset.step = step.dataset.step;
  stage.classList.add("run");
}
stage.dataset.step = "1";
steps[0].classList.add("on");
const line = new IntersectionObserver((all) => all.forEach((e) => e.isIntersecting && show(e.target)), { rootMargin: innerWidth > 860 ? "-50% 0% -50% 0%" : "-72% 0% -28% 0%" });
steps.forEach((s) => line.observe(s));

// ---- the film ----
const film = $("#film"), play = $("#play");
film.controls = false;
play.addEventListener("click", () => {
  film.controls = true;
  film.play();
  film.focus();
});
film.addEventListener("play", () => (play.hidden = true));

// ---- the bill, and the last page ----
seen($(".printer"), () => {
  const receipt = $("#receipt");
  receipt.classList.add("out");
  setTimeout(() => mark(receipt.parentElement, $("#total"), ring, { width: 3.5 }), still ? 0 : 1650);
}, 0.4);
seen($("#end"), () => $("#end").classList.add("seen"), 0.35);
document.fonts.ready.then(() => setTimeout(() => mark($("#word"), $("#word"), underline, { ms: 800, nib: innerWidth > 860 ? 0.2 : 0.13 }), 350));
