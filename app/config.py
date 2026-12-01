import json, os, re, time, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
DATA = ROOT / "data"
PROJECTS = DATA / "projects"
CACHE = DATA / "cache"
SETTINGS_FILE = DATA / "settings.json"
for p in (DATA, PROJECTS, CACHE):
    p.mkdir(parents=True, exist_ok=True)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

DEFAULT_SETTINGS = {
    "llm": {
        "provider": "ollama",          # ollama | openai | anthropic
        "ollama_url": "http://127.0.0.1:11434",
        "ollama_model": "qwen3.5:4b",
        "openai_base": "https://openrouter.ai/api/v1",
        "openai_model": "google/gemini-2.5-flash",
        "openai_key": "",
        "anthropic_model": "claude-sonnet-4-5",
        "anthropic_key": "",
    },
    "whisper_model": "medium",
    "cpu_threads": 2,
    "creators": [
        {"name": "Gerald Vincent", "platform": "youtube", "handle": "@geraldvincentt"},
        {"name": "Nessie Judge", "platform": "youtube", "handle": "@NessieJudge"},
        {"name": "Sepulang Sekolah", "platform": "youtube", "handle": "@sepulangsekolah"},
        {"name": "Kamar JERI", "platform": "youtube", "handle": "@KamarJERI_Official"},
        {"name": "Gerald Vincent (TikTok)", "platform": "tiktok", "handle": "@geraldvincentt"},
    ],
    "cookies_browser": "",   # e.g. "chrome" / "edge" / "firefox" for IG/FB/TikTok downloads needing login
}


def load_settings():
    s = json.loads(json.dumps(DEFAULT_SETTINGS))
    if SETTINGS_FILE.exists():
        try:
            user = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            for k, v in user.items():
                if isinstance(v, dict) and isinstance(s.get(k), dict):
                    s[k].update(v)
                else:
                    s[k] = v
        except Exception:
            pass
    return s


def save_settings(s):
    SETTINGS_FILE.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")


def new_id(prefix=""):
    return prefix + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]


def slug(s, n=40):
    s = re.sub(r"[^\w\s-]", "", s or "").strip().lower()
    return re.sub(r"[\s_-]+", "-", s)[:n] or "x"


def project_dir(pid):
    d = PROJECTS / pid
    if not d.resolve().is_relative_to(PROJECTS.resolve()):
        raise ValueError("bad id")
    return d


def load_project(pid):
    return json.loads((project_dir(pid) / "project.json").read_text(encoding="utf-8"))


def save_project(p):
    d = project_dir(p["id"])
    d.mkdir(parents=True, exist_ok=True)
    for sub in ("assets", "recordings", "work", "output"):
        (d / sub).mkdir(exist_ok=True)
    p["updated"] = time.time()
    tmp = d / "project.json.tmp"
    tmp.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, d / "project.json")
    return p


def list_projects():
    out = []
    for d in PROJECTS.iterdir():
        f = d / "project.json"
        if f.exists():
            try:
                p = json.loads(f.read_text(encoding="utf-8"))
                out.append({k: p.get(k) for k in ("id", "title", "format", "aspect", "style", "created", "updated")} |
                           {"n_rec": len(p.get("recordings", [])), "n_out": len(p.get("renders", []))})
            except Exception:
                pass
    return sorted(out, key=lambda x: -(x.get("updated") or 0))
