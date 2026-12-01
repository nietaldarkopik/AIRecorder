"""Style-aware compositor: camera zooms/reframing, asset cutaways, motion-graphic overlays, captions, SFX, music."""
import json, math, re, subprocess, wave
from pathlib import Path
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from .styles import STYLES
from .analyze import FPS, run

cv2.setNumThreads(2)
SR = 48000


# ------------------------------------------------------------------ easing
def clamp(x, a=0.0, b=1.0): return a if x < a else b if x > b else x
def eo(x): x = clamp(x); return 1 - (1 - x) ** 3
def eio(x): x = clamp(x); return 4 * x ** 3 if x < .5 else 1 - (-2 * x + 2) ** 3 / 2
def eback(x, s=1.70158):
    x = clamp(x); c3 = s + 1
    return 1 + c3 * (x - 1) ** 3 + s * (x - 1) ** 2


def bgra(im: Image.Image):
    a = np.asarray(im.convert("RGBA"), dtype=np.float32) / 255.0
    return np.ascontiguousarray(a[..., [2, 1, 0, 3]])


def blit(frame, rgba, x, y, alpha=1.0, scale=1.0):
    if rgba is None or alpha <= 0.004:
        return
    if abs(scale - 1.0) > 0.003:
        h0, w0 = rgba.shape[:2]
        nw, nh = max(1, int(w0 * scale)), max(1, int(h0 * scale))
        rgba = cv2.resize(rgba, (nw, nh), interpolation=cv2.INTER_LINEAR)
        x += (w0 - nw) // 2; y += (h0 - nh) // 2
    H, W = frame.shape[:2]
    h, w = rgba.shape[:2]
    x, y = int(x), int(y)
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x0 >= x1 or y0 >= y1:
        return
    src = rgba[y0 - y:y1 - y, x0 - x:x1 - x]
    a = src[..., 3:4] * alpha
    frame[y0:y1, x0:x1] = frame[y0:y1, x0:x1] * (1 - a) + src[..., :3] * a


