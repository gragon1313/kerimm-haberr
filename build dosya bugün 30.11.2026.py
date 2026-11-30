import re, html, time, calendar, os, socket
from datetime import datetime, timedelta, timezone
import feedparser
from deep_translator import GoogleTranslator

socket.setdefaulttimeout(20)
feedparser.USER_AGENT = "Mozilla/5.0 (compatible; HaberSitesiBot/1.0)"

SITE_NAME = "Doğrulanmış Haber"
MIN_SOURCES = 2      # bir haber en az kaç bağımsız kaynakta çıkmalı
MAX_PER_CAT = 12     # kategori başına en fazla haber
MAX_AGE_H = 36       # kaç saat öncesine kadar haberler alınsın
SIM = 0.30           # haber eşleştirme hassasiyeti (düşük = daha çok birleştirir)

# (adres, kategori adı, {kaynak: (rss adresi, dil)})
CATS = [
    ("dunya", "Dünya", {
        "BBC": ("http://feeds.bbci.co.uk/news/world/rss.xml", "en"),
        "Al Jazeera": ("https://www.aljazeera.com/xml/rss/all.xml", "en"),
        "DW": ("https://rss.dw.com/rdf/rss-en-world", "en"),
        "The Guardian": ("https://www.theguardian.com/world/rss", "en"),
        "NPR": ("https://feeds.npr.org/1004/rss.xml", "en"),
        "France 24": ("https://www.france24.com/en/rss", "en")}),
    ("turkiye", "Türkiye", {
        "BBC Türkçe": ("https://feeds.bbci.co.uk/turkce/rss.xml", "tr"),
        "DW Türkçe": ("https://rss.dw.com/rdf/rss-tr-all", "tr"),
        "TRT Haber": ("https://www.trthaber.com/manset.rss", "tr"),
        "Anadolu Ajansı": ("https://www.aa.com.tr/tr/rss/default?cat=guncel", "tr"),
        "Euronews": ("https://tr.euronews.com/rss", "tr")}),
    ("ekonomi", "Ekonomi", {
        "BBC": ("http://feeds.bbci.co.uk/news/business/rss.xml", "en"),
        "The Guardian": ("https://www.theguardian.com/uk/business/rss", "en"),
        "NPR": ("https://feeds.npr.org/1017/rss.xml", "en"),
        "CNBC": ("https://www.cnbc.com/id/100003114/device/rss/rss.html", "en")}),
    ("teknoloji", "Teknoloji", {
        "BBC": ("http://feeds.bbci.co.uk/news/technology/rss.xml", "en"),
        "The Guardian": ("https://www.theguardian.com/technology/rss", "en"),
        "NPR": ("https://feeds.npr.org/1019/rss.xml", "en"),
        "Ars Technica": ("http://feeds.arstechnica.com/arstechnica/index", "en")}),
    ("bilim", "Bilim", {
        "BBC": ("http://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "en"),
        "The Guardian": ("https://www.theguardian.com/science/rss", "en"),
        "NPR": ("https://feeds.npr.org/1007/rss.xml", "en")}),
    ("saglik", "Sağlık", {
        "BBC": ("http://feeds.bbci.co.uk/news/health/rss.xml", "en"),
        "The Guardian": ("https://www.theguardian.com/society/health/rss", "en"),
        "NPR": ("https://feeds.npr.org/1128/rss.xml", "en")}),
    ("spor", "Spor", {
        "BBC": ("http://feeds.bbci.co.uk/sport/rss.xml", "en"),
        "The Guardian": ("https://www.theguardian.com/sport/rss", "en"),
        "ESPN": ("https://www.espn.com/espn/rss/news", "en")}),
]

STOP = set("""the a an of in on at to for and or with as by from is are was were be has have had says say said after
over new us it its his her their will not no into than that this amid more ve bir bu için ile de da en çok daha gibi
olarak sonra ancak ama ise veya her şu o ne var yok""".split())
TZ = timezone(timedelta(hours=3))
esc = html.escape


def tokens(t):
    return {w for w in re.findall(r"\w+", t.lower()) if w not in STOP and len(w) > 2}


def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(s or ""))).strip()


