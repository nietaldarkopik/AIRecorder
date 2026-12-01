"""Trend / viral topic sources. Each fetcher returns a list of items:
{id, source, title, summary, url, image, meta, ts}"""
import email.utils, hashlib, html, json, re, subprocess, time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
import httpx
from .config import CACHE, UA, load_settings

TTL = 15 * 60


def _id(*parts):
    return hashlib.md5("|".join(map(str, parts)).encode()).hexdigest()[:12]


def _cached(key, fn, ttl=TTL):
    f = CACHE / f"src_{key}.json"
    if f.exists() and time.time() - f.stat().st_mtime < ttl:
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            pass
    data = fn()
    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def _get(url, **kw):
    r = httpx.get(url, headers={"User-Agent": UA, "Accept-Language": "id-ID,id;q=0.9"}, timeout=20, follow_redirects=True, **kw)
    r.raise_for_status()
    return r


def _strip(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s or "")).replace("\xa0", " ").strip()


def _ts(s):
    try:
        return email.utils.parsedate_to_datetime(s).timestamp()
    except Exception:
        return time.time()


# ---------------- Google Trends (search spikes, Indonesia) ----------------
def google_trends(geo="ID"):
    def f():
        x = ET.fromstring(_get(f"https://trends.google.com/trending/rss?geo={geo}").content)
        ns = {"ht": "https://trends.google.com/trending/rss"}
        out = []
        for it in x.iter("item"):
            title = it.findtext("title")
            news = [{"title": _strip(n.findtext("ht:news_item_title", "", ns)), "url": n.findtext("ht:news_item_url", "", ns),
                     "source": n.findtext("ht:news_item_source", "", ns), "image": n.findtext("ht:news_item_picture", "", ns)}
                    for n in it.findall("ht:news_item", ns)]
            out.append({"id": _id("gt", title), "source": "Google Trends", "title": title,
                        "summary": " • ".join(n["title"] for n in news[:3]),
                        "url": news[0]["url"] if news else f"https://www.google.com/search?q={title}",
                        "image": it.findtext("ht:picture", "", ns), "meta": (it.findtext("ht:approx_traffic", "", ns) or "") + " pencarian",
                        "ts": _ts(it.findtext("pubDate")), "news": news})
        return out
    return _cached(f"gtrends_{geo}", f)


# ---------------- Google News ----------------
def google_news(query=""):
    def f():
        if query:
            u = f"https://news.google.com/rss/search?q={httpx.QueryParams({'q': query})['q']}+when:7d&hl=id&gl=ID&ceid=ID:id"
        else:
            u = "https://news.google.com/rss?hl=id&gl=ID&ceid=ID:id"
        x = ET.fromstring(_get(u).content)
        out = []
        for it in list(x.iter("item"))[:60]:
            title = it.findtext("title") or ""
            src = it.findtext("source") or ""
            out.append({"id": _id("gn", title), "source": "Google News" + (f" · {src}" if src else ""),
                        "title": re.sub(r"\s+-\s+[^-]+$", "", title), "summary": _strip(it.findtext("description"))[:300],
                        "url": it.findtext("link"), "image": "", "meta": src, "ts": _ts(it.findtext("pubDate"))})
        return out
    return _cached("gnews_" + _id(query), f)


# ---------------- X / Twitter trending (trends24) ----------------
def x_trends(country="indonesia"):
    def f():
        b = _get(f"https://trends24.in/{country}/").text
        first = b.split('class=list-container', 2)
        block = first[1] if len(first) > 1 else b
        out = []
        for m in re.finditer(r'class=trend-link>([^<]+)</a><span class=tweet-count data-count="?([^">]*)"?', block):
            name = html.unescape(m.group(1))
            out.append({"id": _id("x", name), "source": "X / Twitter", "title": name, "summary": "Trending di X Indonesia",
                        "url": "https://x.com/search?q=" + httpx.QueryParams({"q": name})["q"], "image": "",
                        "meta": (m.group(2) + " post") if m.group(2) else "", "ts": time.time()})
        return out[:50]
    return _cached("x_" + country, f)


# ---------------- creators via yt-dlp (YouTube / TikTok / IG profiles) ----------------
def _creator_url(c):
    h = c["handle"].strip()
    if h.startswith("http"):
        return h
    h = h if h.startswith("@") else "@" + h
    if c["platform"] == "tiktok":
        return f"https://www.tiktok.com/{h}"
    if c["platform"] == "instagram":
        return f"https://www.instagram.com/{h[1:]}/"
    return f"https://www.youtube.com/{h}/shorts" if c.get("tab", "shorts") == "shorts" else f"https://www.youtube.com/{h}/videos"


def _ytdlp_flat(url, n=12, cookies=""):
    cmd = ["yt-dlp", "--flat-playlist", "-I", f"1:{n}", "-J", "--no-warnings", url]
    if cookies:
        cmd[1:1] = ["--cookies-from-browser", cookies]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=120)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "yt-dlp gagal").strip().splitlines()[-1][:300])
    return json.loads(r.stdout)


