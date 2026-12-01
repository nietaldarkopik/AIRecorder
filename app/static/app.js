// AI Recorder Studio — frontend (vanilla JS)
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const api = async (method, url, body) => {
  const r = await fetch(url, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) { let t = await r.text(); try { t = JSON.parse(t).detail || t } catch { } throw new Error(t) }
  return r.json();
};
const GET = u => api("GET", u), POST = (u, b) => api("POST", u, b || {}), PUT = (u, b) => api("PUT", u, b), DEL = u => api("DELETE", u);
function toast(msg) { const d = document.createElement("div"); d.textContent = msg; $("#toast").append(d); setTimeout(() => d.remove(), 4200) }
function modal(html, buttons = [{ label: "Tutup" }]) {
  $("#modal-body").innerHTML = html; const f = $("#modal-foot"); f.innerHTML = "";
  return new Promise(res => {
    buttons.forEach(b => { const x = document.createElement("button"); x.className = "btn " + (b.cls || ""); x.textContent = b.label; x.onclick = () => { const v = b.value ? b.value() : b.label; $("#modal").classList.add("hidden"); res(v) }; f.append(x) });
    $("#modal").classList.remove("hidden");
  });
}
const fmtT = s => { s = Math.round(s || 0); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}` };
const ago = ts => { const d = (Date.now() / 1000 - ts); return d < 3600 ? `${Math.max(1, d / 60 | 0)} mnt lalu` : d < 86400 ? `${d / 3600 | 0} jam lalu` : `${d / 86400 | 0} hari lalu` };

// ---------------------------------------------------------------- jobs
function watchJob(id, onUpd, onDone) {
  const tick = async () => {
    let j; try { j = await GET("/api/jobs/" + id) } catch { return setTimeout(tick, 2000) }
    onUpd && onUpd(j);
    if (j.status === "done" || j.status === "error") { onDone && onDone(j); refreshJobsMini(); return }
    setTimeout(tick, 1000);
  }; tick();
}
async function refreshJobsMini() {
  const js = (await GET("/api/jobs")).filter(j => j.status === "running" || j.status === "queued");
  $("#jobs-mini").innerHTML = js.length ? js.map(j => `<div class="mj"><span class="spin"></span> ${esc(j.title)} · ${Math.round(j.progress * 100)}%</div>`).join("") : "";
}
setInterval(refreshJobsMini, 3000);
const jobHTML = j => `<div class="job ${j.status}"><div class="inline" style="justify-content:space-between"><b>${esc(j.title)}</b><span>${j.status === "running" ? '<span class="spin"></span> ' : ""}${esc(j.msg)} · ${Math.round(j.progress * 100)}%</span></div>
  <div class="bar"><div style="width:${j.progress * 100}%"></div></div>${j.error ? `<div class="e">${esc(j.error)}</div>` : ""}</div>`;

// ---------------------------------------------------------------- nav
const S = { pid: localStorage.pid || "", proj: null, styles: [], settings: null, selected: new Map(), source: "google_trends", items: [] };
function go(page) {
  $$("#nav a").forEach(a => a.classList.toggle("active", a.dataset.page === page || (page === "project" && a.dataset.page === "projects")));
  $$(".page").forEach(p => p.classList.toggle("active", p.id === "page-" + page));
  if (page === "ideas") loadIdeas();
  if (page === "projects") loadProjects();
  if (page === "styles") loadStyles();
  if (page === "settings") loadSettings();
  if (page !== "project") stopCam();
  window.scrollTo(0, 0);
}
$$("#nav a").forEach(a => a.onclick = () => go(a.dataset.page));
$("#cur-proj").onclick = () => openProject(S.pid);

// ---------------------------------------------------------------- TRENDS
async function initTrends() {
  const srcs = await GET("/api/sources");
  $("#src-chips").innerHTML = srcs.map(s => `<span class="chip ${s.id === S.source ? "active" : ""}" data-s="${s.id}">${esc(s.label)}</span>`).join("");
  $$("#src-chips .chip").forEach(c => c.onclick = () => { S.source = c.dataset.s; $$("#src-chips .chip").forEach(x => x.classList.toggle("active", x === c)); loadTrends() });
  loadTrends();
}
async function loadTrends(q = "") {
  $("#trend-grid").innerHTML = `<div class="empty"><span class="spin"></span> Mengambil data…</div>`;
  $("#trend-err").classList.add("hidden");
  const cb = $("#creator-bar");
  if (S.source === "creators") {
    const st = S.settings || (S.settings = await GET("/api/settings"));
    cb.innerHTML = `<span class="chip active" data-h="">Semua (urut views)</span>` + st.creators.map((c, i) => `<span class="chip" data-i="${i}">${c.platform === "tiktok" ? "♪" : "▶"} ${esc(c.name)}</span>`).join("") + `<a class="chip" onclick="go('settings')">+ kelola</a>`;
    cb.classList.remove("hidden");
    $$(".chip[data-i]", cb).forEach(ch => ch.onclick = async () => {
      $$(".chip", cb).forEach(x => x.classList.toggle("active", x === ch));
      const c = st.creators[ch.dataset.i];
      $("#trend-grid").innerHTML = `<div class="empty"><span class="spin"></span> Membaca ${esc(c.name)}…</div>`;
      const r = await GET(`/api/creator?platform=${c.platform}&handle=${encodeURIComponent(c.handle)}&name=${encodeURIComponent(c.name)}`);
      showTrends(r);
    });
    $(".chip[data-h]", cb).onclick = () => loadTrends();
  } else cb.classList.add("hidden");
  const r = await GET(`/api/trends?source=${S.source}&q=${encodeURIComponent(q)}`);
  showTrends(r);
}
function showTrends(r) {
  S.items = r.items;
  if (r.errors?.length) { $("#trend-err").textContent = r.errors.join("\n"); $("#trend-err").classList.remove("hidden") }
  $("#trend-grid").innerHTML = r.items.length ? r.items.map((it, i) => `
    <div class="card ${S.selected.has(it.id) ? "sel" : ""}" data-i="${i}">
      ${it.image ? `<img class="th" loading="lazy" referrerpolicy="no-referrer" src="${esc(it.image)}" onerror="this.remove()">` : ""}
      <div class="pick">${S.selected.has(it.id) ? "✓" : "+"}</div>
      <div class="bd"><div class="src">${esc(it.source)}</div><div class="tt">${esc(it.title)}</div>
        ${it.summary ? `<div class="sm">${esc(it.summary)}</div>` : ""}
        <div class="ft"><span>${esc(it.meta || "")}</span><a href="${esc(it.url)}" target="_blank" onclick="event.stopPropagation()">buka ↗</a></div></div>
    </div>`).join("") : `<div class="empty">Tidak ada data.</div>`;
  $$("#trend-grid .card").forEach(c => c.onclick = () => {
    const it = S.items[c.dataset.i];
    if (S.selected.has(it.id)) S.selected.delete(it.id); else S.selected.set(it.id, it);
    c.classList.toggle("sel"); $(".pick", c).textContent = S.selected.has(it.id) ? "✓" : "+"; updTray();
  });
}
function updTray() { $("#sel-count").textContent = S.selected.size; $("#select-tray").classList.toggle("hidden", !S.selected.size) }
$("#sel-clear").onclick = () => { S.selected.clear(); updTray(); showTrends({ items: S.items }) };
$("#trend-search").onsubmit = e => { e.preventDefault(); const q = $("#trend-q").value.trim(); if (!["google_news", "youtube"].includes(S.source)) { S.source = "google_news"; $$("#src-chips .chip").forEach(x => x.classList.toggle("active", x.dataset.s === "google_news")) } loadTrends(q) };
const selItems = () => [...S.selected.values()].map(({ news, ...x }) => x);
$("#btn-ideas").onclick = async () => {
  const b = $("#btn-ideas"); b.disabled = true; b.innerHTML = `<span class="spin"></span> AI berpikir…`;
  try {
    const { job } = await POST("/api/ideas/generate", { items: selItems(), n: +$("#idea-n").value, extra: $("#idea-extra").value });
    watchJob(job, j => b.innerHTML = `<span class="spin"></span> ${esc(j.msg)}`, j => {
      b.disabled = false; b.textContent = "✨ Buat Ide";
      if (j.status === "error") return modal(`<h3>Gagal membuat ide</h3><div class="err">${esc(j.error)}</div><p class="hint">Cek Pengaturan → AI, atau pakai "Prompt manual".</p>`);
      S.selected.clear(); updTray(); go("ideas");
    });
  } catch (e) { b.disabled = false; b.textContent = "✨ Buat Ide"; toast(e.message) }
};
$("#btn-ideas-prompt").onclick = async () => {
  const { prompt } = await POST("/api/ideas/generate", { items: selItems(), n: +$("#idea-n").value, extra: $("#idea-extra").value, mode: "prompt" });
  const v = await modal(`<h3>1. Salin prompt ini ke ChatGPT / Claude / Gemini</h3><textarea readonly id="mp">${esc(prompt)}</textarea>
    <h3 style="margin-top:12px">2. Tempel jawaban JSON-nya di sini</h3><textarea id="mj" style="min-height:160px"></textarea>`,
    [{ label: "Salin prompt", cls: "ghost", value: () => { navigator.clipboard.writeText(prompt); toast("Prompt disalin"); return "copy" } }, { label: "Batal" }, { label: "Simpan ide", cls: "primary", value: () => $("#mj").value }]);
  if (v === "copy") return $("#btn-ideas-prompt").onclick();
  if (v && v !== "Batal") { try { await POST("/api/ideas/import", { text: v, items: selItems() }); S.selected.clear(); updTray(); go("ideas") } catch (e) { toast(e.message) } }
};

// ---------------------------------------------------------------- IDEAS
async function loadIdeas() {
  const ideas = await GET("/api/ideas");
  $("#ideas-list").innerHTML = ideas.length ? ideas.map(i => `
    <div class="idea" data-id="${i.id}">
      <div class="inline" style="justify-content:space-between"><span class="tag y">${esc(i.format || "short")}</span><span class="hint">${ago(i.created)}</span></div>
      <h3>${esc(i.title)}</h3>
      ${i.hook ? `<div class="hook">“${esc(i.hook)}”</div>` : ""}
      ${i.angle ? `<div class="row"><b>Sudut:</b> ${esc(i.angle)}</div>` : ""}
      ${i.why ? `<div class="row"><b>Kenapa viral:</b> ${esc(i.why)}</div>` : ""}
      <div>${(i.keywords || []).map(k => `<span class="tag">${esc(k)}</span>`).join("")} ${i.style ? `<span class="tag">gaya: ${esc(i.style)}</span>` : ""}</div>
      <div class="inline" style="margin-top:6px">
        <button class="btn primary sm" data-f="short">+ Proyek Short</button><button class="btn sm" data-f="long">+ Proyek Long</button>
        <span class="grow"></span><button class="btn ghost sm danger" data-del>hapus</button></div>
    </div>`).join("") : `<div class="empty">Belum ada ide. Pilih topik di halaman <a onclick="go('trends')"><b>Tren & Viral</b></a> lalu klik “Buat Ide”.</div>`;
  $$("#ideas-list .idea").forEach(el => {
    const idea = ideas.find(x => x.id === el.dataset.id);
    $$("[data-f]", el).forEach(b => b.onclick = async () => { const p = await POST("/api/projects", { idea, format: b.dataset.f }); openProject(p.id, "script", true) });
    $("[data-del]", el).onclick = async () => { await DEL("/api/ideas/" + idea.id); el.remove() };
  });
}
$("#btn-idea-import").onclick = async () => {
  const v = await modal(`<h3>Tempel JSON ide</h3><textarea id="mj"></textarea>`, [{ label: "Batal" }, { label: "Simpan", cls: "primary", value: () => $("#mj").value }]);
  if (v && v !== "Batal") { await POST("/api/ideas/import", { text: v }); loadIdeas() }
};
$("#btn-idea-blank").onclick = async () => {
  const v = await modal(`<h3>Ide manual</h3><label>Judul / topik <input id="mi-t"></label><label>Sudut pandang <textarea id="mi-a" rows="3"></textarea></label>`,
    [{ label: "Batal" }, { label: "Buat proyek", cls: "primary", value: () => ({ title: $("#mi-t").value, topic: $("#mi-t").value, angle: $("#mi-a").value }) }]);
  if (v && v.title) { const p = await POST("/api/projects", { idea: v, format: "short" }); openProject(p.id, "script") }
};

// ---------------------------------------------------------------- PROJECTS
async function loadProjects() {
  const ps = await GET("/api/projects");
  $("#proj-list").innerHTML = ps.length ? ps.map(p => `<div class="proj" data-id="${p.id}"><h3>${esc(p.title)}</h3>
    <div class="hint">${esc(p.format)} · ${esc(p.aspect)} · gaya ${esc(p.style)}</div>
    <div class="hint">${p.n_rec} rekaman · ${p.n_out} video · ${ago(p.updated)}</div></div>`).join("") : `<div class="empty">Belum ada proyek.</div>`;
  $$("#proj-list .proj").forEach(el => el.onclick = () => openProject(el.dataset.id));
}
$("#btn-proj-new").onclick = async () => { const p = await POST("/api/projects", { title: "Proyek baru", format: "short" }); openProject(p.id, "script") };

async function openProject(pid, tab = "script", autoGen = false) {
  if (!pid) return;
  S.pid = localStorage.pid = pid;
  S.proj = await GET("/api/projects/" + pid);
  $("#cur-proj").innerHTML = `<b>Proyek aktif</b>${esc(S.proj.title)}`; $("#cur-proj").classList.remove("hidden");
  go("project"); renderProjectHead(); showTab(tab);
  if (autoGen && !S.proj.script.sections.length) setTimeout(() => $("#btn-gen-script").click(), 200);
}
function renderProjectHead() {
  const p = S.proj;
  $("#p-title").value = p.title;
  $("#p-meta").textContent = `${p.format === "long" ? "Long video" : "Short video"} · ${p.aspect} · ${p.recordings.length} rekaman · ${(p.renders || []).length} hasil render`;
}
$("#p-title").onchange = async () => { S.proj.title = $("#p-title").value; await PUT("/api/projects/" + S.pid, { title: S.proj.title }); $("#cur-proj").innerHTML = `<b>Proyek aktif</b>${esc(S.proj.title)}` };
$$("#p-tabs a").forEach(a => a.onclick = () => showTab(a.dataset.tab));
function showTab(t) {
  $$("#p-tabs a").forEach(a => a.classList.toggle("active", a.dataset.tab === t));
  $$("#page-project .tab").forEach(x => x.classList.toggle("active", x.id === "tab-" + t));
  if (t === "script") renderScript();
  if (t === "assets") renderAssets();
  if (t === "record") initRecorder(); else stopCam();
  if (t === "render") renderRenderTab();
}

// ---------------------------------------------------------------- SCRIPT
let saveT;
function saveScriptSoon() { clearTimeout(saveT); saveT = setTimeout(saveScript, 700); updStats() }
async function saveScript() { const p = await PUT("/api/projects/" + S.pid, { script: S.proj.script, format: $("#s-format").value, style: $("#s-style").value }); S.proj.format = p.format; S.proj.style = p.style }
function wordsOf(s) { return (s.sections || []).flatMap(x => x.lines).reduce((n, l) => n + l.text.split(/\s+/).filter(Boolean).length, 0) }
function updStats() {
  const w = wordsOf(S.proj.script), n = (S.proj.script.sections || []).reduce((a, s) => a + s.lines.length, 0);
  $("#s-stats").innerHTML = `<span><b>${w}</b> kata</span><span>± <b>${fmtT(w / 2.5)}</b> durasi baca</span><span><b>${n}</b> baris</span><span><b>${(S.proj.script.sections || []).length}</b> bab</span>`;
}
const OV_TYPES = [["none", "— tanpa overlay —"], ["stamp", "Stempel kata"], ["stat", "Angka besar"], ["card", "Kartu info"], ["list", "Daftar poin"], ["quote", "Kutipan"]];
function renderScript() {
  const p = S.proj, s = p.script;
  $("#s-format").value = p.format; $("#s-style").innerHTML = S.styles.map(x => `<option value="${x.id}">${esc(x.label)}</option>`).join(""); $("#s-style").value = p.style;
  $("#s-hook").value = s.hook_title || "";
  const idea = p.idea || {};
  $("#s-idea").innerHTML = idea.title ? `<b>Ide:</b> ${esc(idea.title)}${idea.angle ? " — " + esc(idea.angle) : ""}` : `Tulis topik di catatan lalu klik “Tulis narasi AI”, atau ketik naskah sendiri lewat “Mode teks”.`;
  updStats();
  const assetOpts = sel => `<option value="">— tanpa aset —</option>` + p.assets.filter(a => a.type !== "audio").map(a => `<option value="${a.id}" ${a.id === sel ? "selected" : ""}>${a.type === "video" ? "🎞" : "🖼"} ${esc(a.title.slice(0, 40))}</option>`).join("");
  let n = 0;
  $("#script-editor").innerHTML = (s.sections || []).map((sec, si) => `
    <div class="sec" data-si="${si}">
      <div class="sec-h"><span class="tag y">${si === 0 && !sec.heading ? "HOOK" : "BAB " + (si + 1)}</span><input value="${esc(sec.heading)}" placeholder="Judul bab (tampil sebagai label di video)" data-k="heading">
        <button class="btn ghost sm" data-act="sec-up">↑</button><button class="btn ghost sm danger" data-act="sec-del">hapus bab</button></div>
      ${sec.lines.map((ln, li) => { n++; const ov = ln.overlay || { type: "none" }; const a = p.assets.find(x => x.id === ln.asset); return `
      <div class="ln" data-li="${li}">
        <div class="num">${n}</div>
        <div><textarea data-k="text" rows="2">${esc(ln.text)}</textarea><div class="tw">${ln.text.split(/\s+/).filter(Boolean).length} kata · ±${(ln.text.split(/\s+/).length / 2.5).toFixed(1)} dtk</div></div>
        <div class="meta">
          <div class="r"><input data-k="emphasis" value="${esc((ln.emphasis || []).join(", "))}" placeholder="kata penekanan (zoom)"></div>
          <div class="r"><select data-k="ovtype">${OV_TYPES.map(([v, l]) => `<option value="${v}" ${v === ov.type ? "selected" : ""}>${l}</option>`).join("")}</select>
            ${ov.type === "stat" ? `<input data-k="ovvalue" value="${esc(ov.value)}" placeholder="angka">` : ""}</div>
          ${ov.type !== "none" ? `<div class="r"><input data-k="ovtext" value="${esc(ov.type === "list" ? ov.text : (ov.type === "stat" ? ov.label : ov.text))}" placeholder="${ov.type === "stat" ? "label" : ov.type === "list" ? "judul daftar" : "teks"}">
             ${["card", "quote"].includes(ov.type) ? `<input data-k="ovlabel" value="${esc(ov.label)}" placeholder="${ov.type === "quote" ? "siapa" : "keterangan"}">` : ""}</div>` : ""}
          ${ov.type === "list" ? `<div class="r"><input data-k="ovitems" value="${esc((ov.items || []).join("; "))}" placeholder="poin 1; poin 2; poin 3"></div>` : ""}
          <div class="r"><input data-k="broll" value="${esc(ln.broll)}" placeholder="kata kunci b-roll"><button class="btn sm" data-act="find" title="Cari gambar untuk baris ini" style="flex:0">🔍</button></div>
          <div class="r">${a ? `<img class="athumb" src="/media/${S.pid}/assets/${a.id}.thumb.jpg" onerror="this.style.visibility='hidden'">` : ""}<select data-k="asset">${assetOpts(ln.asset)}</select>
            <select data-k="asset_mode" style="flex:0 0 86px"><option value="auto">auto</option><option value="full" ${ln.asset_mode === "full" ? "selected" : ""}>penuh</option><option value="panel" ${ln.asset_mode === "panel" ? "selected" : ""}>panel</option><option value="split" ${ln.asset_mode === "split" ? "selected" : ""}>split</option></select></div>
          <div class="acts"><button class="btn ghost sm" data-act="up">↑</button><button class="btn ghost sm" data-act="down">↓</button><button class="btn ghost sm" data-act="add">+ baris</button><button class="btn ghost sm danger" data-act="del">✕</button></div>
        </div>
      </div>`}).join("")}
      <button class="btn ghost sm" data-act="add-end">+ baris</button>
    </div>`).join("") + `<button class="btn" id="add-sec">+ Bab baru</button>`;
  $("#add-sec").onclick = () => { s.sections.push({ heading: "Bab baru", lines: [{ id: "N" + Date.now(), text: "Kalimat baru", emphasis: [], overlay: { type: "none" }, broll: "", asset: "", asset_mode: "auto" }] }); saveScriptSoon(); renderScript() };
  $$("#script-editor .sec").forEach(secEl => {
    const sec = s.sections[secEl.dataset.si];
    $(".sec-h input", secEl).oninput = e => { sec.heading = e.target.value; saveScriptSoon() };
    $("[data-act=sec-del]", secEl).onclick = () => { if (confirm("Hapus bab ini?")) { s.sections.splice(secEl.dataset.si, 1); saveScriptSoon(); renderScript() } };
    $("[data-act=sec-up]", secEl).onclick = () => { const i = +secEl.dataset.si; if (i > 0) { [s.sections[i - 1], s.sections[i]] = [s.sections[i], s.sections[i - 1]]; saveScriptSoon(); renderScript() } };
    $("[data-act=add-end]", secEl).onclick = () => { sec.lines.push(newLine()); saveScriptSoon(); renderScript() };
    $$(".ln", secEl).forEach(lnEl => {
      const li = +lnEl.dataset.li, ln = sec.lines[li];
      $$("[data-k]", lnEl).forEach(inp => {
        const k = inp.dataset.k;
        const ev = inp.tagName === "SELECT" ? "onchange" : "oninput";
        inp[ev] = () => {
          const v = inp.value; ln.overlay = ln.overlay || { type: "none", text: "", value: "", label: "", items: [] };
          if (k === "text" || k === "broll" || k === "asset" || k === "asset_mode") ln[k] = v;
          if (k === "emphasis") ln.emphasis = v.split(",").map(x => x.trim()).filter(Boolean);
          if (k === "ovtype") ln.overlay.type = v;
          if (k === "ovvalue") ln.overlay.value = v;
          if (k === "ovtext") { if (ln.overlay.type === "stat") ln.overlay.label = v; else ln.overlay.text = v }
          if (k === "ovlabel") ln.overlay.label = v;
          if (k === "ovitems") ln.overlay.items = v.split(";").map(x => x.trim()).filter(Boolean);
          saveScriptSoon();
          if (["ovtype", "asset"].includes(k)) renderScript();
        };
      });
      $$("[data-act]", lnEl).forEach(b => b.onclick = async () => {
        const a = b.dataset.act;
        if (a === "del") sec.lines.splice(li, 1);
        if (a === "add") sec.lines.splice(li + 1, 0, newLine());
        if (a === "up" && li > 0) [sec.lines[li - 1], sec.lines[li]] = [sec.lines[li], sec.lines[li - 1]];
        if (a === "down" && li < sec.lines.length - 1) [sec.lines[li + 1], sec.lines[li]] = [sec.lines[li], sec.lines[li + 1]];
        if (a === "find") return pickImageForLine(ln);
        saveScriptSoon(); renderScript();
      });
    });
  });
  const src = s.sources || [];
  $("#s-sources").innerHTML = src.length ? `<b>Sumber riset:</b>` + src.map(u => `<a href="${esc(u)}" target="_blank">${esc(u)}</a>`).join("") : "";
  if (s.description) $("#s-sources").innerHTML += `<p style="margin-top:8px"><b>Deskripsi upload:</b> ${esc(s.description)}</p>`;
}
const newLine = () => ({ id: "N" + Date.now() + Math.random().toString(36).slice(2, 5), text: "", emphasis: [], overlay: { type: "none", text: "", value: "", label: "", items: [] }, broll: "", asset: "", asset_mode: "auto" });
$("#s-hook").oninput = e => { S.proj.script.hook_title = e.target.value; saveScriptSoon() };
$("#s-format").onchange = saveScriptSoon; $("#s-style").onchange = saveScriptSoon;

$("#btn-gen-script").onclick = async () => {
  if (S.proj.script.sections.length && !confirm("Ganti naskah yang ada dengan narasi baru dari AI?")) return;
  await saveScript();
  const b = $("#btn-gen-script"); b.disabled = true;
  const topic = S.proj.idea?.title ? "" : ($("#s-extra").value || S.proj.title);
  const { job } = await POST(`/api/projects/${S.pid}/script/generate`, { format: $("#s-format").value, style: $("#s-style").value, extra: $("#s-extra").value, topic });
  watchJob(job, j => b.innerHTML = `<span class="spin"></span> ${esc(j.msg)}`, async j => {
    b.disabled = false; b.textContent = "✨ Tulis narasi AI";
    if (j.status === "error") return modal(`<h3>Gagal menulis narasi</h3><div class="err">${esc(j.error)}</div><p class="hint">Cek Pengaturan → AI, atau gunakan “Prompt manual”.</p>`);
    S.proj = await GET("/api/projects/" + S.pid); renderProjectHead(); renderScript(); toast("Narasi siap. Cek & edit sebelum rekam.");
  });
};
$("#btn-script-prompt").onclick = async () => {
  await saveScript();
  const b = $("#btn-script-prompt"); b.innerHTML = `<span class="spin"></span> riset…`;
  const topic = S.proj.idea?.title ? "" : ($("#s-extra").value || S.proj.title);
  const { job } = await POST(`/api/projects/${S.pid}/script/generate`, { format: $("#s-format").value, style: $("#s-style").value, extra: $("#s-extra").value, topic, mode: "prompt" });
  watchJob(job, null, async j => {
    b.textContent = "📋 Prompt manual";
    if (j.status === "error") return toast(j.error);
    const prompt = j.result.prompt;
    const v = await modal(`<h3>1. Salin prompt (sudah termasuk hasil riset) ke ChatGPT / Claude / Gemini</h3><textarea readonly>${esc(prompt)}</textarea>
      <h3 style="margin-top:12px">2. Tempel jawaban JSON</h3><textarea id="mj" style="min-height:160px"></textarea>`,
      [{ label: "Salin prompt", cls: "ghost", value: () => { navigator.clipboard.writeText(prompt); return "copy" } }, { label: "Batal" }, { label: "Pakai naskah", cls: "primary", value: () => $("#mj").value }]);
    if (v === "copy") { toast("Prompt disalin — tempel jawaban lewat tombol “Tempel JSON”."); return }
    if (v && v !== "Batal") importScript(v, "json");
  });
};
async function importScript(text, kind) { try { S.proj = await POST(`/api/projects/${S.pid}/script/import`, { text, kind }); renderScript(); toast("Naskah diperbarui") } catch (e) { modal(`<div class="err">${esc(e.message)}</div>`) } }
$("#btn-script-import").onclick = async () => {
  const v = await modal(`<h3>Tempel JSON naskah</h3><textarea id="mj"></textarea>`, [{ label: "Batal" }, { label: "Pakai", cls: "primary", value: () => $("#mj").value }]);
  if (v && v !== "Batal") importScript(v, "json");
};
$("#btn-script-textmode").onclick = async () => {
  const on = $("#script-text").classList.toggle("hidden");
  $("#script-editor").classList.toggle("hidden", !on);
  if (!on) $("#s-text").value = (await GET(`/api/projects/${S.pid}/script/text`)).text;
};
$("#btn-text-apply").onclick = async () => { await importScript($("#s-text").value, "text"); $("#script-text").classList.add("hidden"); $("#script-editor").classList.remove("hidden") };

async function pickImageForLine(ln) {
  const q = ln.broll || ln.text.split(" ").slice(0, 5).join(" ");
  const body = `<h3>Gambar untuk: “${esc(ln.text.slice(0, 80))}”</h3><form id="pq" class="inline"><input id="pq-in" class="grow" value="${esc(q)}"><button class="btn">Cari</button></form><div id="pq-res" class="thumbs" style="margin-top:10px"></div>`;
  modal(body, [{ label: "Selesai" }]).then(() => { renderScript() });
  const run = async () => {
    $("#pq-res").innerHTML = `<span class="spin"></span>`;
    const r = await GET("/api/search/images?q=" + encodeURIComponent($("#pq-in").value));
    $("#pq-res").innerHTML = r.map((x, i) => `<div class="t" data-i="${i}"><img referrerpolicy="no-referrer" src="${esc(x.thumb)}"><span>${x.w || ""}×${x.h || ""} ${esc(x.title)}</span></div>`).join("");
    $$("#pq-res .t").forEach(t => t.onclick = async () => {
      t.innerHTML += `<span class="spin" style="position:absolute;top:6px;left:6px"></span>`;
      try { await POST(`/api/projects/${S.pid}/assets/url`, { url: r[t.dataset.i].image, kind: "image", title: $("#pq-in").value, line: ln.id }); t.classList.add("done"); S.proj = await GET("/api/projects/" + S.pid); toast("Gambar dipasang ke baris") }
      catch (e) { toast("Gagal: " + e.message.slice(0, 120)) }
    });
  };
  $("#pq").onsubmit = e => { e.preventDefault(); run() }; run();
}

// ---------------------------------------------------------------- ASSETS
function renderAssets() {
  const p = S.proj;
  $("#asset-lib").innerHTML = p.assets.length ? p.assets.map(a => `<div class="asset">
     <div class="pv">${a.type === "video" ? `<video src="/media/${S.pid}/assets/${a.file}" preload="metadata" muted controls></video>` : a.type === "image" ? `<img src="/media/${S.pid}/assets/${a.file}">` : `<span style="font-size:32px">🎵</span>`}</div>
     <div class="bd"><span class="badge">${a.type}</span><span title="${esc(a.title)}">${esc(a.title)}</span><button class="btn ghost sm danger" data-del="${a.id}">✕</button></div></div>`).join("") : `<div class="empty">Belum ada aset.</div>`;
  $$("#asset-lib [data-del]").forEach(b => b.onclick = async () => { S.proj = await DEL(`/api/projects/${S.pid}/assets/${b.dataset.del}`); renderAssets() });
  if (!$("#img-q").value) $("#img-q").value = p.idea?.keywords?.[0] || p.title;
  if (!$("#vid-q").value) $("#vid-q").value = p.idea?.topic || p.title;
}
async function afterAdd(r) {
  if (r.job) { toast("Mengunduh… (lihat progres di kiri bawah)"); refreshJobsMini(); watchJob(r.job, null, async j => { if (j.status === "error") modal(`<h3>Unduhan gagal</h3><div class="err">${esc(j.error)}</div><p class="hint">Instagram/Facebook/TikTok kadang butuh login → Pengaturan → Cookies browser.</p>`); else toast("Aset ditambahkan"); S.proj = await GET("/api/projects/" + S.pid); renderAssets() }) }
  else { S.proj = await GET("/api/projects/" + S.pid); renderAssets(); toast("Aset ditambahkan") }
}
$("#img-search").onsubmit = async e => {
  e.preventDefault(); $("#img-results").innerHTML = `<span class="spin"></span>`;
  try {
    const r = await GET("/api/search/images?q=" + encodeURIComponent($("#img-q").value));
    $("#img-results").innerHTML = r.map((x, i) => `<div class="t" data-i="${i}" title="${esc(x.title)}"><img loading="lazy" referrerpolicy="no-referrer" src="${esc(x.thumb)}"><span>${x.w || ""}×${x.h || ""}</span></div>`).join("");
    $$("#img-results .t").forEach(t => t.onclick = async () => { t.classList.add("done"); try { await afterAdd(await POST(`/api/projects/${S.pid}/assets/url`, { url: r[t.dataset.i].image, kind: "image", title: $("#img-q").value })) } catch (e) { t.classList.remove("done"); toast("Gagal: " + e.message.slice(0, 100)) } });
  } catch (e) { $("#img-results").innerHTML = `<div class="err">${esc(e.message)}</div>` }
};
$("#vid-search").onsubmit = async e => {
  e.preventDefault(); $("#vid-results").innerHTML = `<span class="spin"></span>`;
  const r = await GET("/api/search/videos?q=" + encodeURIComponent($("#vid-q").value));
  $("#vid-results").innerHTML = r.map((x, i) => `<div class="v"><img referrerpolicy="no-referrer" src="${esc(x.thumb)}"><div><b>${esc(x.title)}</b><br>${esc(x.channel || "")} · ${fmtT(x.duration)}</div><button class="btn sm" data-i="${i}">ambil</button></div>`).join("");
  $$("#vid-results [data-i]").forEach(b => b.onclick = async () => {
    const x = r[b.dataset.i];
    const v = await modal(`<h3>Ambil potongan video</h3><p class="hint">${esc(x.title)}</p><div class="inline"><label>Mulai (detik) <input id="cs" value="0"></label><label>Akhir (detik) <input id="ce" value="${Math.min(15, x.duration || 15)}"></label></div><p class="hint">Ambil secukupnya (5–15 dtk) & perhatikan hak cipta; gunakan sebagai cuplikan pendukung/komentar.</p>`,
      [{ label: "Batal" }, { label: "Unduh", cls: "primary", value: () => ({ s: $("#cs").value, e: $("#ce").value }) }]);
    if (v && v.s !== undefined) afterAdd(await POST(`/api/projects/${S.pid}/assets/url`, { url: x.url, kind: "video", title: x.title, start: +v.s || 0, end: +v.e || null }));
  });
};
$("#url-dl").onsubmit = async e => {
  e.preventDefault(); const url = $("#url-in").value.trim(); if (!url) return;
  try { await afterAdd(await POST(`/api/projects/${S.pid}/assets/url`, { url, kind: $("#url-kind").value, start: $("#url-start").value ? +$("#url-start").value : null, end: $("#url-end").value ? +$("#url-end").value : null, fallback_video: true })); $("#url-in").value = "" }
  catch (er) { toast(er.message.slice(0, 200)) }
};
$("#asset-file").onchange = async e => {
  for (const f of e.target.files) { const fd = new FormData(); fd.append("file", f); await fetch(`/api/projects/${S.pid}/assets/upload`, { method: "POST", body: fd }) }
  e.target.value = ""; afterAdd({});
};
$("#btn-auto-assets").onclick = async () => { const { job } = await POST(`/api/projects/${S.pid}/assets/auto`); toast("Mencari gambar untuk setiap baris…"); watchJob(job, null, async j => { toast(j.status === "done" ? `${j.result.added} gambar dipasang ke ${j.result.lines} baris` : j.error); S.proj = await GET("/api/projects/" + S.pid); renderAssets() }) };

// ---------------------------------------------------------------- RECORDER
const R = { stream: null, rec: null, chunks: [], t0: 0, timer: null, scroll: false, raf: null, blob: null, mime: "", ac: null };
async function initRecorder() {
  buildPrompter();
  try {
    if (!R.stream) await startCam();
    const devs = await navigator.mediaDevices.enumerateDevices();
    const cs = devs.filter(d => d.kind === "videoinput"), ms = devs.filter(d => d.kind === "audioinput");
    const curV = R.stream?.getVideoTracks()[0]?.getSettings().deviceId, curA = R.stream?.getAudioTracks()[0]?.getSettings().deviceId;
    $("#cam-sel").innerHTML = cs.map(d => `<option value="${d.deviceId}" ${d.deviceId === curV ? "selected" : ""}>${esc(d.label || "Kamera")}</option>`).join("");
    $("#mic-sel").innerHTML = ms.map(d => `<option value="${d.deviceId}" ${d.deviceId === curA ? "selected" : ""}>${esc(d.label || "Mic")}</option>`).join("");
  } catch (e) { modal(`<h3>Kamera tidak bisa dibuka</h3><div class="err">${esc(e.message)}</div><p class="hint">Izinkan akses kamera & mikrofon di browser. Buka lewat http://localhost (bukan IP lain).</p>`) }
}
async function startCam() {
  stopCam(true);
  const res = +$("#res-sel").value;
  R.stream = await navigator.mediaDevices.getUserMedia({
    video: { deviceId: $("#cam-sel").value ? { exact: $("#cam-sel").value } : undefined, width: { ideal: res === 1080 ? 1920 : 1280 }, height: { ideal: res }, frameRate: { ideal: 30 } },
    audio: { deviceId: $("#mic-sel").value ? { exact: $("#mic-sel").value } : undefined, echoCancellation: false, noiseSuppression: true, autoGainControl: false, channelCount: 1 }
  });
  $("#cam").srcObject = R.stream;
  const ac = R.ac = new AudioContext(); const an = ac.createAnalyser(); an.fftSize = 512; ac.createMediaStreamSource(R.stream).connect(an);
  const buf = new Uint8Array(an.fftSize);
  const loop = () => { if (R.ac !== ac) return; an.getByteTimeDomainData(buf); let m = 0; for (const v of buf) m = Math.max(m, Math.abs(v - 128)); $("#mic-level").style.width = Math.min(100, m / 128 * 140) + "%"; requestAnimationFrame(loop) }; loop();
  const s = R.stream.getVideoTracks()[0].getSettings();
  toast(`Kamera ${s.width}×${s.height} @${Math.round(s.frameRate || 30)}fps`);
}
function stopCam(keepUI) { if (R.rec && R.rec.state === "recording") return; R.stream?.getTracks().forEach(t => t.stop()); R.stream = null; if (R.ac) { R.ac.close(); R.ac = null } }
["#cam-sel", "#mic-sel", "#res-sel"].forEach(s => $(s).onchange = () => startCam().catch(e => toast(e.message)));
$("#mirror").onchange = () => $("#cam").classList.toggle("mirror", $("#mirror").checked); $("#cam").classList.add("mirror");
$("#show-guides").onchange = () => $("#guides").classList.toggle("on", $("#show-guides").checked);
$("#tp-size").oninput = () => $("#prompter-text").style.fontSize = $("#tp-size").value + "px";
$("#tp-speed").oninput = () => $("#tp-speed-v").textContent = $("#tp-speed").value; $("#tp-speed-v").textContent = 40;
$("#tp-pos").onchange = () => { $("#prompter").className = "prompter " + ($("#tp-pos").value === "top" ? "" : $("#tp-pos").value) };
function buildPrompter() {
  const s = S.proj.script;
  const fmt = (t, em) => { let h = esc(t); (em || []).forEach(w => { if (w) h = h.replace(new RegExp(`(^|[^\\wÀ-ɏ])(${w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})(?=[^\\wÀ-ɏ]|$)`, "i"), "$1<b>$2</b>") }); return h };
  $("#prompter-text").innerHTML = (s.sections || []).length ? s.sections.map(sec => (sec.heading ? `<h4>— ${esc(sec.heading)} —</h4>` : "") + sec.lines.map(l => `<p>${fmt(l.text, l.emphasis)}</p>`).join("")).join("")
    : `<p>Belum ada naskah. Kamu tetap bisa merekam bebas — caption & potongan jeda tetap dibuat otomatis.</p>`;
  $("#prompter").scrollTop = 0;
}
function scrollLoop(ts0) {
  let last = performance.now();
  const step = now => { const dt = (now - last) / 1000; last = now; if (R.scroll) $("#prompter").scrollTop += dt * +$("#tp-speed").value; R.raf = requestAnimationFrame(step) };
  cancelAnimationFrame(R.raf); R.raf = requestAnimationFrame(step);
}
document.addEventListener("keydown", e => {
  if (!$("#tab-record").classList.contains("active") || ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
  if (e.code === "Space") { e.preventDefault(); R.scroll = !R.scroll; if (R.scroll) scrollLoop() }
  if (e.code === "ArrowDown") { e.preventDefault(); $("#prompter").scrollTop += 60 }
  if (e.code === "ArrowUp") { e.preventDefault(); $("#prompter").scrollTop -= 60 }
  if (e.code === "KeyR") { e.preventDefault(); (R.rec && R.rec.state === "recording") ? $("#btn-stop").click() : $("#btn-rec").click() }
});
$("#btn-rec").onclick = async () => {
  if (!R.stream) await startCam();
  $("#rec-result").classList.add("hidden"); $("#btn-rec").disabled = true;
  $("#prompter").scrollTop = 0;
  const cd = $("#countdown"); cd.classList.remove("hidden");
  for (const n of [3, 2, 1]) { cd.textContent = n; await new Promise(r => setTimeout(r, 800)) }
  cd.classList.add("hidden");
  const mimes = ["video/mp4;codecs=avc1.640028,mp4a.40.2", "video/mp4", "video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"];
  R.mime = mimes.find(m => MediaRecorder.isTypeSupported(m)) || "";
  R.chunks = [];
  R.rec = new MediaRecorder(R.stream, { mimeType: R.mime, videoBitsPerSecond: 12_000_000, audioBitsPerSecond: 192_000 });
  R.rec.ondataavailable = e => e.data.size && R.chunks.push(e.data);
  R.rec.onstop = () => {
    R.blob = new Blob(R.chunks, { type: R.mime.split(";")[0] || "video/webm" });
    $("#rec-play").src = URL.createObjectURL(R.blob); $("#rec-result").classList.remove("hidden");
  };
  R.rec.start(1000); R.t0 = Date.now();
  $("#rec-badge").classList.remove("hidden"); $("#btn-stop").disabled = false;
  R.timer = setInterval(() => $("#rec-time").textContent = fmtT((Date.now() - R.t0) / 1000), 500);
  R.scroll = +$("#tp-speed").value > 0; scrollLoop();
};
$("#btn-stop").onclick = () => {
  if (R.rec?.state === "recording") R.rec.stop();
  clearInterval(R.timer); R.scroll = false; $("#rec-badge").classList.add("hidden"); $("#btn-stop").disabled = true; $("#btn-rec").disabled = false;
};
$("#btn-rec-discard").onclick = () => { R.blob = null; $("#rec-result").classList.add("hidden") };
function uploadRec(blob, ext, name) {
  return new Promise((res, rej) => {
    const x = new XMLHttpRequest(); x.open("POST", `/api/projects/${S.pid}/recordings?ext=${ext}&name=${encodeURIComponent(name || "")}`);
    x.upload.onprogress = e => $("#up-prog").style.width = (e.loaded / e.total * 100) + "%";
    x.onload = () => x.status < 300 ? res(JSON.parse(x.responseText)) : rej(new Error(x.responseText)); x.onerror = () => rej(new Error("upload gagal")); x.send(blob);
  });
}
$("#btn-rec-save").onclick = async () => {
  if (!R.blob) return; $("#btn-rec-save").disabled = true;
  try {
    const r = await uploadRec(R.blob, R.mime.includes("mp4") ? "mp4" : "webm");
    toast("Rekaman tersimpan: " + r.file); S.proj = await GET("/api/projects/" + S.pid); renderProjectHead();
    R.blob = null; $("#rec-result").classList.add("hidden"); S.selRec = r.file; showTab("render");
  } catch (e) { toast(e.message) } finally { $("#btn-rec-save").disabled = false; $("#up-prog").style.width = 0 }
};
$("#rec-file").onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  $("#rec-result").classList.remove("hidden"); $("#rec-play").src = URL.createObjectURL(f);
  const r = await uploadRec(f, f.name.split(".").pop(), f.name); e.target.value = "";
  toast("Rekaman diupload"); S.proj = await GET("/api/projects/" + S.pid); renderProjectHead(); S.selRec = r.file; showTab("render");
};

