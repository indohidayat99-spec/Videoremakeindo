const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

let META = null;
let current = null;      // proyek aktif
let pollTimer = null;
const dirty = new Set(); // naskah yang sedang diedit (jangan ditimpa saat polling)

async function api(path, opts = {}) {
  const o = { ...opts };
  if (o.json !== undefined) {
    o.body = JSON.stringify(o.json);
    o.headers = { "Content-Type": "application/json" };
    delete o.json;
  }
  const r = await fetch(path, o);
  if (r.status === 401) { location.href = "/login"; throw new Error("login"); }
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch {}
    alert(msg);
    throw new Error(msg);
  }
  return r.headers.get("content-type")?.includes("json") ? r.json() : r.text();
}

// ------------------------------------------------------------- proyek
async function loadProjects() {
  const list = await api("/api/projects");
  $("#projectList").innerHTML = list.map((p) =>
    `<li data-id="${p.id}" class="${current?.id === p.id ? "active" : ""}">
       <span>${esc(p.name)}</span><span class="muted small">${p.scripts}</span></li>`).join("");
  $$("#projectList li").forEach((li) => (li.onclick = () => openProject(li.dataset.id)));
}

$("#newProject").onsubmit = async (e) => {
  e.preventDefault();
  const p = await api("/api/projects", { method: "POST", json: { name: $("#newName").value } });
  $("#newName").value = "";
  await loadProjects();
  openProject(p.id);
};

$("#delProject").onclick = async () => {
  if (!confirm(`Hapus proyek "${current.name}" beserta semua naskah & videonya?`)) return;
  await api(`/api/projects/${current.id}`, { method: "DELETE" });
  current = null;
  location.hash = "";
  $("#project").hidden = true; $("#empty").hidden = false;
  loadProjects();
};

async function openProject(id) {
  location.hash = id;
  dirty.clear();
  current = await api(`/api/projects/${id}`);
  $("#empty").hidden = true; $("#project").hidden = false;
  renderProject(true);
  loadProjects();
  schedulePoll();
}

async function refresh() {
  if (!current) return;
  current = await api(`/api/projects/${current.id}`);
  renderProject(false);
  schedulePoll();
}

function busy() {
  return current && (current.task?.state === "running" ||
    current.scripts.some((s) => ["queued", "running"].includes(s.video?.state)));
}
function schedulePoll() {
  clearTimeout(pollTimer);
  if (busy()) pollTimer = setTimeout(refresh, 2000);
}

// ------------------------------------------------------------- render UI
function renderProject(full) {
  const p = current;
  $("#pName").textContent = p.name;
  $("#exportTxt").href = `/api/projects/${p.id}/export.txt`;

  // status tugas
  const t = p.task || {};
  const bar = $("#taskBar");
  bar.hidden = !t.state || t.state === "idle";
  bar.className = t.state;
  if (t.state === "running") bar.innerHTML = `<span class="spinner"></span>${esc(t.message)}`;
  else if (t.state === "error") bar.textContent = "⚠ " + t.error;
  else if (t.state === "done") bar.textContent = "✓ " + t.message;
  const running = t.state === "running";
  $$("#referenceForm button, #genForm button, #reanalyze").forEach((b) => (b.disabled = running));

  // referensi
  const ref = p.reference;
  if (full) { $("#refForm").hidden = !!ref; }
  $("#refView").hidden = !ref || !$("#refForm").hidden;
  if (ref) {
    $("#refTitle").textContent = ref.title || "(tanpa judul)";
    $("#refMeta").textContent = [ref.platform, ref.uploader, ref.duration ? Math.round(ref.duration) + " detik" : "",
      ref.language ? "bahasa: " + ref.language : "", ref.transcript.split(/\s+/).length + " kata"].filter(Boolean).join(" · ");
    $("#refTranscript").textContent = ref.transcript;
    $("#frames").innerHTML = (ref.frames || []).map((f) => `<img src="/api/projects/${p.id}/frames/${f}">`).join("");
  }

  // analisis
  $("#analysisCard").hidden = !p.analysis;
  $("#genCard").hidden = !p.analysis;
  if (p.analysis) renderAnalysis(p.analysis);

  // render & naskah
  $("#renderCard").hidden = !p.scripts.length;
  $("#musicState").textContent = p.has_music ? "✓ musik terpasang" : "belum ada musik";
  $("#delMusic").hidden = !p.has_music;
  renderScripts();
}

