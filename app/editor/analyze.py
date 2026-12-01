"""Recording analysis: ingest/grade prepass, transcription, script alignment, cut + timing plan."""
import json, math, re, subprocess, wave
from difflib import SequenceMatcher
from pathlib import Path
import numpy as np

MODELS = Path(__file__).resolve().parent.parent / "models"
FPS = 30


def run(cmd, timeout=None):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} gagal: {(r.stderr or '')[-600:]}")
    return r


def probe(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", str(path)])
    js = json.loads(r.stdout)
    v = next((s for s in js["streams"] if s["codec_type"] == "video"), None)
    a = any(s["codec_type"] == "audio" for s in js["streams"])
    dur = float(js["format"].get("duration") or 0)
    if not dur or dur != dur:  # MediaRecorder webm often lacks duration
        r = run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0", str(path)])
        ts = [float(x) for x in r.stdout.split() if x.strip() and x.strip() != "N/A"]
        dur = max(ts) if ts else 0
    return {"w": v["width"], "h": v["height"], "dur": dur, "audio": a}


def sample_frames(path, dur, n=6, w=320):
    frames = []
    for k in range(n):
        t = dur * (k + 0.5) / n
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1", "-vf", f"scale={w}:-2",
                            "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, timeout=60)
        if r.stdout:
            h = len(r.stdout) // (w * 3)
            frames.append(np.frombuffer(r.stdout[:w * h * 3], np.uint8).reshape(h, w, 3))
    return frames


def auto_grade(frames, face=None, sw=1, sh=1):
    """auto exposure (gamma, metered on the face when found) + gentle white balance from sampled frames."""
    if not frames:
        return "eq=gamma=1.0"
    f = np.concatenate([x.reshape(-1, 3) for x in frames]).astype(np.float32) / 255
    b, g, r = f[:, 0].mean(), f[:, 1].mean(), f[:, 2].mean()
    y = 0.299 * r + 0.587 * g + 0.114 * b
    target = 0.33
    if face and face.get("found"):
        h, w = frames[0].shape[:2]
        cx, cy, s = face["x"] / sw * w, face["y"] / sh * h, face["size"] / sh * h * 0.35
        crops = [x[int(max(0, cy - s)):int(cy + s), int(max(0, cx - s)):int(cx + s)] for x in frames]
        fc = np.concatenate([c.reshape(-1, 3) for c in crops if c.size]).astype(np.float32) / 255
        if len(fc):
            y = float((fc @ np.array([0.114, 0.587, 0.299], np.float32)).mean()); target = 0.47
    gamma = float(np.clip(math.log(max(y, 0.02)) / math.log(target), 0.85, 1.45))
    gray = (r + g + b) / 3
    k = 0.6  # partial correction
    gains = [float(np.clip(1 + k * (gray / max(c, 1e-3) - 1), 0.85, 1.18)) for c in (r, g, b)]
    return (f"eq=gamma={gamma:.3f}:contrast=1.05:saturation=1.0,"
            f"colorchannelmixer=rr={gains[0]:.3f}:gg={gains[1]:.3f}:bb={gains[2]:.3f}")


def face_center(frames, sw, sh):
    try:
        import cv2
        h, w = frames[0].shape[:2]
        det = cv2.FaceDetectorYN.create(str(MODELS / "face_yunet.onnx"), "", (w, h), 0.6)
        pts = []
        for fr in frames:
            det.setInputSize((fr.shape[1], fr.shape[0]))
            _, faces = det.detect(fr)
            if faces is not None and len(faces):
                x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])[:4]
                pts.append(((x + fw / 2) / fr.shape[1], (y + fh / 2) / fr.shape[0], fh / fr.shape[0]))
        if pts:
            a = np.median(np.array(pts), 0)
            return {"x": float(a[0] * sw), "y": float(a[1] * sh), "size": float(a[2] * sh), "found": True}
    except Exception:
        pass
    return {"x": sw / 2, "y": sh * 0.42, "size": sh * 0.3, "found": False}