def image_of(e):
    for k in ("media_thumbnail", "media_content"):
        v = e.get(k)
        if v and v[0].get("url", "").startswith("http"):
            return v[0]["url"]
    for l in e.get("links", []):
        if l.get("type", "").startswith("image") and l.get("href", "").startswith("http"):
            return l["href"]
    m = re.search(r'<img[^>]+src="(https?://[^"]+)"', e.get("summary", "") or "")
    return m.group(1) if m else ""


def translate(text):
    if not text:
        return ""
    try:
        time.sleep(0.15)
        return GoogleTranslator(source="auto", target="tr").translate(text[:450]) or text
    except Exception as ex:
        print("çeviri hatası:", ex)
        return text


def fetch(feeds):
    items, now = [], time.time()
    for src, (url, lang) in feeds.items():
        try:
            feed = feedparser.parse(url)
        except Exception as ex:
            print("feed hatası", src, ex)
            continue
        print(src, len(feed.entries), "kayıt")
        for e in feed.entries[:40]:
            ts = e.get("published_parsed") or e.get("updated_parsed")
            ts = calendar.timegm(ts) if ts else now
            if now - ts > MAX_AGE_H * 3600:
                continue
            title, summ = clean(e.get("title")), clean(e.get("summary"))[:320]
            items.append({"src": src, "lang": lang, "title": title, "sum": summ, "link": e.get("link", ""),
                          "ts": ts, "img": image_of(e), "tok": tokens(title + " " + summ[:150])})
    return items


def cluster(items):
    clusters = []
    for it in sorted(items, key=lambda x: -x["ts"]):
        best, score = None, 0
        for c in clusters:
            if it["src"] in c["srcs"]:
                continue
            u = it["tok"] | c["tok"]
            j = len(it["tok"] & c["tok"]) / len(u) if u else 0
            if j > score:
                best, score = c, j
        if best and score >= SIM:
            best["items"].append(it); best["srcs"].add(it["src"]); best["tok"] |= it["tok"]
        else:
            clusters.append({"items": [it], "srcs": {it["src"]}, "tok": set(it["tok"])})
    ok = [c for c in clusters if len(c["srcs"]) >= MIN_SOURCES]
    ok.sort(key=lambda c: (-len(c["srcs"]), -max(i["ts"] for i in c["items"])))
    return ok


def build_cat(slug, name, feeds):
    stories = []
    for c in cluster(fetch(feeds))[:MAX_PER_CAT]:
        best = max(c["items"], key=lambda i: len(i["sum"]))
        t, s = best["title"], best["sum"]
        if best["lang"] != "tr":
            t, s = translate(t), translate(s)
        if s.strip().lower() == t.strip().lower():
            s = ""
        stories.append({"baslik": t, "ozet": s, "items": c["items"], "srcs": c["srcs"], "cat": name, "slug": slug,
                        "ts": max(i["ts"] for i in c["items"]), "img": next((i["img"] for i in c["items"] if i["img"]), "")})
    return stories


def ago(ts):
    d = int(time.time() - ts)
    if d < 3600:
        return f"{max(d // 60, 1)} dk önce"
    return f"{d // 3600} sa önce" if d < 86400 else f"{d // 86400} gün önce"