def creator_feed(c, n=12):
    def f():
        cookies = load_settings().get("cookies_browser", "") if c["platform"] in ("instagram", "facebook") else ""
        js = _ytdlp_flat(_creator_url(c), n, cookies)
        out = []
        for e in js.get("entries") or []:
            url = e.get("url") or e.get("webpage_url") or ""
            if c["platform"] == "youtube" and not url.startswith("http"):
                url = f"https://www.youtube.com/shorts/{e.get('id')}"
            thumbs = e.get("thumbnails") or []
            img = thumbs[-1]["url"] if thumbs else (f"https://i.ytimg.com/vi/{e.get('id')}/hqdefault.jpg" if c["platform"] == "youtube" else "")
            views = e.get("view_count")
            out.append({"id": _id("cr", url), "source": f"{c['name']}", "platform": c["platform"], "title": (e.get("title") or e.get("description") or "")[:200],
                        "summary": (e.get("description") or "")[:300], "url": url, "image": img,
                        "meta": (f"{views:,} views".replace(",", ".") if views else ""), "views": views or 0, "ts": e.get("timestamp") or time.time()})
        return out
    return _cached("cr_" + _id(c["platform"], c["handle"], n), f, ttl=60 * 60)


def creators_all():
    cs = load_settings()["creators"]
    res, errs = [], []
    with ThreadPoolExecutor(3) as ex:
        futs = {ex.submit(creator_feed, c): c for c in cs}
        for fu, c in futs.items():
            try:
                res += fu.result()
            except Exception as e:
                errs.append(f"{c['name']}: {e}")
    res.sort(key=lambda x: -x.get("views", 0))
    return res, errs


# ---------------- YouTube search (recent viral) ----------------
def youtube_search(q, n=20):
    def f():
        # sp=CAISBAgCEAE -> sort by upload date, this week, videos ; we use relevance filtered this week: EgQIAxAB
        js = _ytdlp_flat(f"https://www.youtube.com/results?search_query={httpx.QueryParams({'q': q})['q']}&sp=EgQIAxAB", n)
        out = []
        for e in js.get("entries") or []:
            if not e.get("id") or e.get("ie_key") not in (None, "Youtube"):
                continue
            out.append({"id": _id("ys", e["id"]), "source": "YouTube · " + (e.get("channel") or ""), "title": e.get("title") or "",
                        "summary": (e.get("description") or "")[:300], "url": f"https://www.youtube.com/watch?v={e['id']}",
                        "image": f"https://i.ytimg.com/vi/{e['id']}/hqdefault.jpg",
                        "meta": f"{(e.get('view_count') or 0):,} views".replace(",", "."), "views": e.get("view_count") or 0, "ts": time.time()})
        return out
    return _cached("ys_" + _id(q, n), f)


# ---------------- TikTok search via yt-dlp is login-gated; use news about TikTok virality ----------------
def tiktok_viral():
    items = google_news("viral tiktok")
    for i in items:
        i["source"] = "TikTok viral (berita)"
    return items


def social_viral():
    """Viral topics across IG / FB / TikTok / X as reported by news (platforms have no public trend API)."""
    qs = ["viral media sosial", "viral instagram", "viral di facebook", "netizen ramai"]
    out, seen = [], set()
    for q in qs:
        try:
            for it in google_news(q):
                if it["title"] not in seen:
                    seen.add(it["title"]); it["source"] = "Viral sosmed · " + q.split()[-1]; out.append(it)
        except Exception:
            pass
    return sorted(out, key=lambda x: -x["ts"])[:60]


SOURCES = {
    "google_trends": ("Google Trends", lambda q: google_trends()),
    "google_news": ("Google News", lambda q: google_news(q)),
    "x": ("X / Twitter", lambda q: x_trends()),
    "social": ("Viral IG/FB/TikTok", lambda q: social_viral()),
    "tiktok": ("TikTok (berita)", lambda q: tiktok_viral()),
    "youtube": ("YouTube cari", lambda q: youtube_search(q or "viral hari ini indonesia")),
}


# ---------------- research text for a topic (feeds the LLM; reduces hallucination) ----------------
def article_text(url, limit=3500):
    try:
        r = _get(url)
        t = r.text
        t = re.sub(r"(?is)<(script|style|nav|footer|header|aside|form)[^>]*>.*?</\1>", " ", t)
        paras = [_strip(p) for p in re.findall(r"(?is)<p[^>]*>(.*?)</p>", t)]
        paras = [p for p in paras if len(p) > 60 and "cookie" not in p.lower()]
        return "\n".join(paras)[:limit]
    except Exception:
        return ""


def research(topic, extra_urls=(), max_articles=4):
    notes, urls = [], []
    try:
        from ddgs import DDGS
        res = DDGS().news(topic, region="id-id", max_results=10)
        for r in res:
            notes.append(f"- {r.get('title')} ({r.get('source')}, {str(r.get('date'))[:10]}): {r.get('body', '')[:300]}")
            urls.append(r.get("url"))
    except Exception as e:
        notes.append(f"(pencarian berita gagal: {e})")
    urls = list(dict.fromkeys([u for u in list(extra_urls) + urls if u and "news.google.com" not in u]))[:max_articles]
    with ThreadPoolExecutor(4) as ex:
        texts = list(ex.map(article_text, urls))
    body = "\n\n".join(f"[Artikel {i+1}] {u}\n{t}" for i, (u, t) in enumerate(zip(urls, texts)) if t)
    return {"notes": "\n".join(notes), "articles": body, "urls": urls}
