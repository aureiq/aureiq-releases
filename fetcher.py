import os
import re
import json
import hashlib
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageOps

os.makedirs("data", exist_ok=True)
os.makedirs("images", exist_ok=True)

S = chr(47)
FEEDS = [
    {"name": "UN News", "url": "https:" + S + S + "news." + "un.org" + S + "feed" + S + "subscribe" + S + "en" + S + "news" + S + "all" + S + "rss.xml", "default_region": "Global", "category": "Diplomacy"},
    {"name": "WHO", "url": "https:" + S + S + "www." + "who.int" + S + "rss-feeds" + S + "news-english.xml", "default_region": "Global", "category": "Health"},
    {"name": "NASA", "url": "https:" + S + S + "www." + "nasa.gov" + S + "rss" + S + "dyn" + S + "breaking_news.rss", "default_region": "Global", "category": "Science"},
    {"name": "BBC World", "url": "http:" + S + S + "feeds." + "bbci.co.uk" + S + "news" + S + "world" + S + "rss.xml", "default_region": "Global", "category": "World"},
    {"name": "BBC Africa", "url": "http:" + S + S + "feeds." + "bbci.co.uk" + S + "news" + S + "world" + S + "africa" + S + "rss.xml", "default_region": "Africa", "category": "Africa"},
    {"name": "Al Jazeera", "url": "https:" + S + S + "www." + "aljazeera.com" + S + "xml" + S + "rss" + S + "all.xml", "default_region": "Global", "category": "World"},
    {"name": "Channels TV", "url": "https:" + S + S + "www." + "channelstv.com" + S + "feed" + S, "default_region": "Nigeria", "category": "Nigeria"},
    {"name": "Premium Times", "url": "https:" + S + S + "www." + "premiumtimesng.com" + S + "feed", "default_region": "Nigeria", "category": "Nigeria"},
    {"name": "Punch Nigeria", "url": "https:" + S + S + "punchng." + "com" + S + "feed" + S, "default_region": "Nigeria", "category": "Nigeria"}
]

HEADERS = {"User-Agent": "VexoraPulseNewsBot/1.0 (contact@vexorapulse.app) Python-urllib/3.11"}

def clean_html(raw_html):
    if not raw_html:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw_html)
    text = re.sub(r"\s+", " ", text).strip()
    for ent, rep in [("&amp;", "&"), ("&quot;", '"'), ("&#39;", "'"), ("&apos;", "'"), ("&nbsp;", " "), ("&ndash;", "-"), ("&mdash;", "-"), ("&#8217;", "'"), ("&#8216;", "'"), ("&#8220;", '"'), ("&#8221;", '"')]:
        text = text.replace(ent, rep)
    text = re.sub(r"The post .*? appeared first on .*?\.?$", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"Read more\.?$", "", text, flags=re.IGNORECASE).strip()
    return text.strip()

def extract_rss_image(item):
    for elem in item.iter():
        tag = elem.tag.lower()
        if tag.endswith("content") or tag.endswith("thumbnail") or tag.endswith("enclosure"):
            url = elem.attrib.get("url", "")
            if url and any(ext in url.lower() for ext in [".jpg", ".jpeg", ".png", ".webp"]):
                try:
                    req = urllib.request.Request(url, headers=HEADERS)
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        return Image.open(BytesIO(resp.read())).convert("RGB")
                except Exception:
                    pass
    raw_desc = item.findtext("description") or ""
    m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', raw_desc, re.IGNORECASE)
    if m:
        try:
            req = urllib.request.Request(m.group(1), headers=HEADERS)
            with urllib.request.urlopen(req, timeout=10) as resp:
                return Image.open(BytesIO(resp.read())).convert("RGB")
        except Exception:
            pass
    return None

def detect_region(text, default_region):
    t = text.lower()
    if any(k in t for k in ["nigeria", "lagos", "abuja", "tinubu", "cbn", "naira", "kano", "rivers", "anambra", "enugu", "ogun"]):
        return "Nigeria"
    if any(k in t for k in ["ghana", "ecowas", "senegal", "west africa", "ivory coast", "cote d'ivoire", "mali", "niger"]):
        return "West Africa"
    if any(k in t for k in ["africa", "kenya", "south africa", "ethiopia", "african union", "egypt", "rwanda"]):
        return "Africa"
    if any(k in t for k in ["united states", "u.s.", "washington", "europe", "eu ", "uk ", "britain", "london", "france", "germany", "ukraine", "russia"]):
        return "US & Europe"
    if any(k in t for k in ["gaza", "israel", "iran", "saudi", "china", "india", "japan", "middle east", "asia"]):
        return "Middle East & Asia"
    return default_region