// ---------------------------------------------------------------- RENDER
function renderRenderTab() {
  const p = S.proj, ro = p.render_opts || {};
  S.selRec = S.selRec && p.recordings.find(r => r.file === S.selRec) ? S.selRec : (p.recordings.at(-1)?.file || "");
  $("#rec-list").innerHTML = p.recordings.length ? p.recordings.map(r => `<div class="r ${r.file === S.selRec ? "sel" : ""}" data-f="${esc(r.file)}">
    <video src="/media/${S.pid}/recordings/${encodeURIComponent(r.file)}#t=2" preload="metadata" muted></video>
    <div><b>${esc(r.name || r.file)}</b><br>${ago(r.created)} · ${((r.size || 0) / 1e6).toFixed(0)} MB</div><button class="btn ghost sm danger" data-del>✕</button></div>`).join("")
    : `<div class="empty">Belum ada rekaman. Rekam di tab <a onclick="showTab('record')"><b>3. Rekam</b></a> atau upload file.</div>`;
  $$("#rec-list .r").forEach(el => {
    el.onclick = () => { S.selRec = el.dataset.f; $$("#rec-list .r").forEach(x => x.classList.toggle("sel", x === el)) };
    $("[data-del]", el).onclick = async e => { e.stopPropagation(); if (confirm("Hapus rekaman ini?")) { S.proj = await DEL(`/api/projects/${S.pid}/recordings/${encodeURIComponent(el.dataset.f)}`); renderRenderTab() } };
  });
  S.selStyle = S.selStyle || ro.style || p.style || "pop";
  $("#r-aspect").value = ro.aspect || p.aspect;
  const drawStyles = () => {
    const asp = $("#r-aspect").value.replace(":", "x");
    $("#style-pick").innerHTML = S.styles.map(s => `<div class="sp ${s.id === S.selStyle ? "sel" : ""}" data-s="${s.id}"><img src="/style_previews/${s.id}_${asp}.jpg" onerror="this.style.opacity=.2" style="${asp === "9x16" ? "aspect-ratio:9/16;max-height:230px;object-fit:cover" : ""}"><div>${esc(s.label)}</div></div>`).join("");
    $$("#style-pick .sp").forEach(el => el.onclick = () => { S.selStyle = el.dataset.s; drawStyles() });
  };
  $("#r-aspect").onchange = drawStyles; drawStyles();
  const o = ro.opts || {};
  $("#o-captions").checked = o.captions ?? true; $("#o-sfx").checked = o.sfx ?? true; $("#o-cut").checked = o.cut_unscripted ?? true; $("#o-hook").checked = o.hook_title ?? true;
  $("#o-pause").value = String(o.max_pause ?? 0.45);
  $("#o-music").innerHTML = `<option value="">— tanpa musik —</option>` + p.assets.filter(a => a.type === "audio").map(a => `<option value="${a.id}">${esc(a.title)}</option>`).join("");
  $("#o-music").value = o.music || ""; $("#o-mvol").value = o.music_vol ?? 0.16;
  renderOutputs(); renderJobs();
}
function buildBody() {
  return { rec: S.selRec, style: S.selStyle, aspect: $("#r-aspect").value, opts: { captions: $("#o-captions").checked, sfx: $("#o-sfx").checked, cut_unscripted: $("#o-cut").checked, hook_title: $("#o-hook").checked, max_pause: +$("#o-pause").value, music: $("#o-music").value, music_vol: +$("#o-mvol").value } };
}
async function renderJobs() {
  const js = await GET("/api/jobs?pid=" + S.pid);
  $("#job-list").innerHTML = js.length ? js.slice(0, 6).map(jobHTML).join("") : `<div class="hint">Belum ada proses.</div>`;
}
function trackJob(job, onDone) {
  renderJobs(); refreshJobsMini();
  watchJob(job, () => $("#tab-render").classList.contains("active") && renderJobs(), j => { renderJobs(); onDone(j) });
}
$("#btn-preview").onclick = async () => {
  if (!S.selRec) return toast("Pilih rekaman dulu");
  const { job } = await POST(`/api/projects/${S.pid}/preview`, buildBody());
  toast("Preview diproses. Rekaman baru perlu dianalisis dulu (transkripsi ±1–2× durasi video).");
  trackJob(job, j => {
    if (j.status !== "done") return;
    const r = j.result; $("#preview-box").classList.remove("hidden");
    $("#preview-info").innerHTML = `Durasi hasil ±<b>${fmtT(r.dur)}</b> · ${r.lines_found} baris naskah ditemukan · ${r.segments} potongan` + (r.missing.length ? `<div class="err">Baris tidak terdeteksi di rekaman (mungkin terlewat/berbeda jauh):\n${r.missing.map(esc).join("\n")}</div>` : "");
    $("#preview-imgs").innerHTML = r.images.map(f => `<img src="/media/${S.pid}/work/preview/${f}?t=${Date.now()}">`).join("");
    $$("#preview-imgs img").forEach(im => im.onclick = () => modal(`<img class="full" src="${im.src}">`));
  });
};
$("#btn-build").onclick = async () => {
  if (!S.selRec) return toast("Pilih rekaman dulu");
  const { job } = await POST(`/api/projects/${S.pid}/build`, buildBody());
  toast("Render masuk antrean");
  trackJob(job, async j => { S.proj = await GET("/api/projects/" + S.pid); renderOutputs(); if (j.status === "done") toast("🎉 Video selesai!") });
};
function renderOutputs() {
  const rs = [...(S.proj.renders || [])].reverse();
  $("#outputs").innerHTML = rs.length ? rs.map(r => `<div class="out"><video src="/media/${S.pid}/output/${encodeURIComponent(r.file)}" controls preload="metadata" style="${r.aspect === "9:16" ? "max-height:560px" : ""}"></video>
    <div class="inline"><span>${esc(S.styles.find(s => s.id === r.style)?.label || r.style)} · ${r.aspect} · ${fmtT(r.dur)} · ${ago(r.created)}</span>
    <span><a class="btn sm" href="/media/${S.pid}/output/${encodeURIComponent(r.file)}" download>⬇ Download</a> <button class="btn ghost sm danger" data-del="${esc(r.file)}">hapus</button></span></div>
    ${r.missing?.length ? `<div class="hint">⚠ ${r.missing.length} baris naskah tidak ditemukan di rekaman.</div>` : ""}</div>`).join("") : `<div class="hint">Belum ada hasil.</div>`;
  $$("#outputs [data-del]").forEach(b => b.onclick = async () => { if (confirm("Hapus video ini?")) { S.proj = await DEL(`/api/projects/${S.pid}/renders/${encodeURIComponent(b.dataset.del)}`); renderOutputs() } });
}

