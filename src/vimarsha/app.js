// The member site: reads the address, asks the server, draws the page. The server decides what may be opened.
const main = document.getElementById("main");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
// Search without diacritics: "sivasutra" finds "Śivasūtra", "malini" finds "Mālinī". Devanagari marks stay.
const fold = (s) => String(s ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const api = async (path, body) => {
  const r = await fetch("/api/" + path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(j.error || "Something went wrong. Try again."), { status: r.status });
  return j;
};
const enc = encodeURIComponent;
const lessonUrl = (c, s) => `/courses/${enc(c)}/${enc(s)}`;
const access = (c) => ({ free: "Free", initiates: "For initiates" }[c.access] || [c.price, c.in_plan && "in the yearly plan"].filter(Boolean).join(" or ") || "Paid");
const bar = (c) => `<progress max="${c.steps}" value="${c.done}" aria-label="Progress"></progress><p class="muted">${c.done} of ${c.steps} lessons done</p>`;
let drawing = 0, leaving = null;

function draw(title, html, { tab, lesson } = {}) {
  document.title = title + " · Vimarsha Foundation";
  document.body.classList.toggle("lesson", !!lesson);
  for (const a of document.querySelectorAll("#tabs a")) a.dataset.tab === tab ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  main.innerHTML = html;
}

function steps(c, here) {
  return c.sections.map((s) => `<section class="section"><h2>${esc(s.title)}<span class="muted">${s.steps.filter((x) => x.done).length}/${s.steps.length}</span></h2><ol class="steps">${
    s.steps.map((x) => {
      const inner = `<span class="dot${x.done ? " done" : ""}" aria-hidden="true">${x.done ? "✓" : ""}</span><span>${esc(x.title)}${x.done ? '<span class="skip"> (done)</span>' : ""}${x.locked ? '<br><span class="muted">Opens after the lesson before it</span>' : ""}</span>`;
      return `<li>${c.open && !x.locked ? `<a href="${lessonUrl(c.slug, x.id)}"${x.id === here ? ' aria-current="page"' : ""}>${inner}</a>` : `<span class="row">${inner}</span>`}</li>`;
    }).join("")}</ol></section>`).join("");
}

const pages = {
  async home() {
    const [{ me }, { courses }] = await Promise.all([api("me"), api("courses")]);
    const on = courses.filter((c) => c.open && c.started && c.next).sort((a, b) => b.at - a.at);
    const [first, ...rest] = on;
    return () => draw("Home", `<h1>${me ? `Namaste, ${esc(me.name.split(" ")[0])}` : "Study with the Vimarsha Foundation"}</h1>
      ${first ? `<section class="card"><p class="muted">Continue</p><h2>${esc(first.next.title)}</h2><p class="muted">${esc(first.title)}</p>${bar(first)}
        <a class="button main wide" href="${lessonUrl(first.slug, first.next.id)}">Continue lesson</a></section>` : `<p class="muted">Courses on the āgamas, philosophy and practice.</p>
        <a class="button main wide" href="/courses">See the courses</a>${me ? "" : ' <p></p><a class="button wide" href="/login">Sign in</a>'}`}
      ${rest.length ? `<section class="section"><h2>Also under way</h2>${rest.map((c) => `<a class="card" href="${lessonUrl(c.slug, c.next.id)}"><h3>${esc(c.title)}</h3><p class="muted">Next: ${esc(c.next.title)}</p>${bar(c)}</a>`).join("")}</section>` : ""}`, { tab: "home" });
  },

  async courses() {
    const { courses } = await api("courses");
    return () => {
      const mine = courses.some((c) => c.started);
      const chips = ["All", ...(mine ? ["Started"] : []), "Free", ...new Set(courses.map((c) => c.language).filter(Boolean))];
      let chip = "All";
      draw("Courses", `<h1>Courses</h1><label for="q">Search</label><input id="q" type="search" placeholder="Title, teacher or topic" autocomplete="off">
        <div class="chips">${chips.map((x) => `<button type="button" aria-pressed="${x === chip}">${esc(x)}</button>`).join("")}</div><div id="list" aria-live="polite"></div>`, { tab: "courses" });
      const q = document.getElementById("q");
      const list = () => {
        const words = fold(q.value).split(/\s+/).filter(Boolean);
        const hit = courses.filter((c) => (chip === "All" || (chip === "Started" ? c.started : chip === "Free" ? c.access === "free" : c.language === chip))
          && words.every((w) => fold([c.title, c.teacher, c.topic, c.language].join(" ")).includes(w)));
        document.getElementById("list").innerHTML = hit.map((c) => `<a class="card" href="/courses/${enc(c.slug)}"><h2>${esc(c.title)}</h2><p class="muted">${esc([c.teacher, `${c.steps} lessons`].filter(Boolean).join(" · ")
          )}</p>${c.started ? bar(c) : `<span class="tag">${esc(access(c))}</span>${c.language ? `<span class="tag">${esc(c.language)}</span>` : ""}`}</a>`).join("") || '<p class="muted">No course matches. Try fewer words.</p>';
      };
      q.oninput = list;
      main.querySelector(".chips").onclick = (e) => {
        const b = e.target.closest("button"); if (!b) return;
        chip = b.textContent; for (const x of b.parentNode.children) x.setAttribute("aria-pressed", x === b); list();
      };
      list();
    };
  },

  async course(slug) {
    const [{ me }, c] = await Promise.all([api("me"), api("courses/" + enc(slug))]);
    const go = c.open ? (c.next ? `<a class="button main wide" href="${lessonUrl(c.slug, c.next.id)}">${c.started ? "Continue" : "Start"}: ${esc(c.next.title)}</a>` : '<p class="tag">Course completed</p>')
      : !me ? `<a class="button main wide" href="/login?next=${enc(location.pathname)}">Sign in to study</a>`
      : `<p class="card">${c.access === "initiates" ? "This course is for initiates." : "This course isn't open to you yet."} Ask the Foundation if you think it should be.</p>`;
    return () => draw(c.title, `<h1>${esc(c.title)}</h1><p class="muted">${esc([c.teacher, c.language, `${c.steps} lessons`].filter(Boolean).join(" · "))}</p>
      ${c.started ? bar(c) : `<p><span class="tag">${esc(access(c))}</span></p>`}${go}
      ${c.about ? `<section class="section"><h2>About</h2>${text(c.about)}</section>` : ""}${steps(c)}`, { tab: "courses" });
  },

  async lesson(slug, id) {
    const l = await api(`courses/${enc(slug)}/steps/${enc(id)}`);
    const c = l.course, all = c.sections.flatMap((s) => s.steps), i = all.findIndex((x) => x.id === id);
    const prev = all[i - 1], done = all[i].done;
    api(`courses/${enc(slug)}/steps/${enc(id)}/open`, {}).catch(() => {});
    return () => {
      draw(l.title, `<div class="crumb"><a href="/courses/${enc(slug)}"><span>‹ ${esc(c.title)}</span></a><button type="button" id="all">Lessons ${i + 1}/${all.length}</button></div>
        <article>${/^(video|audio|embed)$/.test(l.blocks[0]?.type) ? block(l.blocks[0], 0) : ""}<h1>${esc(l.title)}</h1>${l.blocks.map((b, n) => n === 0 && /^(video|audio|embed)$/.test(b.type) ? "" : block(b, n)).join("")}
        ${done ? '<p><button type="button" id="undo">Mark as not done</button></p>' : ""}</article><p class="error" id="err" role="alert"></p>
        <div class="actions"><div>${prev && !prev.locked ? `<a class="button" href="${lessonUrl(slug, prev.id)}" aria-label="Previous lesson">‹</a>` : ""}<button type="button" class="main" id="next">${
          i === all.length - 1 ? (done ? "Back to the course" : "Mark done and finish") : done ? "Next lesson" : "Mark done and go on"}</button></div></div>
        <dialog class="sheet" aria-label="Lessons"><header><h2>Lessons</h2><button type="button" id="close">Close</button></header>${steps(c, id)}</dialog>`, { tab: "courses", lesson: true });
      const sheet = main.querySelector("dialog"), $ = (x) => document.getElementById(x);
      $("all").onclick = () => sheet.showModal();
      $("close").onclick = () => sheet.close();
      sheet.onclick = (e) => { if (e.target === sheet) sheet.close(); };
      const mark = async (v) => { try { return await api(`courses/${enc(slug)}/steps/${enc(id)}/done`, { done: v }); } catch (e) { $("err").textContent = e.message; } };
      $("next").onclick = async (e) => {
        e.target.disabled = true;
        const now = done ? c : await mark(true);
        if (!now) { e.target.disabled = false; return; }
        const to = now.sections.flatMap((s) => s.steps)[i + 1];
        go(to && !to.locked ? lessonUrl(slug, to.id) : `/courses/${enc(slug)}`);
      };
      if (done) $("undo").onclick = async () => { if (await mark(false)) show(); };
      players(`courses/${enc(slug)}/steps/${enc(id)}/at`, l.blocks);
    };
  },

  async me() {
    const { me } = await api("me");
    if (!me) return pages.login();
    return () => {
      const g = [...(me.grants.includes("plan") ? ["Yearly plan"] : []), ...(me.grants.includes("initiate") ? ["Initiates' courses"] : [])];
      draw("Me", `<h1>${esc(me.name)}</h1><p class="muted">${esc(me.email)}</p>${g.map((x) => `<span class="tag">${x}</span>`).join("")}
        <p class="section"><button type="button" id="out" class="wide">Sign out</button></p><p class="muted">The Library is Agama Mancha, which has its own accounts, by invitation.</p>`, { tab: "me" });
      document.getElementById("out").onclick = async () => { await api("logout", {}); go("/"); };
    };
  },

  async login() {
    return () => form("Sign in", "", `<label for="email">Email</label><input id="email" name="email" type="email" autocomplete="username" required>
      <label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required>`, "login",
      "Forgot your password, or new here? Ask the Foundation for a sign-in link.");
  },

  async invite() {
    return () => form("Choose a password", "At least 10 characters. This link works once.",
      '<label for="password">New password</label><input id="password" name="password" type="password" autocomplete="new-password" minlength="10" required>', "invite", "");
  },
};

function form(title, intro, fields, act, foot) {
  draw(title, `<h1>${title}</h1><p class="muted">${intro}</p><form>${fields}<button class="main wide">${title}</button><p class="error" role="alert"></p></form><p class="muted">${foot}</p>`, { tab: "me" });
  main.querySelector("form").onsubmit = async (e) => {
    e.preventDefault();
    const f = e.target, b = f.querySelector("button"), q = new URLSearchParams(location.search);
    b.disabled = true;
    try {
      await api(act, { ...Object.fromEntries(new FormData(f)), ...(act === "invite" ? { code: location.hash.slice(1) } : {}) });
      const to = new URL(q.get("next") || "/", location.origin);
      go(to.origin === location.origin ? to.pathname : "/", true);
    } catch (err) { f.querySelector(".error").textContent = err.message; b.disabled = false; }
  };
}

const text = (s) => s.trim().split(/\n\s*\n/).map((p) => `<p>${esc(p).replace(/\n/g, "<br>")}</p>`).join("");
function block(b, n) {
  if (b.type === "text") return text(b.text);
  if (b.type === "heading") return `<h2>${esc(b.text)}</h2>`;
  if (b.type === "link") return `<a class="card" href="${esc(b.url)}" target="_blank" rel="noopener"><h3>${esc(b.label)}</h3><p class="muted">${esc(new URL(b.url).host)}</p></a>`;
  if (b.type === "embed") return `<figure class="media"><iframe src="${esc(b.url)}" title="${esc(b.title)}" allow="fullscreen; picture-in-picture" allowfullscreen loading="lazy"></iframe><figcaption>${esc(b.title)}</figcaption></figure>`;
  const names = (l) => { try { return new Intl.DisplayNames(["en"], { type: "language" }).of(l); } catch { return l; } };
  return `<figure class="media"><${b.type} controls playsinline preload="metadata" src="${esc(b.src)}" data-n="${n}" aria-label="${esc(b.title)}">${
    Object.entries(b.captions).map(([l, u]) => `<track kind="subtitles" srclang="${esc(l)}" label="${esc(names(l))}" src="${esc(u)}">`).join("")}</${b.type}>
    <figcaption>${esc(b.title)}<button type="button" data-speed="${n}" aria-label="Speed">1×</button></figcaption></figure>`;
}

// Each recording opens where this member left it, on any device; saved every 10 seconds and when paused or left.
function players(at, blocks) {
  const all = [...main.querySelectorAll("[data-n]")];
  const saves = all.map((p) => {
    const n = +p.dataset.n, start = blocks[n].at;
    let saved = start;
    const save = () => {
      const t = p.ended ? 0 : p.currentTime;
      if (p.readyState && Math.abs(t - saved) > 1) { saved = t; fetch("/api/" + at, { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ block: n, seconds: t }) }).catch(() => {}); }
    };
    p.addEventListener("loadedmetadata", () => { if (start > 5 && start < p.duration - 10) p.currentTime = start; else saved = 0; }, { once: true });
    p.addEventListener("timeupdate", () => { if (Math.abs(p.currentTime - saved) > 10) save(); });
    p.addEventListener("pause", save);
    p.addEventListener("play", () => { for (const o of all) if (o !== p) o.pause(); });
    p.addEventListener("error", () => { p.closest("figure").querySelector("figcaption").textContent = "This recording can't be played right now."; });
    const b = main.querySelector(`[data-speed="${n}"]`), speeds = [1, 1.25, 1.5, 2, 0.75];
    b.onclick = () => { p.playbackRate = speeds[(speeds.indexOf(p.playbackRate) + 1) % speeds.length]; b.textContent = p.playbackRate + "×"; };
    return save;
  });
  leaving = () => saves.forEach((s) => s());
}
addEventListener("pagehide", () => leaving?.());