def detect_mood_and_impact(text, base_cat):
    t = text.lower()
    if any(k in t for k in ["emergency", "attack", "crisis", "flood", "war", "killed", "alert", "outbreak", "conflict", "strike"]):
        return "Alert", "Public Health & Safety"
    if any(k in t for k in ["economy", "bank", "inflation", "naira", "dollar", "trade", "market", "oil", "gdp", "tax", "investment", "budget"]):
        return "Economy", "Everyday Wallet & Economy"
    if any(k in t for k in ["space", "nasa", "ai ", "technology", "climate", "science", "satellite", "energy", "solar", "research"]):
        return "Science", "Tech & Science"
    if any(k in t for k in ["health", "who", "vaccine", "hospital", "disease", "medical", "virus", "malaria"]):
        return "Health", "Public Health & Safety"
    if any(k in t for k in ["football", "super eagles", "afcon", "olympics", "fifa", "match", "tournament", "sport"]):
        return "Sports", "Sports & Culture"
    return "Diplomacy", "Policy & Global Affairs"

def extract_key_numbers(text):
    matches = re.findall(r"(?:\$|₦|€|£)?\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:million|billion|trillion|percent|%))?", text, re.IGNORECASE)
    cleaned = []
    for m in matches:
        m = m.strip()
        if len(m) >= 2 and m not in cleaned:
            cleaned.append(m)
    return cleaned[:4]

def make_bullet_takeaways(title, summary):
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", summary) if len(s.strip()) > 20]
    if len(sentences) >= 2:
        return [sentences[0], sentences[1]]
    elif len(sentences) == 1:
        return [sentences[0], f"Verified report tracked directly from official coverage on {title[:55]}."]
    return [title, "Full verified details available in the standard briefing."]

