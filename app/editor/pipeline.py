"""High-level edit jobs used by the server."""
import json, time
from pathlib import Path
from ..config import load_project, save_project, project_dir, load_settings, slug
from . import analyze
from .render import Renderer


def work_dir(pid, rec_file):
    return project_dir(pid) / "work" / Path(rec_file).stem


def prepare(pid, rec_file, progress=lambda p, m: None):
    s = load_settings()
    pdir = project_dir(pid)
    work = work_dir(pid, rec_file)
    meta = analyze.ingest(pdir / "recordings" / rec_file, work, s.get("cpu_threads", 2), progress)
    words = analyze.transcribe(work, s.get("whisper_model", "medium"), s.get("cpu_threads", 2), progress)
    return work, meta, words


def plan_for(pid, rec_file, opts, words=None, meta=None):
    p = load_project(pid)
    work = work_dir(pid, rec_file)
    meta = meta or json.loads((work / "meta.json").read_text())
    words = words if words is not None else json.loads((work / "transcript.json").read_text(encoding="utf-8"))
    sil = analyze.silences(work)
    plan = analyze.build_plan(p.get("script") or {}, words, sil, meta["dur"], opts)
    (work / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return p, plan, meta


def build(pid, rec_file, style, aspect, opts, progress=lambda p, m: None, stop=lambda: False):
    work, meta, words = prepare(pid, rec_file, lambda p, m: progress(p * 0.6, m) if p < 1 else None)
    progress(0.6, "Menyusun potongan & timing")
    p, plan, meta = plan_for(pid, rec_file, opts, words, meta)
    r = Renderer(project_dir(pid), plan, meta, style, aspect, opts, p.get("assets"), (p.get("script") or {}).get("hook_title", "") if opts.get("hook_title", True) else "")
    name = f"{slug(p.get('title') or 'video', 30)}_{style}_{aspect.replace(':', 'x')}_{time.strftime('%H%M%S')}.mp4"
    out = project_dir(pid) / "output" / name
    r.render(work, out, lambda q, m: progress(0.62 + 0.38 * q, m), stop)
    p = load_project(pid)
    p.setdefault("renders", []).append({"file": name, "style": style, "aspect": aspect, "rec": rec_file, "dur": plan["dur"],
                                        "created": time.time(), "missing": plan.get("missing", [])})
    save_project(p)
    return {"file": name, "dur": plan["dur"], "missing": plan.get("missing", [])}


def preview(pid, rec_file, style, aspect, opts, times=None, progress=lambda p, m: None):
    work, meta, words = prepare(pid, rec_file, progress)
    p, plan, meta = plan_for(pid, rec_file, opts, words, meta)
    r = Renderer(project_dir(pid), plan, meta, style, aspect, opts, p.get("assets"), (p.get("script") or {}).get("hook_title", ""))
    if not times:
        times = [0.6]
        for e in (r.oev + r.aev)[:7]:
            times.append(min(e["t1"] - 0.05, e["t0"] + 0.9))
        times = sorted(set(round(t, 2) for t in times))[:8]
    out_dir = project_dir(pid) / "work" / "preview"
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in out_dir.glob("*.jpg"):
        f.unlink()
    paths = r.stills(work, times, out_dir, f"{style}_{aspect.replace(':', 'x')}", 0.5)
    return {"images": [f.name for f in paths], "dur": plan["dur"], "missing": plan.get("missing", []),
            "lines_found": len(plan["lines"]), "segments": len(plan["segments"])}