def ingest(rec: Path, work: Path, threads=2, progress=lambda p, m: None):
    """graded.mp4 (30fps, height 1080, denoised, auto-exposed) + voice.wav + a16.wav. Cached."""
    work.mkdir(parents=True, exist_ok=True)
    meta_f = work / "meta.json"
    if meta_f.exists() and (work / "graded.mp4").exists() and (work / "voice.wav").exists():
        return json.loads(meta_f.read_text())
    info = probe(rec)
    progress(0.02, "Menganalisis gambar")
    frames = sample_frames(rec, info["dur"])
    if info["w"] >= info["h"]:
        sh = 1080; sw = int(round(info["w"] * 1080 / info["h"] / 2)) * 2
    else:
        sw = 1080; sh = int(round(info["h"] * 1080 / info["w"] / 2)) * 2
    face = face_center(frames, sw, sh)
    grade = auto_grade(frames, face, sw, sh)
    progress(0.05, "Membersihkan noise & warna (GPU encode)")
    vf = (f"fps={FPS},scale={sw}:{sh}:flags=lanczos,median=radius=1,hqdn3d=4:8:10:14,{grade},"
          f"unsharp=5:5:0.25,format=nv12")
    enc = ["-c:v", "h264_qsv", "-global_quality", "17", "-preset", "slow"]
    cmd = ["ffmpeg", "-v", "error", "-y", "-filter_threads", str(threads), "-i", str(rec), "-an", "-vf", vf] + enc + [str(work / "graded.mp4")]
    try:
        run(cmd)
    except RuntimeError:
        run(cmd[:-len(enc) - 1] + ["-c:v", "libx264", "-preset", "fast", "-crf", "16", "-threads", str(threads), str(work / "graded.mp4")])
    progress(0.30, "Membersihkan audio")
    run(["ffmpeg", "-v", "error", "-y", "-i", str(rec), "-vn", "-af",
         "highpass=f=80,afftdn=nf=-28,acompressor=threshold=-20dB:ratio=3:attack=5:release=80:makeup=2,aresample=48000",
         "-ac", "2", "-c:a", "pcm_s16le", str(work / "voice.wav")])
    run(["ffmpeg", "-v", "error", "-y", "-i", str(work / "voice.wav"), "-ac", "1", "-ar", "16000", str(work / "a16.wav")])
    gdur = probe(work / "graded.mp4")["dur"]
    meta = {"src": info, "w": sw, "h": sh, "dur": min(gdur, info["dur"] or gdur), "face": face, "grade": grade}
    meta_f.write_text(json.dumps(meta, indent=1))
    return meta