# ------------------------------------------------------------------ graphics (PIL, 2x supersampled)
class Gfx:
    def __init__(self, st, vertical):
        self.st, self.v = st, vertical
        self._f = {}
        self.k = 1.18 if vertical else 1.0  # type scale for 9:16

    def F(self, path, size):
        key = (path, int(size))
        if key not in self._f:
            self._f[key] = ImageFont.truetype(path, int(size))
        return self._f[key]

    def wrap(self, txt, font, maxw):
        out, cur = [], ""
        for w in txt.split():
            t = (cur + " " + w).strip()
            if font.getlength(t) <= maxw or not cur:
                cur = t
            else:
                out.append(cur); cur = w
        if cur: out.append(cur)
        return out

    def _shadowed(self, im, pad, hard=False, radius=None):
        """wrap a PIL RGBA panel image with a shadow (soft blur or hard offset)."""
        W, H = im.size
        out = Image.new("RGBA", (W + pad * 2, H + pad * 2), (0, 0, 0, 0))
        a = im.split()[3]
        if hard:
            sh = Image.new("RGBA", im.size, (20, 20, 20, 255)); sh.putalpha(a)
            out.alpha_composite(sh, (pad + 10, pad + 10))
        else:
            sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
            blk = Image.new("RGBA", im.size, (0, 0, 0, 150)); blk.putalpha(a.point(lambda v: v * 150 // 255))
            sh.alpha_composite(blk, (pad + 4, pad + 12))
            out = Image.alpha_composite(out, sh.filter(ImageFilter.GaussianBlur(14)))
        out.alpha_composite(im, (pad, pad))
        return out

    def panel(self, w, h, draw_fn, fill=None, border=None):
        st = self.st; S = 2
        im = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        bw = 4 if st["shadow"] == "hard" else 2
        d.rounded_rectangle((0, 0, w * S - 1, h * S - 1), st["radius"] * S, fill=tuple(fill or st["panel_fill"]),
                            outline=tuple(border or st["panel_border"]) if (border or st["panel_border"])[3] else None, width=bw * S)
        draw_fn(d, S)
        im = im.resize((w, h), Image.LANCZOS)
        return bgra(self._shadowed(im, 28, st["shadow"] == "hard")), 28

    def text(self, txt, size, color, font=None, stroke=0, sc=(0, 0, 0), shadow=12, box=None, tilt=0):
        f = self.F(font or self.st["font_head"], size * self.k)
        l, t, r, b = f.getbbox(txt, stroke_width=stroke)
        pad = 30
        bx = 26 if box else 0
        W, H = r - l + pad * 2 + bx * 2, b - t + pad * 2 + bx
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if box:
            ImageDraw.Draw(im).rectangle((pad - 6, pad - 6 + bx // 4, W - pad + 6, H - pad + 6), fill=tuple(box) + (255,))
        if shadow:
            sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).text((pad + bx - l + 4, pad + bx // 2 - t + 6), txt, font=f, fill=(0, 0, 0, 170), stroke_width=stroke, stroke_fill=(0, 0, 0, 170))
            im = Image.alpha_composite(sh.filter(ImageFilter.GaussianBlur(shadow / 2)), im)
        ImageDraw.Draw(im).text((pad + bx - l, pad + bx // 2 - t), txt, font=f, fill=tuple(color) + (255,), stroke_width=stroke, stroke_fill=tuple(sc) + (255,))
        if tilt:
            im = im.rotate(tilt, resample=Image.BICUBIC, expand=True)
        return bgra(im)

    # -- components
    def chip(self, num, title):
        st = self.st; k = self.k * (1.15 if not self.v else 1.0)
        f2 = self.F(st["font_head"], 38 * k)
        tw = int(f2.getlength(title))
        h = int(84 * k); nb = int(82 * k) if num else 0
        w = (nb + 28 if num else 30) + tw + 36
        def dr(d, S):
            if num:
                d.rounded_rectangle((10 * S, 10 * S, (10 + nb - 18) * S, (h - 10) * S), max(4, st["radius"] - 10) * S, fill=tuple(st["chip_num_bg"]) + (255,))
                d.text(((10 + (nb - 18) / 2) * S, h / 2 * S), num, font=self.F(st["font_head"], 38 * k * S), fill=tuple(st["chip_num_text"]) + (255,), anchor="mm")
            d.text(((nb + 18 if num else 30) * S, h / 2 * S), title, font=self.F(st["font_head"], 38 * k * S), fill=tuple(st["chip_text"]) + (255,), anchor="lm")
        return self.panel(w, h, dr, fill=st["chip_bg"])

    def stat(self, value, label, w):
        st = self.st; k = self.k
        fv = self.F(st["font_head"], 110 * k); fl = self.F(st["font_body"], 34 * k)
        ls = self.wrap(label, fl, w - 70)[:3]
        h = int(60 + 120 * k + len(ls) * 44 * k + 30)
        def dr(d, S):
            d.rectangle((0, 0, 14 * S, h * S), fill=tuple(st["accent"]) + (255,)) if st["shadow"] != "hard" else None
            d.text((w / 2 * S, (40 + 60 * k) * S), value, font=self.F(st["font_head"], 110 * k * S * min(1, (w - 60) / max(1, fv.getlength(value)))),
                   fill=tuple(st["accent"] if st["panel_fill"][0] < 128 else st["accent2"]) + (255,), anchor="mm")
            for i, l in enumerate(ls):
                d.text((w / 2 * S, (60 + 120 * k + i * 44 * k + 18) * S), l, font=self.F(st["font_body"], 34 * k * S), fill=tuple(st["panel_text"]) + (255,), anchor="mm")
        return self.panel(w, h, dr)

    def card(self, title, body, w, head_color=None):
        st = self.st; k = self.k
        ft = self.F(st["font_head"], 44 * k); fb = self.F(st["font_body"], 32 * k)
        tl = self.wrap(title, ft, w - 70)[:3]; bl = self.wrap(body, fb, w - 70)[:5] if body else []
        h = int(40 + len(tl) * 54 * k + (16 + len(bl) * 42 * k if bl else 0) + 34)
        def dr(d, S):
            y = 40
            for l in tl:
                d.text((36 * S, y * S), l, font=self.F(st["font_head"], 44 * k * S), fill=tuple(head_color or st["accent"] if st["panel_fill"][0] < 128 else st["panel_text"]) + (255,))
                y += 54 * k
            if bl:
                d.rectangle((36 * S, (y + 4) * S, 110 * S, (y + 9) * S), fill=tuple(st["accent2"]) + (255,))
                y += 20
                for l in bl:
                    d.text((36 * S, y * S), l, font=self.F(st["font_body"], 32 * k * S), fill=tuple(st["panel_text"]) + (230,))
                    y += 42 * k
        return self.panel(w, h, dr)

    def listcard(self, title, items, n, w):
        st = self.st; k = self.k
        fi = self.F(st["font_body"], 34 * k)
        rows = [self.wrap(it, fi, w - 140)[:2] for it in items]
        h = int((96 if title else 30) + sum(len(r) * 44 * k + 30 for r in rows) + 20)
        def dr(d, S):
            y = 30
            if title:
                d.text((36 * S, 52 * S), title, font=self.F(st["font_head"], 36 * k * S), fill=tuple(st["accent"] if st["panel_fill"][0] < 128 else st["accent2"]) + (255,), anchor="lm")
                y = 96
            for i, r in enumerate(rows):
                vis = i < n
                a = 255 if vis else 0
                if vis:
                    cy = y + 22 * k
                    d.ellipse((36 * S, (cy - 18 * k) * S, (36 + 36 * k) * S, (cy + 18 * k) * S), fill=tuple(st["accent"]) + (255,))
                    d.text(((36 + 18 * k) * S, cy * S), str(i + 1), font=self.F(st["font_head"], 26 * k * S), fill=tuple(st["chip_num_text"] if st["accent"] == st["chip_num_bg"] else (15, 15, 15)) + (255,), anchor="mm")
                    for j, l in enumerate(r):
                        d.text(((60 + 36 * k) * S, (y + j * 44 * k + 4) * S), l, font=self.F(st["font_body"], 34 * k * S), fill=tuple(st["panel_text"]) + (a,))
                y += len(r) * 44 * k + 30
        return self.panel(w, h, dr)

    def quote(self, text, who, w):
        st = self.st; k = self.k
        fq = self.F(st["font_body"], 38 * k)
        ql = self.wrap("\u201c" + text + "\u201d", fq, w - 80)[:6]
        h = int(50 + len(ql) * 50 * k + (56 * k if who else 0) + 30)
        def dr(d, S):
            d.rectangle((0, 0, 12 * S, h * S), fill=tuple(st["accent2"]) + (255,))
            y = 44
            for l in ql:
                d.text((44 * S, y * S), l, font=self.F(st["font_body"], 38 * k * S), fill=tuple(st["panel_text"]) + (255,)); y += 50 * k
            if who:
                d.text((44 * S, (y + 12) * S), "— " + who, font=self.F(st["font_head"], 30 * k * S), fill=tuple(st["accent"] if st["panel_fill"][0] < 128 else st["accent2"]) + (255,))
        return self.panel(w, h, dr)

    def breaking(self, title, w):
        st = self.st; k = self.k
        h = int(130 * k)
        fl = self.F(st["font_head"], 34 * k); ft = self.F(st["font_head"], 46 * k)
        title = self.wrap(title, ft, w - 60)[0]
        def dr(d, S):
            d.rectangle((0, 0, int(260 * k) * S, int(50 * k) * S), fill=tuple(st["accent"]) + (255,))
            d.text((int(130 * k) * S, int(25 * k) * S), "BREAKING", font=self.F(st["font_head"], 34 * k * S), fill=(255, 255, 255, 255), anchor="mm")
            d.text((30 * S, int(90 * k) * S), title, font=self.F(st["font_head"], 46 * k * S), fill=tuple(st["panel_text"]) + (255,), anchor="lm")
        return self.panel(w, h, dr, fill=(250, 250, 247, 245), border=(0, 0, 0, 0))

    def caption(self, words, active, maxw, color_idx=0):
        st = self.st
        size = (84 if self.v else 76)
        f = self.F(st["font_cap"], size)
        ws = [re.sub(r"[,.?!;:]+$", "", w) for w in words]
        ws = [w.upper() if st["cap_upper"] else w for w in ws]
        boxm = st["cap_hl_mode"] == "box"
        sp = int(f.getlength(" ")) + (16 if boxm else 0)
        tw = sum(int(f.getlength(x)) for x in ws) + sp * (len(ws) - 1)
        if tw > maxw:
            size = int(size * maxw / tw); f = self.F(st["font_cap"], size); sp = int(f.getlength(" ")) + (16 if boxm else 0)
        widths = [int(f.getlength(x)) for x in ws]
        tw = sum(widths) + sp * (len(ws) - 1)
        stroke = st["cap_stroke"]; pad = 34
        im = Image.new("RGBA", (tw + pad * 2, size + 40 + pad * 2), (0, 0, 0, 0))
        top = pad + 8
        asc = f.getbbox("ÁHgy")[1]
        # active-word box
        if st["cap_hl_mode"] == "box" and 0 <= active < len(ws):
            x = pad + sum(widths[:active]) + sp * active
            cyc = st.get("cap_box_cycle")
            col = cyc[color_idx % len(cyc)] if cyc else st["cap_box"]
            ImageDraw.Draw(im).rounded_rectangle((x - 10, top + asc - 10, x + widths[active] + 10, top + size + 12), 10, fill=tuple(col) + (255,))
        sh = Image.new("RGBA", im.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(sh)
        x = pad
        for w, wd in zip(ws, widths):
            ds.text((x + 3, top + 6), w, font=f, fill=(0, 0, 0, 190), stroke_width=stroke, stroke_fill=(0, 0, 0, 190)); x += wd + sp
        im = Image.alpha_composite(sh.filter(ImageFilter.GaussianBlur(st.get("cap_shadow", 7))), im)
        d = ImageDraw.Draw(im); x = pad
        for i, (w, wd) in enumerate(zip(ws, widths)):
            if i == active:
                col = st["cap_hl"]
                if st["cap_hl_mode"] == "box" and st.get("cap_box_cycle"):
                    col = (20, 20, 20)
            else:
                col = st["cap_color"]
            sw = 0 if (i == active and st["cap_hl_mode"] == "box" and st.get("cap_box_cycle")) else stroke
            d.text((x, top), w, font=f, fill=tuple(col) + (255,), stroke_width=sw, stroke_fill=(0, 0, 0, 255))
            x += wd + sp
        return bgra(im)


# ------------------------------------------------------------------ media helpers
class VideoReader:
    def __init__(self, path, w, h, fit="cover"):
        vf = (f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}" if fit == "cover"
              else f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=decrease,pad=ceil(iw/2)*2:ceil(ih/2)*2")
        self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(path), "-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.w, self.h, self.last = w, h, None
        if fit != "cover":  # discover output size
            r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
            vw, vh = [int(x) for x in r.stdout.strip().split(",")[:2]]
            s = min(w / vw, h / vh)
            self.w, self.h = int(math.ceil(vw * s / 2) * 2), int(math.ceil(vh * s / 2) * 2)
            if abs(vw * s - w) < 1: self.w = w if w % 2 == 0 else self.w
            if abs(vh * s - h) < 1: self.h = h if h % 2 == 0 else self.h

    def next(self):
        n = self.w * self.h * 3
        b = self.p.stdout.read(n)
        if len(b) == n:
            self.last = np.frombuffer(b, np.uint8).reshape(self.h, self.w, 3)
        return self.last

    def close(self):
        try: self.p.kill()
        except Exception: pass


def load_image(path):
    im = Image.open(path).convert("RGB")
    return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


def cover(img, w, h):
    ih, iw = img.shape[:2]
    s = max(w / iw, h / ih)
    r = cv2.resize(img, (max(w, int(iw * s + .5)), max(h, int(ih * s + .5))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    y0 = (r.shape[0] - h) // 2; x0 = (r.shape[1] - w) // 2
    return r[y0:y0 + h, x0:x0 + w]


def contain(img, w, h):
    ih, iw = img.shape[:2]
    s = min(w / iw, h / ih)
    return cv2.resize(img, (max(2, int(iw * s)), max(2, int(ih * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)


def rounded_rgba(img_bgr, radius, border=0, border_col=(255, 255, 255)):
    h, w = img_bgr.shape[:2]
    S = 2
    m = Image.new("L", (w * S, h * S), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * S - 1, h * S - 1), radius * S, fill=255)
    m = np.asarray(m.resize((w, h), Image.LANCZOS), np.float32)[..., None] / 255
    out = np.concatenate([img_bgr.astype(np.float32) / 255, m], 2)
    if border:
        bm = Image.new("L", (w * S, h * S), 0)
        ImageDraw.Draw(bm).rounded_rectangle((0, 0, w * S - 1, h * S - 1), radius * S, outline=255, width=border * S)
        bm = np.asarray(bm.resize((w, h), Image.LANCZOS), np.float32)[..., None] / 255
        out[..., :3] = out[..., :3] * (1 - bm) + np.array(border_col[::-1], np.float32) / 255 * bm
    return out


def shadow_rgba(rgba, pad=30, hard=False):
    h, w = rgba.shape[:2]
    out = np.zeros((h + pad * 2, w + pad * 2, 4), np.float32)
    a = rgba[..., 3]
    if hard:
        out[pad + 12:pad + 12 + h, pad + 12:pad + 12 + w, 3] = a
        out[..., :3] = 20 / 255
    else:
        sa = np.zeros(out.shape[:2], np.float32); sa[pad + 14:pad + 14 + h, pad:pad + w] = a * 0.6
        out[..., 3] = cv2.GaussianBlur(sa, (0, 0), 16)
    base = out
    src = rgba
    al = src[..., 3:4]
    reg = base[pad:pad + h, pad:pad + w]
    reg[..., :3] = reg[..., :3] * (1 - al) + src[..., :3] * al
    reg[..., 3:4] = reg[..., 3:4] * (1 - al) + al
    return base


# ------------------------------------------------------------------ SFX
def synth(kind, st):
    rng = np.random.default_rng(7)
    if kind == "whoosh":
        n = int(.45 * SR); x = rng.standard_normal(n)
        X = np.fft.rfft(x); fq = np.fft.rfftfreq(n, 1 / SR)
        X *= np.exp(-((np.log(fq + 1) - np.log(1500)) ** 2) / 1.2); x = np.fft.irfft(X, n)
        tt = np.linspace(0, 1, n); env = np.sin(np.pi * tt ** 0.7) ** 2
        x = x / np.abs(x).max() * env * 0.16
        return np.stack([x * (1 - tt * .6), x * (.4 + tt * .6)], 1)
    if kind == "pop":
        n = int(.09 * SR); tt = np.arange(n) / SR
        f = 900 * np.exp(-tt * 25) + 250; x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 45) * 0.2
        return np.stack([x, x], 1)
    if kind == "ding":
        n = int(.5 * SR); tt = np.arange(n) / SR
        x = (np.sin(2 * np.pi * 1318 * tt) + .5 * np.sin(2 * np.pi * 1976 * tt)) * np.exp(-tt * 9) * 0.06
        return np.stack([x, x], 1)
    if kind == "boom":
        n = int(.8 * SR); tt = np.arange(n) / SR
        hz = st.get("boom_hz", 110)
        f = hz * np.exp(-tt * 6) + hz * .4
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 5) * 0.32 + rng.standard_normal(n) * np.exp(-tt * 60) * 0.04
        return np.stack([x, x], 1)
    return np.zeros((1, 2))


def read_wav(path):
    with wave.open(str(path)) as wf:
        a = np.frombuffer(wf.readframes(wf.getnframes()), np.int16).astype(np.float32) / 32768
        return a.reshape(-1, wf.getnchannels())


def write_wav(path, a):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes())


_qsv_ok = None
def qsv_ok():
    global _qsv_ok
    if _qsv_ok is None:
        r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2", "-vf", "format=nv12", "-c:v", "h264_qsv", "-f", "null", "-"], capture_output=True)
        _qsv_ok = r.returncode == 0
    return _qsv_ok


# ------------------------------------------------------------------ renderer
class Renderer:
    def __init__(self, pdir: Path, plan, meta, style="pop", aspect="16:9", opts=None, assets=None, hook_title=""):
        self.pdir, self.plan, self.meta = pdir, plan, meta
        self.opts = opts or {}
        self.st = dict(STYLES.get(style, STYLES["pop"]))
        self.v = aspect == "9:16"
        self.OW, self.OH = (1080, 1920) if self.v else (1920, 1080)
        self.SW, self.SH = meta["w"], meta["h"]
        self.face = meta["face"]
        self.g = Gfx(self.st, self.v)
        self.assets = {a["id"]: a for a in (assets or [])}
        self.hook_title = hook_title
        self.dur = plan["dur"]
        self.nfr = int(round(self.dur * FPS))
        self.segs, self.offs = plan["segments"], plan["offsets"]
        self._cache = {}
        self.sfx = []
        self._build_grade()
        self._build_vignette()
        self._build_events()
        self._build_captions()
        self._build_zoom()

    # ---------- time mapping
    def o2s(self, t):
        for (s, e), o in zip(self.segs, self.offs):
            if t < o + (e - s):
                return s + (t - o)
        return self.segs[-1][1]

    def seg_idx(self, t):
        for i, ((s, e), o) in enumerate(zip(self.segs, self.offs)):
            if t < o + (e - s):
                return i
        return len(self.segs) - 1

    # ---------- grade
    def _build_grade(self):
        g = self.st["grade"]
        x = np.arange(256, dtype=np.float32)
        y = ((x / 255 - 0.5) * g["contrast"] + 0.5) * 255 + g["lift"]
        tint = g["tint"]  # RGB multipliers
        lut = np.stack([np.clip(y * tint[2], 0, 255), np.clip(y * tint[1], 0, 255), np.clip(y * tint[0], 0, 255)], 1)
        self.lut = lut.astype(np.uint8).reshape(1, 256, 3)
        self.sat = g["sat"]

    def grade(self, img):
        img = cv2.LUT(img, self.lut)
        if abs(self.sat - 1) > 0.01:
            gray = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
            img = cv2.addWeighted(img, self.sat, gray, 1 - self.sat, 0)
        return img

    def _build_vignette(self):
        W, H = self.OW, self.OH
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
        self.vig = (1 - self.st["vignette"] * np.clip(d - 0.5, 0, 1) ** 1.5)[..., None].astype(np.float32)

    # ---------- events
    def _build_events(self):
        st, OW, OH, v = self.st, self.OW, self.OH, self.v
        lines = self.plan["lines"]
        self.PW = 900 if v else 580
        self.PX = (OW - self.PW) // 2 if v else OW - self.PW - 70
        self.PY = int(OH * 0.17) if v else (int(OH * 0.18) if not st["letterbox"] else int(OH * 0.2))
        # assets: merge consecutive lines with same asset
        self.aev = []
        for ln in lines:
            aid = ln.get("asset")
            if not aid or aid not in self.assets:
                continue
            a = self.assets[aid]
            if a["type"] not in ("image", "video"):
                continue
            mode = ln.get("asset_mode") or "auto"
            if mode == "auto":
                has_ov = (ln["overlay"] or {}).get("type", "none") not in ("none", "")
                mode = "split" if v else ("full" if (a["type"] == "video" or has_ov) else "panel")
            if v and mode == "panel":
                mode = "split"
            if self.aev and self.aev[-1]["aid"] == aid and ln["t0"] - self.aev[-1]["t1"] < 0.8:
                self.aev[-1]["t1"] = ln["t1"] + 0.15
                continue
            self.aev.append({"aid": aid, "a": a, "mode": mode, "t0": max(0, ln["t0"] - 0.12), "t1": ln["t1"] + 0.15})
        for e in self.aev:
            if e["t1"] - e["t0"] < 1.5:
                e["t1"] = e["t0"] + 1.5
            self.sfx.append(("whoosh", max(0, e["t0"] - 0.1)))
        # overlays
        self.oev = []
        for ln in lines:
            ov = ln.get("overlay") or {}
            ty = ov.get("type") or "none"
            if ty == "none":
                continue
            if ty == "stamp":
                t0 = ln["emph"][0]["t"] if ln["emph"] else ln["t0"] + 0.25
                self.oev.append({"type": "stamp", "t0": t0, "t1": min(ln["t1"] + 0.1, t0 + 1.6), "ov": ov, "id": ln["id"]})
                self.sfx.append(("boom", t0))
            else:
                t0 = ln["t0"] + 0.1
                t1 = max(ln["t1"] + 0.25, t0 + 2.0)
                self.oev.append({"type": ty, "t0": t0, "t1": t1, "ov": ov, "id": ln["id"]})
                self.sfx.append(("pop", t0))
                if ty == "list":
                    n = max(1, len(ov.get("items") or []))
                    for i in range(1, n):
                        self.sfx.append(("pop", t0 + i * (t1 - t0) * 0.6 / n))
                if ty == "stat":
                    self.sfx.append(("ding", t0 + 0.7))
        # avoid overlapping panel overlays: cut previous at next start
        pan = [e for e in self.oev if e["type"] != "stamp"]
        for a, b in zip(pan, pan[1:]):
            if a["t1"] > b["t0"] - 0.05:
                a["t1"] = b["t0"] - 0.05
        for e in self.oev:  # never let a fading overlay spill into an asset cutaway that starts later
            for a in self.aev:
                if e["t0"] < a["t0"] < e["t1"]:
                    e["t1"] = a["t0"]
        # 9:16: merge panel-overlay intervals into 'top zones' (camera slides down, card sits above the face)
        self.vzones = []
        for e in pan:
            if self.vzones and e["t0"] - self.vzones[-1][1] < 0.9:
                self.vzones[-1][1] = max(self.vzones[-1][1], e["t1"])
            else:
                self.vzones.append([e["t0"], e["t1"]])
        # sections
        self.sev = []
        n = 0
        for s in self.plan["sections"]:
            if s["heading"]:
                n += 1
                self.sev.append({"t0": s["t0"], "t1": s["t1"] + 0.2, "num": f"#{n}" if not st.get("letterbox") else "", "title": s["heading"]})
                self.sfx.append(("whoosh", max(0, s["t0"] - 0.05)))
        self.title_t1 = min(self.plan["lines"][0]["t1"] if lines else 3, 4.0) if self.hook_title else 0
        if self.hook_title:
            self.sfx.append(("whoosh", 0.05))

    def _build_captions(self):
        k = self.st["cap_words"] - (0 if not self.v else 0)
        self.chunks = []
        for ln in self.plan["lines"]:
            cur = []
            for w in ln["cap"]:
                cur.append(w)
                if w["w"][-1:] in ",.?!;:" or len(cur) >= k:
                    self.chunks.append(cur); cur = []
            if cur:
                self.chunks.append(cur)
        out = []
        for i, c in enumerate(self.chunks):
            nxt = self.chunks[i + 1][0]["t0"] if i + 1 < len(self.chunks) else self.dur
            end = nxt if nxt - c[-1]["t1"] < 0.6 else c[-1]["t1"] + 0.3
            out.append({"w": c, "t0": c[0]["t0"], "t1": min(end, nxt), "i": i})
        self.chunks = out

    def _build_zoom(self):
        amt = self.st["zoom_amt"] * (0.7 if self.v else 1.0)
        bases = [1.0, 1.12, 1.05, 1.16]
        sec_starts = {round(s["t0"], 2) for s in self.plan["sections"]}
        self.zseg = []
        k = 0
        for i, ((s, e), o) in enumerate(zip(self.segs, self.offs)):
            if any(abs(o - ss) < 0.5 for ss in sec_starts):
                k = 0
            b = 1 + (bases[k % 4] - 1) * amt
            k += 1
            self.zseg.append(b)
        emph = sorted(e["t"] for ln in self.plan["lines"] for e in ln["emph"])
        # one punch per segment (first emphasis)
        self.punch = {}
        for t in emph:
            si = self.seg_idx(t)
            self.punch.setdefault(si, t)
        self.amt = amt

    def zoom(self, t):
        si = self.seg_idx(t)
        s, e = self.segs[si]; o = self.offs[si]
        z = self.zseg[si] * (1 + 0.035 * self.amt * (t - o) / max(0.5, e - s))
        if si in self.punch and t >= self.punch[si]:
            dt = t - self.punch[si]
            slow = self.st.get("slow_zoom")
            p = eio(dt / 0.9) if slow else eo(dt / 0.13)
            z *= 1 + 0.17 * self.amt * p
        return min(z, 1.5)

    # ---------- camera
    def camera(self, src, R, z, tx=0.5, ty=0.42):
        x, y, w, h = [int(round(q)) for q in R]
        a = w / h
        if self.SW / self.SH > a:
            ch = self.SH; cw = ch * a
        else:
            cw = self.SW; ch = cw / a
        cw /= z; ch /= z
        fx, fy = self.face["x"], self.face["y"]
        x0 = clamp(fx - tx * cw, 0, self.SW - cw); y0 = clamp(fy - ty * ch, 0, self.SH - ch)
        M = np.float32([[w / cw, 0, -x0 * w / cw], [0, h / ch, -y0 * h / ch]])
        return cv2.warpAffine(src, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)

    # ---------- asset layer prep
    def _asset_img(self, e, w, h, kind):
        key = ("aimg", e["aid"], w, h, kind)
        if key in self._cache:
            return self._cache[key]
        img = load_image(self.pdir / "assets" / e["a"]["file"])
        ih, iw = img.shape[:2]
        if kind == "panel":
            c = contain(img, w, h)
            out = shadow_rgba(rounded_rgba(c, max(8, self.st["radius"] - 6), 3 if self.st["shadow"] == "hard" else 2,
                                           (20, 20, 20) if self.st["shadow"] == "hard" else (255, 255, 255)), 30, self.st["shadow"] == "hard")
        else:
            ar, tr = iw / ih, w / h
            if max(ar / tr, tr / ar) < 1.35:
                out = ("cover", cover(img, int(w * 1.1), int(h * 1.1)))
            else:  # contain on blurred bg (screenshot / portrait photo look)
                bg = cv2.GaussianBlur(cover(img, w // 4, h // 4), (0, 0), 6)
                bg = (cv2.resize(bg, (w, h)) * 0.45).astype(np.uint8)
                fg = contain(img, int(w * 0.86), int(h * 0.84))
                fgr = shadow_rgba(rounded_rgba(fg, 18), 30)
                canvas = bg.astype(np.float32) / 255
                blit(canvas, fgr, (w - fgr.shape[1]) // 2, (h - fgr.shape[0]) // 2)
                out = ("cover", cover((canvas * 255).astype(np.uint8), int(w * 1.06), int(h * 1.06)))
        self._cache[key] = out
        return out

    def _asset_frame(self, e, t, w, h, kind):
        """returns BGR uint8 (full/split) or BGRA float (panel)."""
        p = clamp((t - e["t0"]) / max(0.1, e["t1"] - e["t0"]))
        if e["a"]["type"] == "video":
            rk = ("vr", id(e), w, h, kind)
            if rk not in self._cache:
                self._cache[rk] = VideoReader(self.pdir / "assets" / e["a"]["file"], w, h, "contain" if kind == "panel" else "cover")
            fr = self._cache[rk].next()
            if fr is None:
                return None
            if kind == "panel":
                return shadow_rgba(rounded_rgba(fr, max(8, self.st["radius"] - 6), 2), 30, self.st["shadow"] == "hard")
            return fr
        prep = self._asset_img(e, w, h, kind)
        if kind == "panel":
            return prep
        big = prep[1]
        bh, bw = big.shape[:2]
        s = 1.0 + 0.06 * p  # ken burns: crop shrinks -> zoom in
        cw = w / s
        ch = h / s
        x0 = (bw - cw) / 2 + (bw - cw) * 0.3 * (p - 0.5); y0 = (bh - ch) / 2
        M = np.float32([[w / cw, 0, -x0 * w / cw], [0, h / ch, -y0 * h / ch]])
        return cv2.warpAffine(big, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def _close_readers(self, t):
        for k in list(self._cache):
            if k[0] == "vr":
                e = next((x for x in self.aev if id(x) == k[1]), None)
                if e is None or t > e["t1"] + 0.1:
                    self._cache.pop(k).close()

    # ---------- overlay images
    def ov_img(self, e, t):
        ty, ov, g, W = e["type"], e["ov"], self.g, self.PW
        if ty == "stat":
            val = ov.get("value") or ov.get("text") or ""
            p = eo((t - e["t0"]) / 0.7)
            shown = countup(val, p)
            key = ("stat", e["id"], shown)
            if key not in self._cache:
                self._cache[key] = g.stat(shown, ov.get("label") or ov.get("text") or "", W)
            return self._cache[key]
        if ty == "card":
            key = ("card", e["id"])
            if key not in self._cache:
                self._cache[key] = g.card(ov.get("text") or ov.get("value") or "", ov.get("label") or "", W)
            return self._cache[key]
        if ty == "quote":
            key = ("quote", e["id"])
            if key not in self._cache:
                self._cache[key] = g.quote(ov.get("text") or "", ov.get("label") or "", W)
            return self._cache[key]
        if ty == "list":
            items = ov.get("items") or [x for x in [ov.get("text"), ov.get("label")] if x]
            n = len(items)
            span = (e["t1"] - e["t0"]) * 0.6
            vis = 1 + int(clamp((t - e["t0"]) / max(0.1, span)) * (n - 1) + 1e-6) if n else 0
            vis = min(vis, n)
            key = ("list", e["id"], vis)
            if key not in self._cache:
                self._cache[key] = g.listcard(ov.get("text") if ov.get("items") else "", items, vis, W)
            return self._cache[key]
        return None

    # ---------- compose
    def compose(self, t, src):
        st, OW, OH, v = self.st, self.OW, self.OH, self.v
        z = self.zoom(t)
        # active asset event
        ae, ap = None, 0.0
        for e in self.aev:
            if e["t0"] <= t <= e["t1"]:
                ae = e
                ap = min(eo((t - e["t0"]) / 0.3), eo((e["t1"] - t) / 0.25))
                break
        src = self.grade(src)
        # camera layout
        tx = 0.5
        cam_R = (0, 0, OW, OH)
        zp = 0.0  # 9:16 top-zone progress
        if v and not ae:
            for a, b in self.vzones:
                if a - 0.05 <= t <= b + 0.3:
                    zp = min(eio((t - a + 0.05) / 0.35), eio((b + 0.3 - t) / 0.3)); break
        self._zp = zp
        if ae and ae["mode"] == "panel":
            tx = 0.5 - 0.2 * ap
            z = max(z, 1.0 + 0.32 * ap)
        if ae and ae["mode"] == "split":
            top = OH * 0.5 * ap
            cam_R = (0, top, OW, OH - top)
        if zp > 0:
            top = OH * 0.40 * zp
            cam_R = (0, top, OW, OH - top)
        cam = self.camera(src, cam_R, z, tx)
        fr = np.zeros((OH, OW, 3), np.float32)
        x, y, w, h = [int(round(q)) for q in cam_R]
        if zp > 0 and y > 0:  # blurred, darkened camera behind the top zone
            small = self.camera(src, (0, 0, OW // 8, OH // 8), 1.0)
            bg = cv2.resize(cv2.GaussianBlur(small, (0, 0), 4), (OW, OH), interpolation=cv2.INTER_LINEAR)
            fr[:y] = bg[:y].astype(np.float32) / 255 * 0.45
        fr[y:y + cam.shape[0], x:x + cam.shape[1]] = cam.astype(np.float32) / 255
        if zp > 0 and y > 2:
            fr[y - 2:y + 2] = np.array(st["accent"][::-1], np.float32) / 255 * zp
        # asset layer
        if ae:
            if ae["mode"] == "full":
                img = self._asset_frame(ae, t, OW, OH, "full")
                if img is not None:
                    sc = 1.04 - 0.04 * ap
                    a = np.dstack([img.astype(np.float32) / 255, np.ones(img.shape[:2], np.float32)])
                    blit(fr, a, 0, 0, ap, sc)
            elif ae["mode"] == "split":
                hh = OH // 2
                img = self._asset_frame(ae, t, OW, hh, "full")
                if img is not None:
                    yoff = int(-hh * (1 - ap))
                    a = np.dstack([img.astype(np.float32) / 255, np.ones(img.shape[:2], np.float32)])
                    blit(fr, a, 0, yoff, 1.0)
                    fr[max(0, hh + yoff - 3):max(0, hh + yoff + 3)] = np.array(st["accent"][::-1], np.float32) / 255
            elif ae["mode"] == "panel":
                pw, ph = self.PW + 200, int(OH * 0.64)
                img = self._asset_frame(ae, t, pw, ph, "panel")
                if img is not None:
                    px = OW - 50 - img.shape[1] + 30 + int(120 * (1 - ap))
                    py = (OH - img.shape[0]) // 2 - 20
                    blit(fr, img, px, py, ap, 0.96 + 0.04 * ap)
        fr *= self.vig
        if st["letterbox"] and not v:
            bh = int(OH * 0.075)
            fr[:bh] *= 0.0; fr[OH - bh:] *= 0.0
        bouncy = st.get("bouncy")

        # hook title
        if self.hook_title and t < self.title_t1:
            p = eo(t / 0.35); q = clamp((self.title_t1 - t) / 0.25)
            if st.get("breaking"):
                im, pad = self._c(("brk",), lambda: self.g.breaking(self.hook_title, int(OW * (0.86 if v else 0.6))))
                yy = int(OH * 0.075) if v else 50
                blit(fr, im, int(40 - 60 * (1 - p)), yy, p * q)
            else:
                im = self._c(("title",), lambda: self.g.text(self.hook_title.upper() if st["cap_upper"] else self.hook_title, 92 if not v else 80,
                                                             st["title_color"], stroke=6 if st["cap_stroke"] else 0))
                yy = int(OH * 0.08) if v else (70 if not st["letterbox"] else int(OH * 0.1))
                blit(fr, im, (OW - im.shape[1]) // 2, int(yy - 40 * (1 - p)), p * q)

        # section chips
        for e in self.sev:
            if e["t0"] <= t <= e["t1"]:
                p = eo((t - e["t0"]) / 0.35); q = clamp((e["t1"] - t) / 0.2)
                im, pad = self._c(("chip", e["title"]), lambda: self.g.chip(e["num"], e["title"]))
                if v:
                    blit(fr, im, (OW - im.shape[1]) // 2, int(OH * 0.075 - pad - 50 * (1 - p)), p * q)
                else:
                    yy = 56 - pad if not st["letterbox"] else int(OH * 0.075) + 20 - pad
                    blit(fr, im, int(60 - pad - 90 * (1 - p)), yy, p * q)

        # overlays
        for e in self.oev:
            if not (e["t0"] <= t <= e["t1"]):
                continue
            p_in = clamp((t - e["t0"]) / (0.3 if not bouncy else 0.4)); q = clamp((e["t1"] - t) / 0.2)
            if e["type"] == "stamp":
                txt = (e["ov"].get("text") or "").strip()
                if st["cap_upper"]: txt = txt.upper()
                im = self._c(("stamp", e["id"]), lambda: self.g.text(txt, 150 if not v else 120, st["stamp_color"],
                                                                     stroke=9 if st["cap_stroke"] else 0, box=(20, 20, 20) if st.get("stamp_box") else None,
                                                                     tilt=st["stamp_tilt"]))
                sc = 0.55 + 0.45 * eback(clamp((t - e["t0"]) / 0.22), 2.2 if bouncy else 1.7)
                shake = int(9 * math.sin(t * 90) * max(0, 1 - (t - e["t0"]) / 0.3)) if st["sfx"]["boom"] > 0.9 else 0
                pan_on = any(o["type"] != "stamp" and o["t0"] <= t <= o["t1"] for o in self.oev)
                if v:
                    cx, cy = OW // 2, int(OH * (0.2 if not self._zp else 0.5))
                elif (ae and ae["mode"] == "panel") or pan_on:
                    cx, cy = int(OW * 0.27), int(OH * 0.36)
                else:
                    cx, cy = int(OW * 0.72), int(OH * 0.4)
                mx = 40
                x0 = clamp(cx - im.shape[1] // 2, mx - 30, OW - im.shape[1] - mx + 30)
                blit(fr, im, int(x0) + shake, cy - im.shape[0] // 2, q, sc)
                continue
            r = self.ov_img(e, t)
            if r is None:
                continue
            im, pad = r
            p = eback(p_in, 2.0) if bouncy else eo(p_in)
            if v:
                chh = im.shape[0] - 2 * pad
                yy = int(max(OH * 0.105, OH * 0.11 + (OH * 0.285 - chh) / 2)) - pad
                if ae and ae["mode"] == "split":
                    yy = int(OH * 0.5 * ap) - im.shape[0] + pad - 30 if ap > 0.5 else self.PY - pad
                blit(fr, im, self.PX - pad, int(yy + 60 * (1 - p)), clamp(p_in * 1.5) * q)
            else:
                px = self.PX - pad
                if ae and ae["mode"] == "panel":
                    px = 70 - pad
                blit(fr, im, int(px + 100 * (1 - p)), self.PY - pad, clamp(p_in * 1.5) * q)

        # captions
        if self.opts.get("captions", True):
            for c in self.chunks:
                if c["t0"] <= t < c["t1"]:
                    ai = 0
                    for j, w in enumerate(c["w"]):
                        if t >= w["t0"]: ai = j
                    im = self._c(("cap", c["i"], ai), lambda: self.g.caption([w["w"] for w in c["w"]], ai, OW - 140, c["i"]))
                    sc = 0.8 + 0.2 * eback(clamp((t - c["t0"]) / 0.14), 2.5 if bouncy else 1.7)
                    if v:
                        cy = int(OH * (0.70 - 0.2 * (ap if ae and ae["mode"] == "split" else 0) + 0.11 * self._zp))
                    else:
                        cy = OH - 150 if not st["letterbox"] else OH - int(OH * 0.075) - 40
                    blit(fr, im, (OW - im.shape[1]) // 2, cy - im.shape[0] // 2, 1.0, sc)
                    break

        if st["progress"]:
            pw = int(OW * t / max(self.dur, 0.1))
            fr[0:7, :pw] = fr[0:7, :pw] * 0.2 + np.array(st["accent"][::-1], np.float32) / 255 * 0.8
        fo = clamp((self.dur - t) / 0.45)
        if fo < 1:
            fr *= fo
        return (np.clip(fr, 0, 1) * 255).astype(np.uint8)

    def _c(self, key, fn):
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]

    # ---------- audio
    def build_audio(self, work: Path, out_wav: Path):
        a = read_wav(work / "voice.wav")
        if a.shape[1] == 1:
            a = np.repeat(a, 2, 1)
        parts, fd = [], int(.012 * SR)
        for s, e in self.segs:
            p = a[int(s * SR):int(e * SR)].copy()
            if len(p) > 2 * fd:
                r = np.linspace(0, 1, fd)[:, None]; p[:fd] *= r; p[-fd:] *= r[::-1]
            parts.append(p)
        voice = np.concatenate(parts) if parts else np.zeros((SR, 2), np.float32)
        out = voice.copy()
        if self.opts.get("sfx", True):
            cache = {}
            for kind, t in self.sfx:
                vol = self.st["sfx"].get(kind, 1.0)
                if vol <= 0:
                    continue
                s = cache.setdefault(kind, synth(kind, self.st)) * vol
                i = int(t * SR); j = min(len(out), i + len(s))
                if 0 <= i < len(out):
                    out[i:j] += s[:j - i]
        mid = self.opts.get("music")
        if mid and mid in self.assets:
            tmp = work / "music48.wav"
            run(["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", str(self.pdir / "assets" / self.assets[mid]["file"]),
                 "-t", f"{len(out) / SR + 0.5:.2f}", "-ac", "2", "-ar", str(SR), "-c:a", "pcm_s16le", str(tmp)])
            m = read_wav(tmp)[:len(out)]
            if len(m) < len(out):
                m = np.pad(m, ((0, len(out) - len(m)), (0, 0)))
            env = np.abs(voice).mean(1)
            win = int(0.05 * SR)
            env = np.convolve(env, np.ones(win) / win, "same")
            duck = 1 - 0.65 * np.clip(env / 0.03, 0, 1)
            k2 = int(0.25 * SR)
            duck = np.convolve(duck, np.ones(k2) / k2, "same")
            base = float(self.opts.get("music_vol", 0.18))
            m *= (base * duck)[:, None]
            fi, fo = int(1.0 * SR), int(1.5 * SR)
            m[:fi] *= np.linspace(0, 1, fi)[:, None]; m[-fo:] *= np.linspace(1, 0, fo)[:, None]
            out += m
        fo = int(.45 * SR)
        out[-fo:] *= np.linspace(1, 0, fo)[:, None]
        raw = work / "mix_raw.wav"
        write_wav(raw, out)
        # 2-pass loudnorm to -14 LUFS
        r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(raw), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        js = json.loads(r.stderr[r.stderr.rfind("{"):r.stderr.rfind("}") + 1])
        af = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={js['input_i']}:measured_TP={js['input_tp']}:measured_LRA={js['input_lra']}"
              f":measured_thresh={js['input_thresh']}:offset={js['target_offset']}:linear=true,aresample={SR}")
        run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af", af, "-ar", str(SR), "-c:a", "pcm_s16le", str(out_wav)])

    # ---------- main loops
    def frames(self, work: Path):
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(work / "graded.mp4"), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        n = self.SW * self.SH * 3
        state = {"idx": -1, "fr": None}

        def get(i):
            while state["idx"] < i:
                b = p.stdout.read(n)
                if len(b) < n:
                    break
                state["fr"] = np.frombuffer(b, np.uint8).reshape(self.SH, self.SW, 3); state["idx"] += 1
            return state["fr"]
        return get, p

    def render(self, work: Path, out: Path, progress=lambda p, m: None, stop=lambda: False):
        mix = work / "mix.wav"
        progress(0.0, "Mixing audio")
        self.build_audio(work, mix)
        get, rp = self.frames(work)
        venc = (["-vf", "format=nv12", "-c:v", "h264_qsv", "-global_quality", "19", "-preset", "slow"] if qsv_ok()
                else ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-threads", "2", "-pix_fmt", "yuv420p"])
        tmp = out.with_suffix(".part.mp4")
        enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{self.OW}x{self.OH}", "-r", str(FPS), "-i", "-",
                                "-i", str(mix)] + venc + ["-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(tmp)],
                               stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for n in range(self.nfr):
                if stop():
                    raise RuntimeError("Dibatalkan")
                t = n / FPS
                src = get(int(round(self.o2s(t) * FPS)))
                enc.stdin.write(self.compose(t, src).tobytes())
                if n % 30 == 0:
                    self._close_readers(t)
                    progress(n / self.nfr, f"Render frame {n}/{self.nfr}")
            enc.stdin.close()
            enc.wait()
            if enc.returncode != 0:
                raise RuntimeError("encoder gagal: " + enc.stderr.read().decode(errors="replace")[-400:])
            tmp.replace(out)
        finally:
            rp.kill()
            for k in list(self._cache):
                if k[0] == "vr":
                    self._cache.pop(k).close()
            if enc.poll() is None:
                enc.kill()

    def stills(self, work: Path, times, out_dir: Path, prefix="still", scale=1.0):
        get, rp = self.frames(work)
        paths = []
        try:
            for t in sorted(times):
                t = clamp(t, 0, self.dur - 0.05)
                # advance video readers for asset videos roughly
                src = get(int(round(self.o2s(t) * FPS)))
                im = self.compose(t, src)
                if scale != 1.0:
                    im = cv2.resize(im, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                f = out_dir / f"{prefix}_{t:06.2f}.jpg"
                cv2.imwrite(str(f), im, [cv2.IMWRITE_JPEG_QUALITY, 88])
                paths.append(f)
        finally:
            rp.kill()
            for k in list(self._cache):
                if k[0] == "vr":
                    self._cache.pop(k).close()
        return paths


def countup(val, p):
    m = re.search(r"(\d[\d.,]*)", val)
    if not m or p >= 1:
        return val
    num = m.group(1)
    dec_sep = "," if re.search(r",\d{1,2}$", num) else None
    clean = num.replace(".", "").replace(",", ".") if dec_sep else num.replace(".", "").replace(",", "")
    try:
        x = float(clean)
    except ValueError:
        return val
    cur = x * p
    if dec_sep:
        nd = len(num.split(",")[-1]); s = f"{cur:.{nd}f}".replace(".", ",")
    else:
        s = f"{int(cur):,}".replace(",", ".") if ("." in num or "," in num) else str(int(cur))
    return val[:m.start(1)] + s + val[m.end(1):]
