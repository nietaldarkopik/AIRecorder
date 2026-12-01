"""AI Recorder — FastAPI backend."""
import json, queue, shutil, threading, time, traceback, uuid
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from .config import (APP, DATA, PROJECTS, load_settings, save_settings, new_id, project_dir, load_project, save_project, list_projects)
from . import sources, assets as A, llm
from .editor import pipeline, styles

app = FastAPI(title="AI Recorder")
IDEAS_FILE = DATA / "ideas.json"


# ------------------------------------------------------------------ jobs
JOBS = {}
HEAVY = queue.Queue()


class Job:
    def __init__(self, kind, pid=None, title=""):
        self.id = uuid.uuid4().hex[:10]
        self.kind, self.pid, self.title = kind, pid, title
        self.status, self.progress, self.msg = "queued", 0.0, "Menunggu antrean"
        self.result, self.error, self.created = None, None, time.time()
        self.cancel = False
        JOBS[self.id] = self

    def set(self, p, m):
        self.progress, self.msg = float(p), m

    def dict(self):
        return {k: getattr(self, k) for k in ("id", "kind", "pid", "title", "status", "progress", "msg", "result", "error", "created")}


def _run(job, fn):
    job.status = "running"; job.msg = "Mulai"
    try:
        job.result = fn(job)
        job.status, job.progress, job.msg = "done", 1.0, "Selesai"
    except Exception as e:
        traceback.print_exc()
        job.status, job.error, job.msg = "error", str(e)[:1500], "Gagal"


def heavy_worker():
    while True:
        job, fn = HEAVY.get()
        if job.cancel:
            job.status = "error"; job.error = "Dibatalkan"; continue
        _run(job, fn)


threading.Thread(target=heavy_worker, daemon=True).start()


def submit(kind, fn, pid=None, title="", heavy=False):
    job = Job(kind, pid, title)
    if heavy:
        HEAVY.put((job, fn))
        job.msg = f"Antre (posisi {HEAVY.qsize()})"
    else:
        threading.Thread(target=_run, args=(job, fn), daemon=True).start()
    return {"job": job.id}


def llm_heavy():
    return load_settings()["llm"]["provider"] == "ollama"  # local LLM is CPU heavy -> serialize with renders


@app.get("/api/jobs")
def jobs(pid: str = ""):
    js = [j.dict() for j in JOBS.values() if not pid or j.pid == pid]
    return sorted(js, key=lambda j: -j["created"])[:50]


@app.get("/api/jobs/{jid}")
def job(jid: str):
    if jid not in JOBS:
        raise HTTPException(404)
    return JOBS[jid].dict()


@app.post("/api/jobs/{jid}/cancel")
def job_cancel(jid: str):
    JOBS[jid].cancel = True
    return {"ok": True}


# ------------------------------------------------------------------ settings / styles
@app.get("/api/settings")
def get_settings():
    s = load_settings()
    s["llm"] = dict(s["llm"])
    for k in ("openai_key", "anthropic_key"):
        s["llm"][k + "_set"] = bool(s["llm"].get(k))
        s["llm"][k] = ""
    return s


@app.post("/api/settings")
async def set_settings(req: Request):
    body = await req.json()
    s = load_settings()
    for k, v in body.items():
        if k == "llm":
            for kk, vv in v.items():
                if kk.endswith("_set"):
                    continue
                if kk in ("openai_key", "anthropic_key") and not vv:
                    continue  # keep existing secret
                s["llm"][kk] = vv
        else:
            s[k] = v
    save_settings(s)
    return get_settings()


@app.post("/api/llm/test")
def llm_test():
    t = time.time()
    out = llm.chat('Balas JSON: {"ok": true, "pesan": "sapaan singkat bahasa Indonesia"}', max_tokens=200)
    return {"reply": out[:300], "sec": round(time.time() - t, 1)}


@app.get("/api/styles")
def get_styles():
    return styles.public()


# ------------------------------------------------------------------ trends
@app.get("/api/sources")
def get_sources():
    return [{"id": k, "label": v[0]} for k, v in sources.SOURCES.items()] + [{"id": "creators", "label": "Kreator diikuti"}]