function renderAnalysis(a) {
  const item = (k, v) => v && (Array.isArray(v) ? v.length : true)
    ? `<div class="an-item"><b>${k}</b>${Array.isArray(v) ? "<ul>" + v.map((x) => `<li>${esc(x)}</li>`).join("") + "</ul>" : esc(v)}</div>` : "";
  const beats = (a.structure || []).map((b) =>
    `<div style="flex:${Math.max(4, b.share_percent)}" title="${esc(b.beat)}: ${esc(b.purpose)}">${esc(b.beat)}</div>`).join("");
  $("#analysis").innerHTML = `
    <p>${esc(a.summary)}</p>
    <div class="beats">${beats}</div>
    <div class="an-grid">
      ${item("Genre", a.genre)}${item("Nada", a.tone)}${item("Penonton", a.target_audience)}
      ${item("Teknik hook", a.hook_technique)}${item("Ritme", a.pacing)}${item("Gaya narasi", a.narration_style)}
      ${item("Gaya visual", a.visual_style)}${item("Teknik bercerita", a.storytelling_devices)}
      ${item("Kenapa berhasil", a.why_it_works)}
      ${item("Struktur", (a.structure || []).map((b) => `${b.beat} (${b.share_percent}%): ${b.purpose}`))}
      ${item("Perlu dihindari", a.content_warnings)}
    </div>`;
}

function renderScripts() {
  const box = $("#scripts");
  const ids = current.scripts.map((s) => s.id);
  // hapus kartu yang tidak ada lagi
  $$(".script", box).forEach((el) => { if (!ids.includes(el.dataset.id)) el.remove(); });
  current.scripts.slice().reverse().forEach((s, i) => {
    let el = $(`.script[data-id="${s.id}"]`, box);
    if (!el) {
      el = $("#scriptTpl").content.firstElementChild.cloneNode(true);
      el.dataset.id = s.id;
      box.insertBefore(el, box.children[i] || null);
      wireScript(el);
    }
    if (!dirty.has(s.id)) fillScript(el, s);
    fillVideo(el, s);
  });
}