CSS = """:root{--bg:#f5f4ef;--fg:#1a1a1a;--mut:#6b6b6b;--card:#fff;--bd:#e2dfd6;--ac:#b3261e;--ok:#1b7a3d}
@media(prefers-color-scheme:dark){:root{--bg:#121212;--fg:#ececec;--mut:#9b9b9b;--card:#1c1c1c;--bd:#303030;--ac:#ff6b60;--ok:#5fd38a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
a{color:inherit;text-decoration:none}.wrap{max-width:1100px;margin:0 auto;padding:0 16px}
header{background:var(--card);border-bottom:1px solid var(--bd);position:sticky;top:0;z-index:5}
.top{display:flex;gap:12px;align-items:center;justify-content:space-between;padding:12px 0;flex-wrap:wrap}
.logo{font:800 1.5rem Georgia,serif}.logo b{color:var(--ac)}.upd{font-size:12px;color:var(--mut)}
#q{padding:8px 12px;border:1px solid var(--bd);border-radius:20px;background:var(--bg);color:var(--fg);min-width:200px}
nav{display:flex;gap:4px;overflow-x:auto;padding-bottom:8px}
nav a{padding:6px 12px;border-radius:16px;white-space:nowrap;font-size:14px;font-weight:600}
nav a:hover,nav a.on{background:var(--ac);color:#fff}
main{padding:20px 0 40px}h2.sec{font:800 1.3rem Georgia,serif;border-left:4px solid var(--ac);padding-left:10px;margin:32px 0 14px;display:flex;justify-content:space-between;align-items:baseline}
h2.sec a{font:600 13px system-ui;color:var(--ac)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:16px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:10px;overflow:hidden;display:flex;flex-direction:column}
.card img{width:100%;aspect-ratio:16/9;object-fit:cover;background:var(--bd)}.body{padding:12px 14px 14px}
.meta{display:flex;gap:10px;flex-wrap:wrap;font-size:12px;color:var(--mut);margin-bottom:6px}
.cat{color:var(--ac);font-weight:700;text-transform:uppercase}.ver{color:var(--ok);font-weight:700}
.card h3{margin:0 0 6px;font:700 1.05rem/1.3 Georgia,serif}.card p{margin:0 0 8px;font-size:14px;color:var(--mut)}
.src{font-size:12px;display:flex;gap:6px;flex-wrap:wrap}.src a{border:1px solid var(--bd);border-radius:10px;padding:1px 8px}
.src a:hover{border-color:var(--ac);color:var(--ac)}
.hero{display:grid;grid-template-columns:2fr 1fr;gap:16px}.big h3{font-size:1.6rem}.big p{font-size:16px}
.side{background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:14px}
.side h4{margin:0 0 10px;font-size:13px;text-transform:uppercase;color:var(--ac)}
.side li{list-style:none;padding:9px 0;border-top:1px solid var(--bd);font-weight:600;font-size:14px}.side ul{margin:0;padding:0}
.side li:first-child{border-top:0}.side small{display:block;color:var(--mut);font-weight:400}
.empty,.about{background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:18px}
footer{border-top:1px solid var(--bd);padding:20px 0;color:var(--mut);font-size:13px}
@media(max-width:760px){.hero{grid-template-columns:1fr}#q{width:100%}}"""

JS = """const q=document.getElementById('q');q&&q.addEventListener('input',()=>{const v=q.value.toLowerCase().trim();
document.querySelectorAll('.card').forEach(c=>{c.style.display=!v||c.dataset.t.includes(v)?'':'none'})});"""


def card(s, big=False):
    img = (f'<img src="{esc(s["img"])}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">'
           if s["img"] else "")
    links = "".join(f'<a href="{esc(i["link"])}" target="_blank" rel="noopener">{esc(i["src"])} ↗</a>' for i in s["items"])
    p = f'<p>{esc(s["ozet"])}</p>' if s["ozet"] else ""
    return (f'<article class="card{" big" if big else ""}" data-t="{esc((s["baslik"] + " " + s["ozet"]).lower())}">{img}'
            f'<div class="body"><div class="meta"><span class="cat">{esc(s["cat"])}</span>'
            f'<span class="ver">✔ {len(s["srcs"])} kaynakta doğrulandı</span><span>{ago(s["ts"])}</span></div>'
            f'<h3>{esc(s["baslik"])}</h3>{p}<div class="src">{links}</div></div></article>')