async function show() {
  const n = ++drawing, [a, slug, step] = location.pathname.split("/").filter(Boolean).map(decodeURIComponent);
  leaving?.(); leaving = null;
  let put;
  try {
    put = await (!a ? pages.home() : a === "courses" ? (step ? pages.lesson(slug, step) : slug ? pages.course(slug) : pages.courses())
      : ["me", "login", "invite"].includes(a) && !slug ? pages[a]() : Promise.reject(new Error("There is no page here.")));
  } catch (e) {
    if (e.status === 401) return go("/login?next=" + enc(location.pathname), true);
    put = () => draw("Not available", `<h1>Not available</h1><p>${esc(e.message)}</p><a class="button wide" href="${a === "courses" && step ? `/courses/${enc(slug)}` : "/"}">Go back</a>`);
  }
  if (n === drawing) put();                       // a slower, older page never replaces a newer one
}
function go(url, replace) {
  history[replace ? "replaceState" : "pushState"](null, "", url);
  return show().then(() => { scrollTo(0, 0); main.focus({ preventScroll: true }); });
}
addEventListener("popstate", show);
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[href]");
  if (!a || a.target || a.origin !== location.origin || a.getAttribute("href").startsWith("#") || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
  e.preventDefault(); go(a.href);
});
show();
