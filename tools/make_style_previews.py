"""Generate style gallery previews from the demo project (also a smoke test of the engine)."""
import json, sys
from pathlib import Path
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import project_dir, APP
from app.editor import pipeline
from app.editor.styles import STYLES
from app.editor.render import Renderer

PID, REC = "demo", "rekaman-1.mp4"
out = APP / "static" / "style_previews"
out.mkdir(exist_ok=True)
work, meta, words = pipeline.prepare(PID, REC, lambda p, m: print(f"{p:.2f} {m}", flush=True))
p, plan, meta = pipeline.plan_for(PID, REC, {}, words, meta)
times = [float(x) for x in (sys.argv[1].split(",") if len(sys.argv) > 1 else "0.7,3.2,7.6,12.6,16.5,27.0".split(","))]
styles = sys.argv[2].split(",") if len(sys.argv) > 2 else list(STYLES)
aspects = sys.argv[3].split(",") if len(sys.argv) > 3 else ["16:9", "9:16"]
for st in styles:
    for asp in aspects:
        r = Renderer(project_dir(PID), plan, meta, st, asp, {}, p["assets"], p["script"]["hook_title"])
        tmp = project_dir(PID) / "work" / "gal"; tmp.mkdir(exist_ok=True)
        paths = r.stills(work, times, tmp, f"{st}_{asp.replace(':', 'x')}", 0.5)
        ims = [Image.open(x) for x in paths]
        w, h = ims[0].size
        cols = 3 if asp == "16:9" else 6
        rows = (len(ims) + cols - 1) // cols
        sheet = Image.new("RGB", (w * cols, h * rows))
        for i, im in enumerate(ims):
            sheet.paste(im, ((i % cols) * w, (i // cols) * h))
        sheet.save(out / f"{st}_{asp.replace(':', 'x')}_sheet.jpg", quality=85)
        ims[1 if len(ims) > 1 else 0].save(out / f"{st}_{asp.replace(':', 'x')}.jpg", quality=85)
        print("ok", st, asp, flush=True)