@app.get("/api/trends")
def trends(source: str, q: str = ""):
    try:
        if source == "creators":
            items, errs = sources.creators_all()
            return {"items": items, "errors": errs}
        return {"items": sources.SOURCES[source][1](q), "errors": []}
    except Exception as e:
        return {"items": [], "errors": [str(e)[:300]]}


@app.get("/api/creator")
def creator(platform: str, handle: str, name: str = ""):
    try:
        return {"items": sources.creator_feed({"platform": platform, "handle": handle, "name": name or handle}, 24), "errors": []}
    except Exception as e:
        return {"items": [], "errors": [str(e)[:300]]}


# ------------------------------------------------------------------ ideas
def _ideas():
    return json.loads(IDEAS_FILE.read_text(encoding="utf-8")) if IDEAS_FILE.exists() else []


def _save_ideas(lst):
    IDEAS_FILE.write_text(json.dumps(lst[:300], ensure_ascii=False, indent=1), encoding="utf-8")


def _store_ideas(data, items):
    ideas = data.get("ideas") if isinstance(data, dict) else data
    out = []
    for i in ideas or []:
        i["id"] = new_id("idea-"); i["created"] = time.time(); i["from"] = [x.get("title") for x in items][:8]
        out.append(i)
    _save_ideas(out + _ideas())
    return out


@app.get("/api/ideas")
def ideas_list():
    return _ideas()


@app.delete("/api/ideas/{iid}")
def idea_del(iid: str):
    _save_ideas([i for i in _ideas() if i["id"] != iid])
    return {"ok": True}


@app.post("/api/ideas/generate")
async def ideas_generate(req: Request):
    b = await req.json()
    items, n, extra = b.get("items") or [], int(b.get("n") or 6), b.get("extra") or ""

    def refs():
        try:
            r, _ = sources.creators_all()
            return r
        except Exception:
            return []
    if b.get("mode") == "prompt":
        return {"prompt": llm.SYSTEM + "\n\n" + llm.ideas_prompt(items, refs(), n, extra)}

    def fn(job):
        job.set(0.1, "Mengambil referensi kreator")
        prompt = llm.ideas_prompt(items, refs(), n, extra)
        job.set(0.3, "AI sedang membuat ide…")
        return _store_ideas(llm.parse_json(llm.chat(prompt)), items)
    return submit("ideas", fn, title="Buat ide", heavy=llm_heavy())


@app.post("/api/ideas/import")
async def ideas_import(req: Request):
    b = await req.json()
    return _store_ideas(llm.parse_json(b["text"]), b.get("items") or [])


# ------------------------------------------------------------------ projects
@app.get("/api/projects")
def projects():
    return list_projects()


@app.post("/api/projects")
async def project_new(req: Request):
    b = await req.json()
    idea = b.get("idea") or {}
    fmt = b.get("format") or idea.get("format") or "short"
    p = {"id": new_id("p-"), "title": b.get("title") or idea.get("title") or "Proyek baru", "format": fmt,
         "aspect": "9:16" if fmt == "short" else "16:9", "style": (idea.get("style") or "pop").split("|")[0].strip() if (idea.get("style") or "pop").split("|")[0].strip() in styles.STYLES else "pop",
         "idea": idea, "script": {"title": b.get("title") or idea.get("title") or "", "hook_title": "", "sections": []},
         "assets": [], "recordings": [], "renders": [], "created": time.time()}
    save_project(p)
    return p


@app.get("/api/projects/{pid}")
def project_get(pid: str):
    return load_project(pid)


@app.put("/api/projects/{pid}")
async def project_put(pid: str, req: Request):
    b = await req.json()
    p = load_project(pid)
    for k in ("title", "format", "aspect", "style", "script", "render_opts", "idea"):
        if k in b:
            p[k] = b[k]
    if "script" in b:
        p["script"] = llm.normalize_script(p["script"])
    return save_project(p)


@app.delete("/api/projects/{pid}")
def project_del(pid: str):
    d = project_dir(pid)
    trash = DATA / "trash"; trash.mkdir(exist_ok=True)
    shutil.move(str(d), str(trash / f"{pid}-{int(time.time())}"))
    return {"ok": True}


