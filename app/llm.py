"""LLM providers + prompts for ideas and narration scripts."""
import json, re
import httpx
from .config import load_settings

SYSTEM = ("Kamu adalah penulis naskah dan produser konten YouTube/TikTok Indonesia yang paham video viral "
          "(gaya kreator seperti Gerald Vincent, Nessie Judge, Sepulang Sekolah, Kamar Jeri). "
          "Bahasa: Indonesia santai, kalimat pendek, punchy, seperti ngobrol ke teman. Hindari bahasa formal/berbunga. "
          "Fakta HANYA dari bahan riset yang diberikan; jangan mengarang angka, nama, atau kutipan. Jika belum pasti, katakan 'katanya' / 'masih simpang siur'. "
          "Selalu jawab dengan JSON valid saja, tanpa teks lain, tanpa markdown.")


def chat(prompt, system=SYSTEM, max_tokens=6000, temperature=0.8):
    s = load_settings()["llm"]
    p = s["provider"]
    if p == "ollama":
        r = httpx.post(s["ollama_url"].rstrip("/") + "/api/chat", timeout=1800, json={
            "model": s["ollama_model"], "stream": False, "think": False, "format": "json",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "options": {"num_thread": 2, "temperature": temperature, "num_ctx": 16384, "num_predict": max_tokens}})
        r.raise_for_status()
        return r.json()["message"]["content"]
    if p == "anthropic":
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=600, headers={
            "x-api-key": s["anthropic_key"], "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": s["anthropic_model"], "max_tokens": max_tokens, "temperature": temperature, "system": system,
                  "messages": [{"role": "user", "content": prompt}]})
        if r.status_code >= 400:
            raise RuntimeError(f"Anthropic {r.status_code}: {r.text[:300]}")
        return "".join(b.get("text", "") for b in r.json()["content"])
    # openai-compatible (OpenRouter, Gemini, Groq, OpenAI, LM Studio...)
    r = httpx.post(s["openai_base"].rstrip("/") + "/chat/completions", timeout=600,
                   headers={"Authorization": f"Bearer {s['openai_key']}"},
                   json={"model": s["openai_model"], "temperature": temperature, "max_tokens": max_tokens,
                         "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]})
    if r.status_code >= 400:
        raise RuntimeError(f"LLM {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"]


def parse_json(txt):
    t = txt.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    t = re.sub(r"(?s)<think>.*?</think>", "", t).strip()
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"[\[{].*[\]}]", t, re.S)
        if m:
            return json.loads(m.group(0))
        raise ValueError("Jawaban AI bukan JSON valid:\n" + txt[:500])


# ---------------------------------------------------------------- ideas
def ideas_prompt(items, creator_refs, n=6, extra=""):
    src = "\n".join(f"- [{i.get('source')}] {i.get('title')} — {i.get('summary', '')[:200]} ({i.get('meta', '')}) {i.get('url', '')}" for i in items)
    refs = "\n".join(f"- {r.get('source')}: \"{r.get('title')}\" ({r.get('meta')})" for r in creator_refs[:25])
    return f"""Topik/berita yang sedang ramai:
{src}

Contoh judul video kreator yang sedang perform (pelajari pola hook-nya, JANGAN dijiplak):
{refs or '-'}

{('Catatan dari user: ' + extra) if extra else ''}
Buat {n} ide video dari topik-topik di atas yang paling berpotensi viral untuk channel talking-head (orang bicara ke webcam + overlay + b-roll).
Variasikan sudut pandang: penjelasan/edukasi, kontroversi/pertanyaan, dampak ke penonton, fakta tersembunyi, misteri.
Format JSON:
{{"ideas":[{{"title":"judul video clickbait-tapi-jujur, maks 70 karakter",
"topic":"topik utama singkat (untuk riset)",
"angle":"sudut pandang unik 1-2 kalimat",
"hook":"kalimat pembuka 3 detik pertama",
"why":"kenapa berpotensi viral",
"format":"short atau long",
"style":"pop | investigasi | misteri | minimal | genz (pilih gaya edit yang paling cocok)",
"keywords":["kata kunci pencarian gambar/berita"],
"source_urls":["url sumber dari daftar"]}}]}}"""


# ---------------------------------------------------------------- narration
FORMAT_SPEC = {
    "short": "VIDEO PENDEK 9:16 (YouTube Shorts/TikTok/Reels) durasi 45-60 detik = 110-150 kata total. 3-5 section. Hook super kuat di kalimat pertama, tanpa salam pembuka, penutup berupa pertanyaan/ajakan komentar.",
    "long": "VIDEO PANJANG 16:9 durasi 6-9 menit = 900-1300 kata total. 5-8 section/bab dengan heading. Buka dengan hook + teaser isi, lalu konteks, kronologi/penjelasan, sudut pandang berbeda, dampak, kesimpulan, ajakan subscribe & komentar.",
}


def script_prompt(idea, research, fmt="short", style="pop", extra=""):
    return f"""Ide video:
Judul: {idea.get('title')}
Sudut pandang: {idea.get('angle', '')}
Hook usulan: {idea.get('hook', '')}
{('Catatan user: ' + extra) if extra else ''}

BAHAN RISET (satu-satunya sumber fakta):
{research.get('notes', '')}
{research.get('articles', '')[:9000]}

Tulis NARASI LENGKAP yang akan dibacakan sendiri oleh kreator di depan webcam.
Spesifikasi: {FORMAT_SPEC[fmt]}
Gaya edit: {style}.
Aturan menulis:
- Kalimat pendek (maks ~15 kata), gaya ngobrol, boleh pakai "kamu", "gengs" seperlunya. Satu 'line' = 1-2 kalimat yang dibaca sekali napas.
- Tulis angka dalam KATA seperti diucapkan (mis. "empat belas miliar"), tapi di overlay pakai angka ("Rp14 M").
- Tiap line beri 'emphasis' 1-2 kata penting yang diucapkan di line itu (persis sama dengan teks) → nanti jadi zoom.
- Beri 'overlay' visual yang mendukung di sekitar 50-70% line, pilih type:
  "stamp" (kata besar menghantam layar: text),
  "stat" (angka besar: value + label),
  "card" (kotak info: text = judul singkat, label = penjelasan singkat),
  "list" (items: 2-4 poin pendek),
  "quote" (kutipan: text + label = siapa),
  "none".
- Beri 'broll' = kata kunci pencarian gambar yang cocok untuk line itu (nama tokoh, tempat, benda, logo, screenshot berita), atau "" jika tidak perlu.
Format JSON:
{{"title":"judul video","hook_title":"judul singkat di layar maks 5 kata","description":"deskripsi upload 2-3 kalimat + 5 hashtag",
"sections":[{{"heading":"judul bab singkat maks 4 kata (kosongkan untuk hook)","lines":[
{{"text":"kalimat yang dibaca","emphasis":["kata"],"overlay":{{"type":"stat","text":"","value":"Rp14 M","label":"dana endorse","items":[]}},"broll":"kata kunci gambar"}}]}}],
"sources":["url sumber"]}}"""


def normalize_script(s):
    s.setdefault("title", "Tanpa judul")
    s.setdefault("hook_title", s["title"][:40])
    secs = []
    n = 0
    for sec in s.get("sections") or []:
        lines = []
        for ln in sec.get("lines") or []:
            if isinstance(ln, str):
                ln = {"text": ln}
            if not (ln.get("text") or "").strip():
                continue
            ov = ln.get("overlay") or {}
            if isinstance(ov, str):
                ov = {"type": "stamp", "text": ov}
            ov = {"type": ov.get("type") or "none", "text": ov.get("text") or "", "value": ov.get("value") or "",
                  "label": ov.get("label") or "", "items": [str(x) for x in (ov.get("items") or [])][:5]}
            n += 1
            lines.append({"id": f"L{n}", "text": ln["text"].strip(), "emphasis": [e for e in (ln.get("emphasis") or []) if e][:3],
                          "overlay": ov, "broll": ln.get("broll") or "", "asset": ln.get("asset") or "", "asset_mode": ln.get("asset_mode") or "auto"})
        if lines:
            secs.append({"heading": sec.get("heading") or "", "lines": lines})
    s["sections"] = secs
    return s


def script_to_text(s):
    out = []
    for sec in s.get("sections", []):
        if sec.get("heading"):
            out.append(f"\n## {sec['heading']}")
        for ln in sec["lines"]:
            out.append(ln["text"])
    return "\n".join(out).strip()


def text_to_script(text, base=None):
    """Plain-text editor -> script structure ('## Heading' starts a section; each non-empty line = one line).
    Keeps overlay/asset data from base for lines whose text is unchanged."""
    old = {}
    if base:
        for sec in base.get("sections", []):
            for ln in sec["lines"]:
                old[ln["text"].strip()] = ln
    secs = [{"heading": "", "lines": []}]
    for raw in text.splitlines():
        l = raw.strip()
        if not l:
            continue
        if l.startswith("#"):
            secs.append({"heading": l.lstrip("#").strip(), "lines": []})
            continue
        secs[-1]["lines"].append(dict(old.get(l, {"text": l})))
    s = dict(base or {})
    s["sections"] = [x for x in secs if x["lines"]]
    return normalize_script(s)
