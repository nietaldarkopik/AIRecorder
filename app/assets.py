"""Asset search + download (images, video clips) into a project's assets folder."""
import json, mimetypes, re, subprocess, time
from pathlib import Path
import httpx
from .config import UA, load_settings, new_id, project_dir

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif"}
VID_EXT = {".mp4", ".webm", ".mov", ".mkv", ".m4v"}
AUD_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}


def kind_of(path):
    e = Path(path).suffix.lower()
    return "image" if e in IMG_EXT else "video" if e in VID_EXT else "audio" if e in AUD_EXT else "other"


def search_images(q, n=24):
    from ddgs import DDGS
    res = DDGS().images(q, region="id-id", safesearch="moderate", max_results=n)
    return [{"title": r.get("title", ""), "image": r.get("image"), "thumb": r.get("thumbnail"), "w": r.get("width"),
             "h": r.get("height"), "source": r.get("source") or r.get("url"), "page": r.get("url")} for r in res]


def search_videos(q, n=12):
    out = []
    try:
        r = subprocess.run(["yt-dlp", "--flat-playlist", "-J", "--no-warnings", f"ytsearch{n}:{q}"], capture_output=True, text=True, encoding="utf-8", timeout=90)
        for e in json.loads(r.stdout).get("entries") or []:
            out.append({"title": e.get("title"), "url": f"https://www.youtube.com/watch?v={e['id']}", "thumb": f"https://i.ytimg.com/vi/{e['id']}/mqdefault.jpg",
                        "duration": e.get("duration"), "channel": e.get("channel")})
    except Exception:
        pass
    return out


def _to_jpg(src: Path) -> Path:
    """normalize webp/avif/gif -> jpg/png readable by PIL+cv2"""
    try:
        from PIL import Image
        im = Image.open(src)
        im.load()
        has_a = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
        dst = src.with_suffix(".png" if has_a else ".jpg")
        if dst == src and src.suffix.lower() in (".jpg", ".png"):
            return src
        (im.convert("RGBA") if has_a else im.convert("RGB")).save(dst, quality=92)
        if dst != src:
            src.unlink(missing_ok=True)
        return dst
    except Exception:
        return src


def download_image(pid, url, title=""):
    d = project_dir(pid) / "assets"
    r = httpx.get(url, headers={"User-Agent": UA, "Referer": url}, timeout=30, follow_redirects=True)
    r.raise_for_status()
    ct = r.headers.get("content-type", "").split(";")[0]
    if not ct.startswith("image"):
        # maybe an article page -> og:image
        m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', r.text) or \
            re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', r.text)
        if not m:
            raise RuntimeError("URL bukan gambar dan tidak ada og:image")
        return download_image(pid, m.group(1), title or "og-image")
    ext = mimetypes.guess_extension(ct) or ".jpg"
    ext = ".jpg" if ext in (".jpe", ".jfif") else ext
    f = d / (new_id("img-") + ext)
    f.write_bytes(r.content)
    f = _to_jpg(f)
    return {"id": f.stem, "file": f.name, "type": "image", "title": title or url.split("/")[-1][:60], "source_url": url, "added": time.time()}


def download_media(pid, url, title="", start=None, end=None, audio_only=False):
    """yt-dlp: YouTube / TikTok / IG / X / FB / direct links. Optional section start/end (seconds)."""
    d = project_dir(pid) / "assets"
    stem = new_id("aud-" if audio_only else "vid-")
    cmd = ["yt-dlp", "--no-playlist", "--no-warnings", "-o", str(d / (stem + ".%(ext)s")), "--print", "after_move:filepath", "--print", "title"]
    if audio_only:
        cmd += ["-x", "--audio-format", "mp3"]
    else:
        cmd += ["-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/bv*[height<=1080]+ba/b", "--merge-output-format", "mp4", "--remux-video", "mp4"]
    if start is not None or end is not None:
        cmd += ["--download-sections", f"*{start or 0}-{end or 'inf'}", "--force-keyframes-at-cuts"]
    ck = load_settings().get("cookies_browser")
    if ck and any(k in url for k in ("instagram.com", "facebook.com", "fb.watch", "tiktok.com", "x.com", "twitter.com")):
        cmd += ["--cookies-from-browser", ck]
    cmd.append(url)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=900)
    lines = [l for l in r.stdout.splitlines() if l.strip()]
    if r.returncode != 0 or not lines:
        err = (r.stderr or "").strip().splitlines()
        raise RuntimeError(err[-1][:400] if err else "download gagal")
    path = Path([l for l in lines if l.strip().startswith(str(d)[:3]) or Path(l).exists()][-1].strip())
    vtitle = next((l for l in lines if not Path(l).exists()), "")
    return {"id": path.stem, "file": path.name, "type": kind_of(path), "title": title or vtitle[:80], "source_url": url, "added": time.time()}


def save_upload(pid, filename, data: bytes):
    d = project_dir(pid) / "assets"
    ext = Path(filename).suffix.lower() or ".bin"
    k = kind_of(filename)
    f = d / (new_id({"image": "img-", "video": "vid-", "audio": "aud-"}.get(k, "file-")) + ext)
    f.write_bytes(data)
    if k == "image":
        f = _to_jpg(f)
    return {"id": f.stem, "file": f.name, "type": k, "title": Path(filename).stem[:80], "source_url": "upload", "added": time.time()}


def make_thumb(pid, asset):
    d = project_dir(pid) / "assets"
    src = d / asset["file"]
    th = d / (asset["id"] + ".thumb.jpg")
    if th.exists():
        return th
    try:
        if asset["type"] == "video":
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1", "-i", str(src), "-frames:v", "1", "-vf", "scale=320:-2", str(th)], timeout=60)
        elif asset["type"] == "image":
            from PIL import Image
            im = Image.open(src).convert("RGB"); im.thumbnail((320, 320)); im.save(th, quality=85)
    except Exception:
        pass
    return th