# ---- script
@app.post("/api/projects/{pid}/script/generate")
async def script_generate(pid: str, req: Request):
    b = await req.json()
    p = load_project(pid)
    fmt = b.get("format") or p.get("format", "short")
    style = b.get("style") or p.get("style", "pop")
    idea = p.get("idea") or {"title": p["title"]}
    if b.get("topic"):
        idea = dict(idea, title=b["topic"] if not idea.get("title") else idea["title"], topic=b["topic"])
    extra = b.get("extra") or ""

    def gather(job):
        job.set(0.1, "Riset berita & artikel")
        topic = idea.get("topic") or idea.get("title")
        return sources.research(topic, idea.get("source_urls") or [])

    if b.get("mode") == "prompt":
        def fnp(job):
            r = gather(job)
            return {"prompt": llm.SYSTEM + "\n\n" + llm.script_prompt(idea, r, fmt, style, extra), "urls": r["urls"]}
        return submit("prompt", fnp, pid, "Siapkan prompt narasi")

    def fn(job):
        r = gather(job)
        job.set(0.35, "AI menulis narasi…")
        s = llm.normalize_script(llm.parse_json(llm.chat(llm.script_prompt(idea, r, fmt, style, extra), max_tokens=12000 if fmt == "long" else 5000)))
        s.setdefault("sources", r["urls"])
        p2 = load_project(pid)
        p2["script"], p2["format"] = s, fmt
        p2["aspect"] = "9:16" if fmt == "short" else "16:9"
        if p2["title"] in ("Proyek baru", ""):
            p2["title"] = s["title"]
        save_project(p2)
        return {"ok": True}
    return submit("script", fn, pid, "Tulis narasi", heavy=llm_heavy())


@app.post("/api/projects/{pid}/script/import")
async def script_import(pid: str, req: Request):
    b = await req.json()
    p = load_project(pid)
    if b.get("kind") == "text":
        p["script"] = llm.text_to_script(b["text"], p.get("script"))
    else:
        p["script"] = llm.normalize_script(llm.parse_json(b["text"]))
    return save_project(p)


@app.get("/api/projects/{pid}/script/text")
def script_text(pid: str):
    return {"text": llm.script_to_text(load_project(pid).get("script") or {})}


# ---- assets
@app.get("/api/search/images")
def s_images(q: str):
    try:
        return A.search_images(q)
    except Exception as e:
        raise HTTPException(502, str(e))


@app.get("/api/search/videos")
def s_videos(q: str):
    return A.search_videos(q)


def _add_asset(pid, a, line_id=None):
    A.make_thumb(pid, a)
    p = load_project(pid)
    p["assets"].append(a)
    if line_id:
        for sec in p["script"].get("sections", []):
            for ln in sec["lines"]:
                if ln["id"] == line_id:
                    ln["asset"] = a["id"]
    save_project(p)
    return a


@app.post("/api/projects/{pid}/assets/url")
async def asset_url(pid: str, req: Request):
    b = await req.json()
    url, kind = b["url"], b.get("kind") or "auto"
    if kind == "auto":
        kind = "image" if any(url.lower().split("?")[0].endswith(e) for e in A.IMG_EXT) or "images" in url and "youtube" not in url else "video"
    if kind == "image":
        try:
            return _add_asset(pid, A.download_image(pid, url, b.get("title", "")), b.get("line"))
        except Exception as e:
            if not b.get("fallback_video"):
                raise HTTPException(400, f"Gagal unduh gambar: {e}")

    def fn(job):
        job.set(0.2, "Mengunduh media (yt-dlp)")
        a = A.download_media(pid, url, b.get("title", ""), b.get("start"), b.get("end"), kind == "audio")
        return _add_asset(pid, a, b.get("line"))
    return submit("download", fn, pid, "Unduh " + url[:60])


@app.post("/api/projects/{pid}/assets/upload")
async def asset_upload(pid: str, file: UploadFile = File(...)):
    a = A.save_upload(pid, file.filename, await file.read())
    return _add_asset(pid, a)