def page(title, active, body, stamp):
    nav = '<a href="index.html" class="%s">Ana Sayfa</a>' % ("on" if active == "index" else "")
    nav += "".join(f'<a href="{sl}.html" class="{"on" if active == sl else ""}">{nm}</a>' for sl, nm, _ in CATS)
    nav += f'<a href="hakkinda.html" class="{"on" if active == "hakkinda" else ""}">Nasıl doğrulanıyor?</a>'
    return (f'<!doctype html><html lang="tr"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta http-equiv="refresh" content="900"><title>{esc(title)} · {SITE_NAME}</title><style>{CSS}</style></head><body>'
            f'<header><div class="wrap"><div class="top"><a class="logo" href="index.html">{SITE_NAME.split()[0]} <b>{SITE_NAME.split()[1]}</b></a>'
            f'<span class="upd">Son güncelleme: {stamp} (TSİ)</span><input id="q" type="search" placeholder="Haberlerde ara..."></div>'
            f'<nav>{nav}</nav></div></header><main class="wrap">{body}</main>'
            f'<footer><div class="wrap">Başlık ve özetler kaynaklardan otomatik üretilir/çevrilir. Her haber en az {MIN_SOURCES} '
            f'bağımsız kaynakta yayınlandığında gösterilir. Ayrıntı için kaynak bağlantılarına bakın.</div></footer>'
            f'<script>{JS}</script></body></html>')


def main():
    stamp = datetime.now(TZ).strftime("%d.%m.%Y %H:%M")
    data = {slug: build_cat(slug, name, feeds) for slug, name, feeds in CATS}
    os.makedirs("site", exist_ok=True)
    allst = sorted((s for v in data.values() for s in v), key=lambda s: (-len(s["srcs"]), -s["ts"]))

    # ana sayfa
    if allst:
        top5 = allst[:6]
        hero = next((s for s in top5 if s["img"]), top5[0])
        rest = [s for s in allst if s is not hero][:5]
        side = "".join(f'<li>{esc(s["baslik"])}<small>{esc(s["cat"])} · {len(s["srcs"])} kaynak · {ago(s["ts"])}</small></li>' for s in rest)
        body = f'<div class="hero">{card(hero, True)}<aside class="side"><h4>En çok kaynakta çıkanlar</h4><ul>{side}</ul></aside></div>'
    else:
        body = '<div class="empty">Şu an doğrulanmış haber bulunamadı. Bir sonraki güncellemede tekrar denenecek.</div>'
    for slug, name, _ in CATS:
        if data[slug]:
            body += (f'<h2 class="sec">{name}<a href="{slug}.html">Tümünü gör →</a></h2>'
                     f'<div class="grid">{"".join(card(s) for s in data[slug][:4])}</div>')
    open("site/index.html", "w", encoding="utf-8").write(page("Ana Sayfa", "index", body, stamp))

    # kategori sayfaları
    for slug, name, _ in CATS:
        b = f'<h2 class="sec">{name}</h2>'
        b += (f'<div class="grid">{"".join(card(s) for s in data[slug])}</div>' if data[slug]
              else '<div class="empty">Bu kategoride şu an doğrulanmış haber yok.</div>')
        open(f"site/{slug}.html", "w", encoding="utf-8").write(page(name, slug, b, stamp))

    # hakkında
    lst = "".join(f"<li><b>{nm}:</b> {', '.join(f.keys())}</li>" for _, nm, f in CATS)
    about = (f'<h2 class="sec">Nasıl doğrulanıyor?</h2><div class="about"><p>Bu site haber üretmez; dünyanın güvenilir haber '
             f'kuruluşlarının RSS akışlarını her saat tarar. Aynı olayı anlatan haberler kelime benzerliğiyle eşleştirilir. '
             f'<b>Bir haber yalnızca en az {MIN_SOURCES} bağımsız kaynakta yer alırsa yayınlanır.</b> Başlık ve özet, '
             f'en ayrıntılı kaynaktan alınır, gerekirse otomatik Türkçeye çevrilir. Her kartın altında orijinal haber bağlantıları vardır.</p>'
             f'<p>Sınırlar: Eşleştirme otomatiktir ve hata yapabilir; makine çevirisi kusurlu olabilir. "Doğrulandı" etiketi, '
             f'haberin birden fazla kaynakta çıktığını gösterir, kesin doğruluk garantisi değildir.</p><h4>Kaynaklar</h4><ul>{lst}</ul></div>')
    open("site/hakkinda.html", "w", encoding="utf-8").write(page("Nasıl doğrulanıyor?", "hakkinda", about, stamp))
    print("toplam", len(allst), "haber yazıldı")


if __name__ == "__main__":
    main()