function fillScript(el, s) {
  $(".title", el).textContent = s.title;
  $(".logline", el).textContent = s.logline || "";
  $(".scenes", el).innerHTML = s.scenes.map((sc, i) => `
    <li>
      <div class="narr" contenteditable="true">${esc(sc.narration)}</div>
      ${sc.on_screen_text ? `<div class="ost" contenteditable="true">${esc(sc.on_screen_text)}</div>` : ""}
      <div class="vis">🎥 <span>${esc(sc.visual)}</span>
        <span class="muted">[${esc(sc.stock_keywords)}]</span>
        ${sc.custom_media
          ? `<button class="ghost media-btn clear-media" data-i="${i}">✓ media sendiri · hapus</button>`
          : `<label class="button ghost media-btn">+ gambar/video sendiri<input type="file" hidden accept="image/*,video/*" data-i="${i}" class="up-media"></label>`}
      </div>
    </li>`).join("");
  $(".caption", el).textContent = (s.caption || "") + "\n" + (s.hashtags || []).map((h) => "#" + h.replace(/^#/, "")).join(" ");
  $(".save", el).hidden = true;
}

function fillVideo(el, s) {
  const v = s.video || {};
  const vbox = $(".vbox", el);
  const key = `${v.state}|${v.version}|${v.message}|${v.error}`;
  if (vbox.dataset.key === key) return;
  vbox.dataset.key = key;
  const base = `/api/projects/${current.id}/scripts/${s.id}/video`;
  if (v.state === "done") {
    vbox.innerHTML = `<video controls preload="metadata" src="${base}?v=${v.version}"></video>
      <a class="button ghost small" href="${base}?download=1">⬇ Unduh MP4</a>`;
  } else if (v.state === "queued" || v.state === "running") {
    vbox.innerHTML = `<div class="placeholder"><div><span class="spinner"></span>${esc(v.message)}</div></div>`;
  } else if (v.state === "error") {
    vbox.innerHTML = `<div class="placeholder"><div>⚠ Render gagal<div class="err">${esc(v.error)}</div></div></div>`;
  } else {
    vbox.innerHTML = `<div class="placeholder">Belum dirender</div>`;
  }
  $$(".render, .renderOwn", el).forEach((b) => (b.disabled = ["queued", "running"].includes(v.state)));
}

function collectScript(el) {
  const s = current.scripts.find((x) => x.id === el.dataset.id);
  const scenes = $$(".scenes li", el).map((li, i) => ({
    ...s.scenes[i],
    narration: $(".narr", li).innerText.trim(),
    ...($(".ost", li) ? { on_screen_text: $(".ost", li).innerText.trim() } : {}),
  }));
  return { title: $(".title", el).innerText.trim(), scenes };
}

function wireScript(el) {
  const sid = el.dataset.id;
  const url = () => `/api/projects/${current.id}/scripts/${sid}`;
  el.addEventListener("input", (e) => {
    if (e.target.isContentEditable) { dirty.add(sid); $(".save", el).hidden = false; }
  });
  const save = async () => {
    if (!dirty.has(sid)) return;
    current = await api(url(), { method: "PUT", json: collectScript(el) });
    dirty.delete(sid);
    $(".save", el).hidden = true;
  };
  $(".save", el).onclick = save;
  $(".del", el).onclick = async () => {
    if (!confirm("Hapus naskah ini?")) return;
    await api(url(), { method: "DELETE" });
    dirty.delete(sid);
    refresh();
  };
  el.addEventListener("change", async (e) => {
    if (!e.target.classList.contains("up-media")) return;
    await save();
    const fd = new FormData();
    fd.append("file", e.target.files[0]);
    await api(`${url()}/scenes/${e.target.dataset.i}/media`, { method: "POST", body: fd });
    refresh();
  });
  el.addEventListener("click", async (e) => {
    if (!e.target.classList.contains("clear-media")) return;
    await api(`${url()}/scenes/${e.target.dataset.i}/media`, { method: "DELETE" });
    refresh();
  });
  const doRender = async (voiceFile) => {
    await save();
    const fd = renderForm();
    if (voiceFile) { fd.set("voice_mode", "upload"); fd.append("voice_file", voiceFile); }
    await api(`${url()}/render`, { method: "POST", body: fd });
    refresh();
  };
  $(".render", el).onclick = () => doRender();
  $(".renderOwn", el).onclick = () => {
    const f = $(".voiceFile", el).files[0];
    if (!f) return alert("Pilih file rekaman suara dulu");
    doRender(f);
  };
}

function renderForm() {
  return new FormData($("#renderOpts"));
}

// ------------------------------------------------------------- form referensi
$$(".tabs button").forEach((b) => (b.onclick = () => {
  $$(".tabs button").forEach((x) => x.classList.toggle("active", x === b));
  $$("[data-pane]").forEach((p) => (p.hidden = p.dataset.pane !== b.dataset.tab));
}));

$("#referenceForm").onsubmit = async (e) => {
  e.preventDefault();
  const tab = $(".tabs .active").dataset.tab;
  const f = e.target, fd = new FormData();
  if (tab === "url") fd.append("url", f.url.value);
  if (tab === "file") { if (!f.file.files[0]) return alert("Pilih file"); fd.append("file", f.file.files[0]); }
  if (tab === "text") { fd.append("text", f.text.value); fd.append("title", f.title.value); }
  await api(`/api/projects/${current.id}/reference`, { method: "POST", body: fd });
  $("#refForm").hidden = true;
  refresh();
};
$("#changeRef").onclick = () => { $("#refForm").hidden = false; $("#refView").hidden = true; };
$("#reanalyze").onclick = async () => { await api(`/api/projects/${current.id}/analyze`, { method: "POST" }); refresh(); };

// ------------------------------------------------------------- generate & render
$("#genForm").onsubmit = async (e) => {
  e.preventDefault();
  const f = e.target;
  await api(`/api/projects/${current.id}/generate`, {
    method: "POST",
    json: { count: +f.count.value, language: f.language.value, seconds: +f.seconds.value,
            variation: f.variation.value, extra: f.extra.value },
  });
  refresh();
};

$("#renderAll").onclick = async () => {
  const r = await api(`/api/projects/${current.id}/render-all`, { method: "POST", body: renderForm() });
  if (!r.queued) alert("Semua naskah sudah dirender. Klik 'Render video' di naskah tertentu untuk render ulang.");
  refresh();
};

$("#musicFile").onchange = async (e) => {
  const fd = new FormData();
  fd.append("file", e.target.files[0]);
  await api(`/api/projects/${current.id}/music`, { method: "POST", body: fd });
  e.target.value = "";
  refresh();
};
$("#delMusic").onclick = async () => { await api(`/api/projects/${current.id}/music`, { method: "DELETE" }); refresh(); };

// pengaturan render diingat di browser
const opts = $("#renderOpts");
opts.addEventListener("change", () => localStorage.renderOpts = JSON.stringify(Object.fromEntries(new FormData(opts))));

// ------------------------------------------------------------- init
(async function init() {
  META = await api("/api/meta");
  $("#voiceSel").innerHTML = Object.entries(META.voices).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
  $("#subSel").innerHTML = META.sub_styles.map((s) => `<option>${s}</option>`).join("");
  try {
    const saved = JSON.parse(localStorage.renderOpts || "{}");
    for (const [k, v] of Object.entries(saved)) if (opts.elements[k]) opts.elements[k].value = v;
  } catch {}
  $("#metaInfo").innerHTML = `Model: ${esc(META.model)}<br>` +
    (META.has_api_key ? "✓ API key Claude terpasang" : "⚠ ANTHROPIC_API_KEY belum diisi di .env");
  $("#pexelsHint").textContent = META.has_pexels
    ? "Visual latar diambil otomatis dari stok video Pexels sesuai kata kunci tiap adegan."
    : "Tips: isi PEXELS_API_KEY (gratis) di .env agar latar memakai stok video sungguhan. Sekarang latar memakai gradasi warna; kamu juga bisa unggah gambar/video sendiri per adegan.";
  await loadProjects();
  if (location.hash.length > 1) openProject(location.hash.slice(1)).catch(() => {});
})();

window.addEventListener("hashchange", () => {
  const id = location.hash.slice(1);
  if (id && id !== current?.id) openProject(id).catch(() => {});
});