// ---------------------------------------------------------------- STYLES
function loadStyles() {
  $("#styles-gallery").innerHTML = S.styles.map(s => `<div class="style-card"><div class="imgs"><img src="/style_previews/${s.id}_16x9_sheet.jpg" style="grid-column:span 2;aspect-ratio:auto"></div>
     <div class="imgs" style="grid-template-columns:1fr"><img src="/style_previews/${s.id}_9x16_sheet.jpg" style="aspect-ratio:auto"></div>
     <div class="bd"><h3>${esc(s.label)}</h3><p>${esc(s.desc)}</p><p><b>Cocok untuk:</b> ${esc(s.ref)}</p></div></div>`).join("");
}

// ---------------------------------------------------------------- SETTINGS
async function loadSettings() {
  const s = S.settings = await GET("/api/settings"), l = s.llm;
  $("#st-provider").value = l.provider; $("#st-ollama-url").value = l.ollama_url; $("#st-ollama-model").value = l.ollama_model;
  $("#st-openai-base").value = l.openai_base; $("#st-openai-model").value = l.openai_model; $("#st-openai-key").placeholder = l.openai_key_set ? "•••••• (tersimpan)" : "belum diisi";
  $("#st-anth-model").value = l.anthropic_model; $("#st-anth-key").placeholder = l.anthropic_key_set ? "•••••• (tersimpan)" : "belum diisi";
  $("#st-whisper").value = s.whisper_model; $("#st-threads").value = s.cpu_threads; $("#st-cookies").value = s.cookies_browser || "";
  provVis(); drawCreators();
}
function provVis() { $$("[data-prov]").forEach(d => d.classList.toggle("hidden", d.dataset.prov !== $("#st-provider").value)) }
$("#st-provider").onchange = provVis;
function drawCreators() {
  $("#st-creators").innerHTML = S.settings.creators.map((c, i) => `<div class="cr"><span><b>${esc(c.name)}</b> <span class="hint">${c.platform} · ${esc(c.handle)}</span></span><button class="btn ghost sm danger" data-i="${i}">hapus</button></div>`).join("");
  $$("#st-creators [data-i]").forEach(b => b.onclick = async () => { S.settings.creators.splice(b.dataset.i, 1); await POST("/api/settings", { creators: S.settings.creators }); drawCreators() });
}
$("#st-creator-add").onsubmit = async e => {
  e.preventDefault(); const c = { name: $("#cr-name").value || $("#cr-handle").value, platform: $("#cr-plat").value, handle: $("#cr-handle").value.trim() }; if (!c.handle) return;
  S.settings.creators.push(c); await POST("/api/settings", { creators: S.settings.creators }); drawCreators(); $("#cr-name").value = $("#cr-handle").value = ""; toast("Kreator ditambahkan");
};
const saveSettings = async () => {
  S.settings = await POST("/api/settings", {
    llm: { provider: $("#st-provider").value, ollama_url: $("#st-ollama-url").value, ollama_model: $("#st-ollama-model").value, openai_base: $("#st-openai-base").value, openai_model: $("#st-openai-model").value, openai_key: $("#st-openai-key").value, anthropic_model: $("#st-anth-model").value, anthropic_key: $("#st-anth-key").value },
    whisper_model: $("#st-whisper").value, cpu_threads: +$("#st-threads").value, cookies_browser: $("#st-cookies").value
  }); $("#st-openai-key").value = $("#st-anth-key").value = ""; loadSettings(); toast("Pengaturan disimpan");
};
$("#st-save").onclick = saveSettings; $("#st-save2").onclick = saveSettings;
$("#st-test").onclick = async () => { await saveSettings(); $("#st-test-out").innerHTML = `<span class="spin"></span> menghubungi AI…`; try { const r = await POST("/api/llm/test"); $("#st-test-out").textContent = `✓ ${r.sec} dtk: ${r.reply}` } catch (e) { $("#st-test-out").textContent = "✗ " + e.message.slice(0, 200) } };

// ---------------------------------------------------------------- boot
(async () => {
  S.styles = await GET("/api/styles");
  initTrends();
  if (S.pid) { try { const p = await GET("/api/projects/" + S.pid); S.proj = p; $("#cur-proj").innerHTML = `<b>Proyek aktif</b>${esc(p.title)}`; $("#cur-proj").classList.remove("hidden") } catch { S.pid = "" } }
  refreshJobsMini();
})();