@app.delete("/api/projects/{pid}/assets/{aid}")
def asset_del(pid: str, aid: str):
    p = load_project(pid)
    for a in p["assets"]:
        if a["id"] == aid:
            for f in (project_dir(pid) / "assets").glob(aid + "*"):
                f.unlink(missing_ok=True)
    p["assets"] = [a for a in p["assets"] if a["id"] != aid]
    for sec in p["script"].get("sections", []):
        for ln in sec["lines"]:
            if ln.get("asset") == aid:
                ln["asset"] = ""
    return save_project(p)


@app.post("/api/projects/{pid}/assets/auto")
def assets_auto(pid: str):
    def fn(job):
        p = load_project(pid)
        todo = [ln for sec in p["script"].get("sections", []) for ln in sec["lines"] if ln.get("broll") and not ln.get("asset")]
        done = 0
        for i, ln in enumerate(todo):
            job.set(i / max(1, len(todo)), f"Cari gambar: {ln['broll']}")
            try:
                res = A.search_images(ln["broll"], 8)
            except Exception:
                continue
            for r in res:
                if (r.get("w") or 1000) < 500:
                    continue
                try:
                    _add_asset(pid, A.download_image(pid, r["image"], ln["broll"]), ln["id"]); done += 1
                    break
                except Exception:
                    continue
        return {"added": done, "lines": len(todo)}
    return submit("auto-assets", fn, pid, "Isi aset otomatis")


# ---- recordings
@app.post("/api/projects/{pid}/recordings")
async def rec_upload(pid: str, req: Request, name: str = "", ext: str = "webm"):
    p = load_project(pid)
    ext = "".join(c for c in ext if c.isalnum())[:5] or "webm"
    fn = f"rekaman-{len(p['recordings']) + 1}-{time.strftime('%H%M%S')}.{ext}"
    dst = project_dir(pid) / "recordings" / fn
    with open(dst, "wb") as f:
        async for chunk in req.stream():
            f.write(chunk)
    p = load_project(pid)
    p["recordings"].append({"file": fn, "created": time.time(), "name": name or fn, "size": dst.stat().st_size})
    save_project(p)
    return {"file": fn}


@app.delete("/api/projects/{pid}/recordings/{fn}")
def rec_del(pid: str, fn: str):
    p = load_project(pid)
    p["recordings"] = [r for r in p["recordings"] if r["file"] != fn]
    (project_dir(pid) / "recordings" / fn).unlink(missing_ok=True)
    shutil.rmtree(project_dir(pid) / "work" / Path(fn).stem, ignore_errors=True)
    return save_project(p)


@app.delete("/api/projects/{pid}/renders/{fn}")
def render_del(pid: str, fn: str):
    p = load_project(pid)
    p["renders"] = [r for r in p.get("renders", []) if r["file"] != fn]
    (project_dir(pid) / "output" / fn).unlink(missing_ok=True)
    return save_project(p)


# ---- build
def _opts(b):
    o = {"captions": True, "sfx": True, "cut_unscripted": True, "hook_title": True, "max_pause": 0.45, "music": "", "music_vol": 0.18}
    o.update(b.get("opts") or {})
    return o


@app.post("/api/projects/{pid}/preview")
async def preview(pid: str, req: Request):
    b = await req.json()
    def fn(job):
        return pipeline.preview(pid, b["rec"], b.get("style", "pop"), b.get("aspect", "16:9"), _opts(b), b.get("times"), job.set)
    return submit("preview", fn, pid, "Preview " + b.get("style", ""), heavy=True)


@app.post("/api/projects/{pid}/build")
async def build(pid: str, req: Request):
    b = await req.json()
    p = load_project(pid)
    p["render_opts"] = {"style": b.get("style"), "aspect": b.get("aspect"), "opts": _opts(b), "rec": b["rec"]}
    save_project(p)
    def fn(job):
        return pipeline.build(pid, b["rec"], b.get("style", "pop"), b.get("aspect", "16:9"), _opts(b), job.set, lambda: job.cancel)
    return submit("build", fn, pid, f"Render {b.get('style')} {b.get('aspect')}", heavy=True)


# ------------------------------------------------------------------ static
app.mount("/media", StaticFiles(directory=str(PROJECTS)), name="media")
app.mount("/", StaticFiles(directory=str(APP / "static"), html=True), name="static")