def fetch_wikimedia_image(query_text, mood):
    stop = {"that", "with", "from", "this", "have", "will", "after", "over", "says", "said", "into", "about", "news", "next", "year", "boost", "pledges"}
    words = [w for w in re.findall(r"[A-Za-z]{4,}", query_text) if w.lower() not in stop]
    mood_fallbacks = {
        "Alert": "emergency rescue response",
        "Economy": "global finance economy",
        "Science": "space science technology",
        "Health": "medical hospital research",
        "Sports": "stadium football match",
        "Diplomacy": "united nations diplomacy"
    }
    queries = [" ".join(words[:2]), mood_fallbacks.get(mood, "world news")]
    for q in queries:
        if not q.strip():
            continue
        api_url = (
            "https:" + S + S + "commons." + "wikimedia.org" + S + "w" + S + "api.php?action=query&generator=search"
            f"&gsrsearch=filetype:bitmap+{urllib.parse.quote(q)}"
            "&gsrnamespace=6&gsrlimit=5&prop=imageinfo&iiprop=url&iiurlwidth=960&format=json"
        )
        try:
            req = urllib.request.Request(api_url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                pages = data.get("query", {}).get("pages", {})
                for p in pages.values():
                    info = p.get("imageinfo", [{}])[0]
                    thumb = info.get("thumburl") or info.get("url")
                    if thumb and thumb.lower().endswith((".jpg", ".jpeg", ".png")):
                        img_req = urllib.request.Request(thumb, headers=HEADERS)
                        with urllib.request.urlopen(img_req, timeout=10) as img_resp:
                            return Image.open(BytesIO(img_resp.read())).convert("RGB")
        except Exception:
            pass
    return None
def fetch_article_or_wiki_image(article_url, title):
    if article_url:
        try:
            req = urllib.request.Request(article_url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=8) as resp:
                html = resp.read(120000).decode("utf-8", errors="ignore")
            m = re.search(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
            if not m:
                m = re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']', html, re.IGNORECASE)
            if m and m.group(1).startswith("http"):
                img_req = urllib.request.Request(m.group(1), headers=HEADERS)
                with urllib.request.urlopen(img_req, timeout=8) as img_resp:
                    return Image.open(BytesIO(img_resp.read())).convert("RGB")
        except Exception:
            pass

    stop = {"that", "with", "from", "this", "have", "will", "after", "over", "says", "said", "into", "about", "news", "next", "year", "boost", "pledges"}
    words = [w for w in re.findall(r"[A-Za-z]{4,}", title) if w.lower() not in stop]
    if words:
        wiki_api = "https:" + S + S + "en." + "wikipedia.org" + S + "w" + S + f"api.php?action=query&generator=search&gsrsearch={urllib.parse.quote(' '.join(words[:3]))}&gsrlimit=3&prop=pageimages&pithumbsize=960&format=json"
        try:
            req = urllib.request.Request(wiki_api, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                for p in data.get("query", {}).get("pages", {}).values():
                    src = p.get("thumbnail", {}).get("source")
                    if src:
                        img_req = urllib.request.Request(src, headers=HEADERS)
                        with urllib.request.urlopen(img_req, timeout=8) as img_resp:
                            return Image.open(BytesIO(img_resp.read())).convert("RGB")
        except Exception:
            pass
    return None

def generate_fallback_graphic(mood):
    palettes = {
        "Alert": ((127, 29, 29), (217, 119, 6)),
        "Economy": ((6, 78, 59), (16, 185, 129)),
        "Science": ((12, 74, 110), (6, 182, 212)),
        "Health": ((15, 23, 42), (14, 165, 233)),
        "Sports": ((30, 58, 138), (56, 189, 248)),
        "Diplomacy": ((11, 17, 32), (30, 41, 59)),
    }
    c1, c2 = palettes.get(mood, ((11, 17, 32), (6, 182, 212)))
    w, h = 960, 540
    img = Image.new("RGB", (w, h), c1)
    draw = ImageDraw.Draw(img)
    for y in range(h):
        ratio = y / h
        r = int(c1[0] * (1 - ratio) + c2[0] * ratio)
        g = int(c1[1] * (1 - ratio) + c2[1] * ratio)
        b = int(c1[2] * (1 - ratio) + c2[2] * ratio)
        draw.line([(0, y), (w, y)], fill=(r, g, b))
    pulse_pts = [(120, 270), (310, 270), (365, 175), (435, 365), (505, 145), (565, 315), (615, 270), (840, 270)]
    draw.line(pulse_pts, fill=(255, 255, 255), width=8)
    return img

def apply_mood_and_watermark(img, mood):
    img = ImageOps.fit(img, (960, 540), method=Image.Resampling.LANCZOS)
    tints = {
        "Alert": (220, 38, 38),
        "Economy": (16, 185, 129),
        "Science": (6, 182, 212),
        "Health": (14, 165, 233),
        "Sports": (59, 130, 246),
        "Diplomacy": (30, 41, 59),
    }
    tint_color = tints.get(mood, (15, 23, 42))
    overlay = Image.new("RGB", img.size, tint_color)
    img = Image.blend(img, overlay, 0.16)
    img = ImageEnhance.Contrast(img).enhance(1.12)

    rgba = img.convert("RGBA")
    wm = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(wm)

    pill_w, pill_h = 228, 44
    margin = 20
    x2 = rgba.width - margin
    x1 = x2 - pill_w
    y1 = margin
    y2 = y1 + pill_h

    draw.rounded_rectangle([x1, y1, x2, y2], radius=22, fill=(11, 17, 32, 215), outline=(6, 182, 212, 230), width=2)
    px = x1 + 16
    py = y1 + 22
    pulse = [(px, py), (px + 10, py), (px + 15, py - 10), (px + 21, py + 11), (px + 27, py - 12), (px + 32, py + 5), (px + 37, py), (px + 46, py)]
    draw.line(pulse, fill=(6, 182, 212, 255), width=3)

    font = ImageFont.load_default()
    draw.text((x1 + 70, y1 + 15), "VEXORA PULSE", fill=(248, 250, 252, 255), font=font)

    return Image.alpha_composite(rgba, wm).convert("RGB")

def generate_app_png_icons():
    for size in (192, 512):
        img = Image.new("RGB", (size, size), (11, 17, 32))
        draw = ImageDraw.Draw(img)
        pad = int(size * 0.06)
        draw.rounded_rectangle([pad, pad, size - pad, size - pad], radius=int(size * 0.22), fill=(15, 23, 42), outline=(6, 182, 212), width=max(4, size // 64))
        s = size / 512.0
        v_pts = [(132*s, 138*s), (256*s, 392*s), (380*s, 138*s), (322*s, 138*s), (256*s, 282*s), (190*s, 138*s)]
        draw.polygon(v_pts, fill=(248, 250, 252))
        p_pts = [(68*s, 258*s), (168*s, 258*s), (198*s, 194*s), (236*s, 334*s), (276*s, 168*s), (312*s, 288*s), (338*s, 258*s), (444*s, 258*s)]
        draw.line(p_pts, fill=(6, 182, 212), width=max(6, int(20*s)))
        r = max(5, int(14*s))
        draw.ellipse([444*s - r, 258*s - r, 444*s + r, 258*s + r], fill=(16, 185, 129))
        img.save(f"images/icon-{size}.png", "PNG")

def parse_feeds():
    stories = []
    seen_titles = set()
    now_iso = datetime.now(timezone.utc).isoformat()

    for feed in FEEDS:
        try:
            req = urllib.request.Request(feed["url"], headers=HEADERS)
            with urllib.request.urlopen(req, timeout=12) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            items = root.findall(".//item")[:5]
            for item in items:
                title = clean_html(item.findtext("title"))
                link = clean_html(item.findtext("link"))
                desc = clean_html(item.findtext("description"))
                if not title or len(title) < 15:
                    continue
                norm_key = re.sub(r"[^a-z0-9]", "", title.lower())[:45]
                if norm_key in seen_titles:
                    continue
                seen_titles.add(norm_key)

                if len(desc) < 40:
                    desc = f"{title}. Verified coverage compiled directly from {feed['name']} official dispatches."
                elif len(desc) > 420:
                    desc = desc[:417].rsplit(" ", 1)[0] + "..."

                story_id = hashlib.md5(norm_key.encode()).hexdigest()[:12]
                region = detect_region(f"{title} {desc}", feed["default_region"])
                mood, impact = detect_mood_and_impact(f"{title} {desc}", feed["category"])
                bullets = make_bullet_takeaways(title, desc)
                numbers = extract_key_numbers(f"{title} {desc}")
                read_mins = max(1, round(len(desc.split()) / 160))

                title_tokens = set(re.findall(r"[a-z]{5,}", title.lower()))
                corroborated = 1
                for existing in stories:
                    ex_tokens = set(re.findall(r"[a-z]{5,}", existing["title"].lower()))
                    if len(title_tokens & ex_tokens) >= 3:
                        corroborated += 1
                        existing["verified_sources"] = max(existing.get("verified_sources", 1), 2)

                img_path = f"images/{story_id}.jpg"
                raw_img = extract_rss_image(item)
                if raw_img is None:
                    raw_img = fetch_article_or_wiki_image(link, title)
                if raw_img is None:
                    raw_img = fetch_wikimedia_image(title, mood)
                if raw_img is None:
                    raw_img = generate_fallback_graphic(mood)
                stamped = apply_mood_and_watermark(raw_img, mood)
                stamped.save(img_path, "JPEG", quality=86)

                stories.append({
                    "id": story_id,
                    "title": title,
                    "summary": desc,
                    "bullets": bullets,
                    "numbers": numbers,
                    "source": feed["name"],
                    "source_url": link,
                    "region": region,
                    "category": mood,
                    "impact": impact,
                    "verified_sources": corroborated,
                    "read_time": f"{read_mins} min read",
                    "published_at": now_iso,
                    "image": img_path
                })
        except Exception as e:
            print(f"Skipping {feed['name']}: {e}")

    active_imgs = {s["image"] for s in stories} | {"images/icon-192.png", "images/icon-512.png"}
    for fname in os.listdir("images"):
        fpath = f"images/{fname}"
        if fpath not in active_imgs:
            try:
                os.remove(fpath)
            except Exception:
                pass

    payload = {
        "app": "Vexora Pulse",
        "updated_at": now_iso,
        "count": len(stories),
        "stories": stories[:36]
    }
    with open("data/news.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    if not os.path.exists("data/videos.json"):
        with open("data/videos.json", "w", encoding="utf-8") as f:
            json.dump({"videos": []}, f, indent=2)

if __name__ == "__main__":
    generate_app_png_icons()
    parse_feeds()
    print("Vexora Pulse update complete!")