def transcribe(work: Path, model="medium", threads=2, progress=lambda p, m: None):
    f = work / "transcript.json"
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    from faster_whisper import WhisperModel
    progress(0.32, f"Memuat model Whisper {model}")
    m = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=threads)
    wf = wave.open(str(work / "a16.wav"))
    a = np.frombuffer(wf.readframes(wf.getnframes()), np.int16).astype(np.float32) / 32768
    total = len(a) / 16000
    segs, _ = m.transcribe(a, language="id", word_timestamps=True, vad_filter=True,
                           vad_parameters={"min_silence_duration_ms": 400}, condition_on_previous_text=False)
    words = []
    for s in segs:
        progress(0.32 + 0.28 * min(1, s.end / max(total, 1)), f"Transkripsi {s.end:.0f}/{total:.0f} dtk")
        for w in s.words or []:
            words.append({"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)})
    f.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    return words


def silences(work: Path, db=-38, d=0.22):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(work / "voice.wav"), "-af", f"silencedetect=n={db}dB:d={d}", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    st = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    if len(en) < len(st):
        en.append(1e9)
    return list(zip(st, en))


# ------------------------------------------------------------------ text normalization
_SAT = ["", "satu", "dua", "tiga", "empat", "lima", "enam", "tujuh", "delapan", "sembilan", "sepuluh", "sebelas"]


def terbilang(n):
    n = int(n)
    if n < 12: return _SAT[n] if n else "nol"
    if n < 20: return terbilang(n - 10) + " belas"
    if n < 100: return terbilang(n // 10) + " puluh" + ("" if n % 10 == 0 else " " + terbilang(n % 10))
    if n < 200: return "seratus" + ("" if n == 100 else " " + terbilang(n - 100))
    if n < 1000: return terbilang(n // 100) + " ratus" + ("" if n % 100 == 0 else " " + terbilang(n % 100))
    if n < 2000: return "seribu" + ("" if n == 1000 else " " + terbilang(n - 1000))
    for div, name in ((10**12, "triliun"), (10**9, "miliar"), (10**6, "juta"), (1000, "ribu")):
        if n >= div:
            r = n % div
            return terbilang(n // div) + " " + name + ("" if r == 0 else " " + terbilang(r))
    return str(n)


ALIAS = {"hp": "hape", "gak": "nggak", "ga": "nggak", "enggak": "nggak", "tdk": "tidak", "yg": "yang", "dgn": "dengan", "aja": "saja"}


def toks(word):
    w = word.lower().replace("%", " persen")
    w = re.sub(r"(?<=\d)[.,](?=\d{3}\b)", "", w)
    out = []
    for p in re.findall(r"[a-z0-9\u00C0-\u024F]+", w):
        if p.isdigit() and len(p) < 13:
            out += terbilang(p).split()
        else:
            out.append(ALIAS.get(p, p))
    return out


def tokenize_words(words):
    T, owner = [], []
    for i, w in enumerate(words):
        for t in toks(w["w"]):
            T.append(t); owner.append(i)
    return T, owner


# ------------------------------------------------------------------ alignment
def align_lines(lines, words):
    """lines: [{id,text}] ; words: transcript words. Returns per line: (w_start, w_end, map script_word_idx->transcript word idx) or None.
    Retake-aware: when a line occurs multiple times, the LAST take before the next line is used."""
    T, owner = tokenize_words(words)
    first_pos = {}
    for i, t in enumerate(T):
        first_pos.setdefault(t, []).append(i)
    res = []
    p = 0

    def candidates(L, start):
        m = len(L)
        if not m:
            return []
        starts = set()
        for t in L[:3]:
            for i in first_pos.get(t, []):
                for d in range(0, 3):
                    if i - d >= start:
                        starts.add(i - d)
        cands = []
        for s in sorted(starts):
            best = None
            for ln in (m - 2, m, m + 3):
                seg = T[s:s + max(1, ln)]
                sm = SequenceMatcher(None, L, seg, autojunk=False)
                r = sm.ratio()
                if best is None or r > best[0]:
                    best = (r, sm, ln)
            if best[0] >= 0.5:
                cands.append((s, best[0], best[1]))
        # non-max suppression: keep best start in each cluster
        out = []
        for c in cands:
            if out and c[0] - out[-1][0] < max(3, m // 2):
                if c[1] > out[-1][1]:
                    out[-1] = c
            else:
                out.append(c)
        return out

    line_toks = []
    for ln in lines:
        sw = ln["text"].split()
        st, so = [], []
        for j, w in enumerate(sw):
            for t in toks(w):
                st.append(t); so.append(j)
        line_toks.append((sw, st, so))

    for k, (sw, L, so) in enumerate(line_toks):
        cs = candidates(L, p)
        if not cs:
            res.append(None); continue
        nxt = None
        if k + 1 < len(line_toks):
            nc = [c for c in candidates(line_toks[k + 1][1], cs[0][0] + 1) if c[1] >= 0.6]
            nxt = nc[0][0] if nc else None
        pool = [c for c in cs if nxt is None or c[0] < nxt] or cs[:1]
        good = [c for c in pool if c[1] >= max(0.6, max(x[1] for x in pool) - 0.15)]
        s, r, sm = (good or pool)[-1]
        mp = {}
        for a, b, n in sm.get_matching_blocks():
            for q in range(n):
                mp.setdefault(so[a + q], owner[s + b + q])
        if not mp:
            res.append(None); continue
        w0, w1 = min(mp.values()), max(mp.values())
        res.append({"w0": w0, "w1": w1, "map": mp, "score": round(r, 2)})
        p = s + max(b + n for a, b, n in sm.get_matching_blocks()) if sm.get_matching_blocks() else s + len(L)
    return res


# ------------------------------------------------------------------ plan
def build_plan(script, words, sil, dur, opts):
    pad_in, pad_out, max_pause = 0.12, 0.20, opts.get("max_pause", 0.45)
    lines = []
    for si, sec in enumerate(script.get("sections") or []):
        for ln in sec["lines"]:
            lines.append(dict(ln, sec=si))
    have_script = bool(lines)
    if not have_script:  # freestyle: sentences from transcript
        cur, n = [], 0
        for w in words:
            cur.append(w["w"])
            if w["w"][-1:] in ".?!" or len(cur) >= 14:
                n += 1; lines.append({"id": f"L{n}", "text": " ".join(cur), "emphasis": [], "overlay": {"type": "none"}, "sec": 0}); cur = []
        if cur:
            lines.append({"id": f"L{n+1}", "text": " ".join(cur), "emphasis": [], "overlay": {"type": "none"}, "sec": 0})
    al = align_lines(lines, words)

    # caption words with script spelling, source times
    keep_words = set()
    for ln, a in zip(lines, al):
        ln["cap"] = []
        if not a:
            ln["missing"] = True
            continue
        sw = ln["text"].split()
        times = {}
        for j, wi in a["map"].items():
            times[j] = (words[wi]["s"], words[wi]["e"])
        known = sorted(times)
        for j in range(len(sw)):
            if j not in times:
                lo = max([x for x in known if x < j], default=None)
                hi = min([x for x in known if x > j], default=None)
                if lo is not None and hi is not None:
                    f = (j - lo) / (hi - lo)
                    t = times[lo][1] + f * (times[hi][0] - times[lo][1])
                    times[j] = (t, t + 0.05)
                elif lo is not None:
                    t = times[lo][1] + 0.25 * (j - lo); times[j] = (t, t + 0.2)
                else:
                    t = times[hi][0] - 0.25 * (hi - j); times[j] = (t, t + 0.2)
        ln["cap"] = [{"w": sw[j], "s": times[j][0], "e": max(times[j][1], times[j][0] + 0.05)} for j in range(len(sw))]
        for wi in range(a["w0"], a["w1"] + 1):
            keep_words.add(wi)
    if not opts.get("cut_unscripted", True) or not have_script:
        keep_words = set(range(len(words)))

    # speech spans -> segments
    spans = []
    for wi in sorted(keep_words):
        w = words[wi]
        if spans and w["s"] - spans[-1][1] <= max_pause and wi - 1 in keep_words:
            spans[-1][1] = w["e"]
        else:
            spans.append([w["s"], w["e"]])
    segs = []
    for s, e in spans:
        s = max(0.0, s - pad_in); e = min(dur, e + pad_out)
        for a, b in sil:  # tighten against detected silence
            if a < s + pad_in < b:
                s = max(s, b - pad_in)
            if a < e - pad_out < b:
                e = min(e, a + pad_out)
        if e - s > 0.15:
            if segs and s - segs[-1][1] < 0.12:
                segs[-1][1] = max(segs[-1][1], e)
            else:
                segs.append([round(s, 3), round(e, 3)])
    if not segs:
        segs = [[0, dur]]
    offs, acc = [], 0.0
    for s, e in segs:
        offs.append(acc); acc += e - s

    def s2o(t):
        for (s, e), o in zip(segs, offs):
            if t < s:
                return o
            if t <= e:
                return o + (t - s)
        return acc

    out_lines = []
    for ln in lines:
        if not ln["cap"]:
            continue
        cap = [{"w": c["w"], "t0": round(s2o(c["s"]), 3), "t1": round(s2o(c["e"]), 3)} for c in ln["cap"]]
        emph = []
        for e in ln.get("emphasis") or []:
            ek = toks(e)
            for c in cap:
                ct = toks(c["w"])
                if ct and ek and ct[0] == ek[0]:
                    emph.append({"w": e, "t": c["t0"]}); break
        out_lines.append({"id": ln["id"], "sec": ln["sec"], "text": ln["text"], "t0": cap[0]["t0"], "t1": cap[-1]["t1"],
                          "cap": cap, "emph": emph, "overlay": ln.get("overlay") or {"type": "none"},
                          "asset": ln.get("asset") or "", "asset_mode": ln.get("asset_mode") or "auto"})
    sections = []
    for si, sec in enumerate(script.get("sections") or [{"heading": ""}]):
        ls = [l for l in out_lines if l["sec"] == si]
        if ls:
            sections.append({"heading": sec.get("heading", ""), "t0": ls[0]["t0"], "t1": ls[-1]["t1"], "idx": si})
    missing = [ln["text"][:60] for ln in lines if ln.get("missing")]
    return {"segments": segs, "offsets": offs, "dur": round(acc, 3), "lines": out_lines, "sections": sections,
            "missing": missing if have_script else [], "freestyle": not have_script}
