"""Resmi havacılık yayın sayfalarını tarar, yeni sayıları data.json'a ekler ve mail atar.

Tarama Python standart kütüphanesiyle çalışır (Türkçe özet için isteğe bağlı: anthropic paketi).
Ortam değişkenleri:
  GMAIL_USER, GMAIL_APP_PASSWORD, MAIL_TO  (mail için; yoksa mail atlanır)
  ANTHROPIC_API_KEY                         (isteğe bağlı; yeni kayıtlara Türkçe özet)
  SITE_URL                                  (isteğe bağlı; yoksa GitHub Pages adresi)
"""
import datetime
import html
import json
import os
import re
import smtplib
import ssl
import sys
import time
from email.message import EmailMessage
from urllib.error import HTTPError
from urllib.parse import quote, urljoin, urldefrag
from urllib.request import Request, urlopen

from enrich import enrich

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
MAX_NEW = 8  # bir kaynakta bundan fazla "yeni" çıkarsa sayfa yapısı değişmiş say, mail atma

ORG_NAMES = {"FAA": "FAA", "ICAO": "ICAO", "EASA": "EASA",
             "EUROCONTROL": "EUROCONTROL", "FSF": "Flight Safety Foundation",
             "AAIB": "AAIB (İngiltere)", "BEA": "BEA (Fransa)", "TSB": "TSB (Kanada)",
             "NASA": "NASA", "NTSB": "NTSB (ABD)", "UEIM": "UEİM (Türkiye)", "SHGM": "SHGM (Türkiye)",
             "CHIRP": "CHIRP (İngiltere)", "IATA": "IATA", "SUST": "SUST (İsviçre)", "TAIC": "TAIC (Yeni Zelanda)"}

# kind="links": sayfadaki <a> bağlantıları, href veya metin desenine uyanlar
# kind="easa_sib": EASA bülten tablosu, sadece EASA'nın kendi YYYY-NN serisi
SOURCES = [
    dict(id="faa-safety-briefing", org="FAA", pub="FAA Safety Briefing", kind="links",
         url="https://www.faa.gov/newsroom/safety-briefing/archived-faa-safety-briefing-magazine-issues",
         href=r"/newsroom/safety-briefing/[a-z0-9-]*issue-faa-safety-briefing-magazine/?$"),
    dict(id="easa-sib", org="EASA", pub="Safety Information Bulletin", kind="easa_sib",
         url="https://ad.easa.europa.eu/sib-docs/page-1"),
    dict(id="easa-asr", org="EASA", pub="Annual Safety Review", kind="links",
         url="https://www.easa.europa.eu/en/document-library/general-publications/annual-safety-review",
         href=r"/annual-safety-review-\d{4}/?$", text=r"^Annual Safety Review \d{4}$"),
    dict(id="easa-asrr", org="EASA", pub="Annual Safety Recommendations Review", kind="links",
         url="https://www.easa.europa.eu/en/document-library/general-publications/annual-safety-recommendations-review",
         href=r"/annual-safety-recommendations-review-\d{4}/?$",
         text=r"^Annual Safety Recommendations Review \d{4}$"),
    dict(id="icao-journal", org="ICAO", pub="ICAO Journal", kind="links",
         url="https://www.icao.int/publications/icao-journal",
         href=r"/publications/no-[0-9-]+/?$",
         textpat=r"No\.\s*\d+\s+([A-Z0-9][A-Z0-9,'’&:\-]*(?:\s+[A-Z0-9][A-Z0-9,'’&:\-]*)+)(?=\s+[A-Z]?[a-z]|\s*$)", title_fmt="ICAO Journal: {0}",
         url_fmt="https://www.icao.int/publications/icao-journal?issue={0}"),
    dict(id="hindsight", org="EUROCONTROL", pub="HindSight", kind="links",
         url="https://skybrary.aero/articles/hindsight-eurocontrol",
         extra_urls=["https://www.eurocontrol.int/keyword/activity/safety"],
         href=r"(hindsight-?\d+|/publication/hindsight-)", text=r"^Hind[Ss]ight\s*\d+",
         textpat=r"Hind[Ss]ight\s*(\d{2,3})\b", title_fmt="HindSight {0}",
         url_fmt="https://skybrary.aero/articles/hindsight-{0}"),
    dict(id="aerosafety-world", org="FSF", pub="AeroSafety World", kind="links",
         url="https://flightsafety.org/aerosafety-world/past-issues/",
         href=r"(aerosafety|asw)[^\s]*20\d\d"),
    dict(id="aaib-api", org="AAIB", pub="AAIB Investigation Report", kind="aaib", max=40,
         url="https://www.gov.uk/api/search.json?filter_document_type=aaib_report&order=-public_timestamp&count=100"
             "&fields=title,link,public_timestamp,description,date_of_occurrence"),
    dict(id="bea-notified", org="BEA", pub="BEA Notified Event", kind="bea", max=30,
         url="https://bea.aero/en/investigation-reports/notified-events/",
         href=r"/investigation-reports/notified-events/detail/[a-z0-9-]+$"),
    dict(id="tsb-table", org="TSB", pub="TSB Investigation Report", kind="tsb", max=30,
         url="https://www.tsb.gc.ca/eng/rapports-reports/aviation/index.html"),
    dict(id="asrs-callback", org="NASA", pub="ASRS CALLBACK", kind="links",
         url="https://asrs.arc.nasa.gov/publications/callback.html",
         href=r"/callback/cb_(\d+)\.html$", title_fmt="ASRS CALLBACK No. {0}", details="asrs"),
    # NTSB rapor listesi SharePoint'te; sayfa JS ile yüklendiği için listenin veri API'si (Atom) okunur
    dict(id="ntsb-aviation", org="NTSB", pub="NTSB Aviation Investigation Report", kind="ntsb_api",
         url="https://www.ntsb.gov/investigations/AccidentReports/_api/web/lists/getbytitle('Reports')/items"
             "?%24filter=startswith(NTSBReportNumber,'AIR')&%24orderby=Report_x0020_Date_x0020_Adopted%20desc&%24top=50"),
    dict(id="ueim-hava", org="UEIM", pub="UEİM Hava Aracı Raporu", kind="ueim",
         url="https://ulasimemniyeti.uab.gov.tr/ana-menu/hava-araci/"),
    dict(id="shgm-bulten", org="SHGM", pub="SHGM Emniyet Bülteni", kind="shgm",
         url="https://mevzuat.shgm.gov.tr/index.php/emniyet-bulteni-2/"),
    dict(id="faa-safo", org="FAA", pub="SAFO", kind="safo",
         url="https://www.faa.gov/other_visit/aviation_industry/airline_operators/airline_safety/safo/all_safos"),
    dict(id="chirp-feedback", org="CHIRP", pub="CHIRP FEEDBACK", kind="chirp",
         url="https://chirp.co.uk/wp-json/wp/v2/newsletter?per_page=50&_fields=date,link,title,class_list"),
    dict(id="iata-safety-report", org="IATA", pub="IATA Safety Report", kind="iata",
         url="https://www.iata.org/en/publications/safety-report/"),
    dict(id="sust-aviation", org="SUST", pub="SUST Investigation Report", kind="sust", max=20,
         url="https://www.sust-stsb.admin.ch/api/aviation/investigations/report/?ordering=-publication_date"),
    dict(id="taic-aviation", org="TAIC", pub="TAIC Inquiry", kind="taic",
         url="https://www.taic.org.nz/inquiries-recommendations?sort_by=latest",
         extra_urls=["https://www.taic.org.nz/inquiries-recommendations?sort_by=latest&page=1"]),
]

A_TAG_RE = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)
HREF_RE = re.compile(r"href\s*=\s*[\"']([^\"']+)[\"']", re.I)
TITLE_ATTR_RE = re.compile(r"\btitle\s*=\s*[\"']([^\"']+)[\"']", re.I)
A_RE = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.S | re.I)
TR_RE = re.compile(r"<tr\b.*?</tr>", re.S | re.I)
TD_RE = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.S | re.I)


def fetch(url):
    req = Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.8",
                                "Accept-Language": "en-US,en;q=0.8"})
    for wait in (5, 15, None):  # geçici bağlantı hatalarında iki kez daha dene; 4xx yanıtta deneme
        try:
            with urlopen(req, timeout=45) as r:
                return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
        except HTTPError as e:
            if wait is None or e.code < 500:
                raise
        except OSError:
            if wait is None:
                raise
        time.sleep(wait)


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def norm(url):
    return urldefrag(url)[0].rstrip("/")


def scan_links(src, page):
    found = {}
    for attrs, inner in A_TAG_RE.findall(page):
        hm = HREF_RE.search(attrs)
        if not hm:
            continue
        url = norm(urljoin(src["url"], html.unescape(hm.group(1))))
        tm = TITLE_ATTR_RE.search(attrs)
        title = clean(inner) or (clean(tm.group(1)) if tm else "")
        m = re.search(src["href"], url, re.I) if src.get("href") else None
        ok = bool(m)
        ok = ok or bool(src.get("text") and re.search(src["text"], title))
        if not ok or url == norm(src["url"]):
            continue
        if m and m.groups() and src.get("title_fmt"):
            title = src["title_fmt"].format(*m.groups())
        if len(title) > len(found.get(url, {}).get("title", "")):
            found[url] = {"key": url, "title": title or url.rsplit("/", 1)[-1], "url": url, "date": None}
    if not found and src.get("textpat"):  # bağlantı yoksa sayfa metnindeki adlardan tanı
        for m in re.finditer(src["textpat"], clean(page)):
            name = m.group(1).strip()
            key = "text:" + name
            found[key] = {"key": key, "title": src.get("title_fmt", "{0}").format(name),
                          "url": src.get("url_fmt", src["url"]).format(quote(name)), "date": None}
    return list(found.values())


def scan_easa_sib(src, page):
    out = []
    for row in TR_RE.findall(page):
        cells = [clean(c) for c in TD_RE.findall(row)]
        num = next((c for c in cells if re.fullmatch(r"\d{4}-\d{2}(R\d+)?", c)), None)
        date = next((c for c in cells if re.fullmatch(r"\d{4}-\d{2}-\d{2}", c)), None)
        if not num or not date:
            continue
        rest = [c for c in cells if c not in (num, date)]
        subject = max(rest, key=len) if rest else ""
        link = next((h for h, _ in A_RE.findall(row) if "/blob/" in h), None)
        url = urljoin(src["url"], html.unescape(link)) if link else urljoin(src["url"], "/ad/" + num)
        out.append({"key": "SIB " + num, "title": f"SIB {num}: {subject}".strip(": "),
                    "url": url, "date": date})
    return out


def scan_ntsb(src, page):
    out = []
    for entry in re.findall(r"<entry\b.*?</entry>", page, re.S):
        f = {k: html.unescape(v) for k, v in re.findall(r"<d:(\w+)[^>]*>([^<]*)</d:\1>", entry)}
        num = f.get("NTSBReportNumber", "").strip()
        if not num:
            continue
        title = re.sub(r"\s+", " ", f.get("Title", "")).strip()
        date = f.get("Report_x0020_Date_x0020_Adopted", "")[:10] or None
        pdf = "https://www.ntsb.gov/investigations/AccidentReports/Reports/" + num.replace("-", "") + ".pdf"
        out.append({"key": num, "title": f"{title} ({num})", "url": pdf, "date": date})
    return out


def dmy(s):
    m = re.search(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", s or "")
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else None


def scan_aaib(src, page):
    return [{"key": r["link"], "title": r["title"], "url": "https://www.gov.uk" + r["link"],
             "date": r["public_timestamp"][:10], "event": r.get("date_of_occurrence"), "desc": r.get("description", "")}
            for r in json.loads(page)["results"]]


def scan_bea(src, page):
    out = scan_links(src, page)
    for it in out:  # bildirim listesinde yayın tarihi yok; başlıktaki olay tarihi kullanılır
        it["date"] = it["event"] = dmy(it["title"])
    return out


def scan_tsb(src, page):
    out = []
    for row in TR_RE.findall(page):
        c = TD_RE.findall(row)
        a = A_RE.search(row)
        if len(c) < 5 or not a or "/aviation/" not in a.group(1):
            continue
        event, rel = (re.search(r'datetime="(\d{4}-\d\d-\d\d)', x) for x in (c[2], c[4]))
        event, rel = event and event.group(1), rel and rel.group(1)
        lines = [clean(x) for x in re.split(r"<br\s*/?>|</p>|</strong>", c[3])]
        num = clean(a.group(2))
        # rapor yayımlanınca anahtar değişir, kayıt güncellenir ve yeniden bildirilir
        lines = [x for x in lines if x]
        craft = next((x for x in lines[1:] if re.search(r"\bC-", x)), "")
        title = f"TSB {num}: " + ", ".join(x for x in (lines[0] if lines else "", craft) if x)
        out.append({"key": num + (" rapor" if rel else ""), "title": title.rstrip(": "), "url": norm(urljoin(src["url"], a.group(1))),
                    "date": rel or event, "event": event, "desc": " · ".join(lines),
                    "note": "" if rel else "Soruşturma sürüyor; tarih olay tarihi"})
    return out


def scan_ueim(src, page):
    out = []
    for m in re.finditer(r'<a href="(/media/[^"]+)" title="([^"]+)"', page):
        title = clean(m.group(2))
        dates = [dmy(x) for x in re.findall(r"\d{1,2}[./]\d{1,2}[./]\d{4}", title)]
        name = re.sub(r"^[\d./\s\u2013\u2014-]+/\s*", "", title)
        url = urljoin(src["url"], m.group(1))
        event = dates[1] if len(dates) > 1 else None
        parts = [x.strip() for x in re.split(r"\s+/\s+", name)]
        item = {"key": url, "title": name or title, "url": url, "date": dates[0] if dates else None, "event": event}
        if len(parts) >= 3 and event:
            kind = {"KAZA": "Kaza", "CİDDİ OLAY": "Ciddi olay", "OLAY": "Olay"}.get(parts[-1], parts[-1])
            place = ", ".join(parts[1:-1])
            item.update(title=f"{parts[0]}, {place}", sum=f"{kind}: {parts[0]}. Yer: {place}. Olay tarihi {'.'.join(reversed(event.split('-')))}.")
        out.append(item)
    return out


def scan_shgm(src, page):
    out = []
    for row in TR_RE.findall(page):
        c, a = TD_RE.findall(row), A_RE.search(row)
        if len(c) >= 2 and a and dmy(clean(c[1])):
            url = re.sub(r"^http:", "https:", quote(html.unescape(a.group(1)), safe=":/?&=%"))
            out.append({"key": url, "title": clean(c[0]).strip("\u201c\u201d\" "), "url": url, "date": dmy(clean(c[1]))})
    return out


def scan_safo(src, page):
    out = []
    for row in TR_RE.findall(page):
        c, a = TD_RE.findall(row), A_RE.search(row)
        num = a and re.search(r"SAFO(\d{5})", a.group(1), re.I)
        if num and len(c) >= 2:  # listede tarih yok; yeni kayıt bulunduğu günün tarihini alır
            out.append({"key": num.group(1), "title": f"SAFO {num.group(1)}: {clean(c[1]).rstrip('.')}",
                        "url": urljoin(src["url"], a.group(1)), "date": None})
    return out


def scan_chirp(src, page):
    return [{"key": x["link"], "title": clean(x["title"]["rendered"]), "url": x["link"], "date": x["date"][:10],
             "desc": ", ".join(c[9:].replace("-", " ") for c in x["class_list"] if c.startswith("category-"))}
            for x in json.loads(page) if "sector-aviation" in x["class_list"]]


def scan_iata(src, page):
    years = re.findall(r"(20\d\d) (?:Annual )?Safety Report", clean(page))
    if not years:
        return []
    y = max(years)
    return [{"key": y, "title": f"IATA Safety Report {y}", "url": f"{src['url']}?edition={y}", "date": None}]


def scan_sust(src, page):
    out = []
    for r in json.loads(page)["results"]:
        files = [(rep["typeDisplay"], rep.get("fileEn") or rep.get("fileDe") or rep.get("fileFr") or rep.get("fileIt"))
                 for rep in r["reports"]]
        files = [f for f in files if f[1]]
        if not files:
            continue
        marks = ", ".join(a["registrationMark"] for a in r["aircrafts"] if a.get("registrationMark"))
        kind = {"ACCIDENT": "Kaza", "SERIOUS_INCIDENT": "Ciddi olay"}.get(r["category"], "Olay")
        out.append({"key": f"{r['id']} {r['publicationDate']}", "title": f"{marks or 'Hava aracı'}, {r['place']}", "url": files[-1][1],
                    "date": r["publicationDate"], "event": r["occurred"][:10], "desc": "; ".join(f[0] for f in files),
                    "sum": f"{kind}: {marks}. Yer: {r['place']}. Olay tarihi {'.'.join(reversed(r['occurred'][:10].split('-')))}."})
    return out


def scan_taic(src, page):
    out = []
    for card in re.split(r'<div class="card card-type--', page)[1:]:
        a = re.search(r'href="(/inquiry/ao-[^"]+)"[^>]*>(.*?)</a>', card, re.S)
        if not a:
            continue
        ds = dict(re.findall(r'date-type">([^<:]+):.*?datetime="(\d{4}-\d\d-\d\d)', card, re.S))
        body = re.search(r'card__text">(.*?)</p>', card, re.S)
        status = clean("".join(re.findall(r'card__pill">([^<]*)', card)))
        date, event = ds.get("Publish date"), ds.get("Incident date")
        done = status == "Published"
        out.append({"key": a.group(1) + (" rapor" if done else ""), "title": clean(a.group(2)), "url": urljoin(src["url"], a.group(1)),
                    "date": date or event, "event": event, "desc": clean(body.group(1)) if body else "",
                    "note": "" if done else "Soruşturma sürüyor"})
    return out


def asrs_details(it):
    """CALLBACK sayısının ayını ve konusunu sayfa başlığından okur."""
    m = re.search(r"Issue \d+ - ([A-Z][a-z]+ 20\d\d),\s*([^<]+)", fetch(it["url"]))
    if m:
        it["date"] = datetime.datetime.strptime(m.group(1), "%B %Y").date().isoformat()
        it["title"] += ": " + clean(m.group(2))
        it["note"] = "Ay bazında tarih"


DETAILS = {"asrs": asrs_details}
SCANNERS = {"links": scan_links, "easa_sib": scan_easa_sib, "ntsb_api": scan_ntsb, "aaib": scan_aaib, "bea": scan_bea,
            "tsb": scan_tsb, "ueim": scan_ueim, "shgm": scan_shgm, "safo": scan_safo, "chirp": scan_chirp,
            "iata": scan_iata, "sust": scan_sust, "taic": scan_taic}


def upsert(data, by_url, src, it, today, added):
    """Kaydı ekler; aynı adres varsa (ör. süren soruşturmanın raporu çıktı) günceller."""
    rec = by_url.get(norm(it["url"]))
    if rec is None:
        rec = by_url[norm(it["url"])] = {}
        data.append(rec)
    elif rec.get("desc") != it.get("desc") or rec.get("event") != it.get("event"):
        rec.pop("sum", None)
    rec.update(org=src["org"], pub=src["pub"], title=it["title"], date=it["date"] or today, url=it["url"],
               note=it.get("note", "" if it["date"] else "Otomatik eklendi; tarih bulunduğu gün"))
    for k in ("event", "desc", "sum"):
        if it.get(k):
            rec[k] = it[k]
    if added:
        rec["added"] = today
    return rec


def load(name, default):
    try:
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(name, obj):
    with open(os.path.join(ROOT, name), "w", encoding="utf-8") as f:
        if isinstance(obj, list):
            f.write("[\n" + ",\n".join(json.dumps(o, ensure_ascii=False) for o in obj) + "\n]\n")
        else:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.write("\n")


def site_url():
    if os.environ.get("SITE_URL"):
        return os.environ["SITE_URL"]
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in repo:
        owner, name = repo.split("/", 1)
        return f"https://{owner.lower()}.github.io/{name}/"
    return ""


def send_mail(items):
    user, pw, to = (os.environ.get(k, "").strip() for k in ("GMAIL_USER", "GMAIL_APP_PASSWORD", "MAIL_TO"))
    if not (user and pw and to):
        print("Mail ayarları eksik (GMAIL_USER, GMAIL_APP_PASSWORD, MAIL_TO); mail atlanıyor.")
        return
    site = site_url()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as s:
        s.login(user, pw.replace(" ", ""))
        for it in items:
            org = ORG_NAMES.get(it["org"], it["org"])
            msg = EmailMessage()
            msg["Subject"] = f"{org} yeni {it['pub']} sayısını çıkardı: {it['title']}"
            msg["From"] = user
            msg["To"] = to
            msg.set_content(
                f"{org} yeni {it['pub']} sayısını çıkardı.\n\n"
                f"Başlık: {it['title']}\n"
                f"Tarih: {it['date']}\n"
                f"Özet: {it.get('sum') or it.get('desc') or '-'}\n"
                f"Resmi link: {it['url']}\n\n"
                f"Tüm liste: {site}\n")
            s.send_message(msg)
            print("Mail gönderildi:", msg["Subject"])


def keep_awake():
    """Ücretsiz Supabase projesi kullanılmayınca duraklar; günde bir boş sorgu uyanık tutar."""
    cfg = load("config.json", {})
    if not (cfg.get("supabaseUrl") and cfg.get("supabaseKey")):
        return
    try:
        req = Request(cfg["supabaseUrl"].rstrip("/") + "/rest/v1/marks?select=kind&limit=1", headers={"apikey": cfg["supabaseKey"]})
        with urlopen(req, timeout=30) as r:
            print("Supabase:", r.status)
    except Exception as e:  # noqa: BLE001 - hesap sistemi taramayı durdurmasın
        print("::warning::Supabase yanıt vermedi (proje duraklamış olabilir):", e)


def main():
    keep_awake()
    data = load("data.json", [])
    seen = load("seen.json", {})
    by_url = {norm(p["url"]): p for p in data}
    today = datetime.date.today().isoformat()
    new_items, errors, ok = [], {}, []

    for src in SOURCES:
        items, errs = [], []
        for url in [src["url"]] + src.get("extra_urls", []):
            try:
                page = fetch(url)
                s2 = dict(src, url=url)
                items += SCANNERS[src["kind"]](s2, page)
            except Exception as e:  # noqa: BLE001 - bir kaynak bozulursa diğerleri devam eder
                errs.append(f"{url}: {type(e).__name__}: {e}"[:300])
        items = list({it["key"]: it for it in items}.values())
        if errs and not items:
            errors[src["id"]] = " | ".join(errs)
            continue
        if not items:
            errors[src["id"]] = "Sayfada tanınan yayın bulunamadı (sayfa yapısı değişmiş olabilir)"
            continue
        ok.append(src["id"])
        keys = [it["key"] for it in items]
        if src["id"] not in seen:  # ilk çalışma: mevcut olanları kaydet, mail atma
            seen[src["id"]] = sorted(set(keys))
            cutoff = (datetime.date.today() - datetime.timedelta(days=365)).isoformat()
            back = [it for it in items if it["date"] and it["date"] >= cutoff]
            for it in back:  # tarihi belli olanlardan son 12 ay listeye eklenir
                upsert(data, by_url, src, it, today, added=False)
            print(f"{src['id']}: ilk tarama, {len(keys)} kayıt işaretlendi, {len(back)} tanesi listede")
            continue
        fresh = [it for it in items if it["key"] not in seen[src["id"]]
                 and not (src["kind"] == "links" and norm(it["url"]) in by_url)]
        limit = src.get("max", MAX_NEW)
        if len(fresh) > limit:
            errors[src["id"]] = f"{len(fresh)} yeni bağlantı birden çıktı; sayfa değişmiş olabilir, eklenmedi"
            continue
        seen[src["id"]] = sorted(set(seen[src["id"]]) | set(keys))
        for it in fresh:
            if not it["date"] and src.get("details"):
                try:
                    DETAILS[src["details"]](it)
                except Exception as e:  # noqa: BLE001 - tarih okunamazsa bulunduğu gün yazılır
                    print("Ayrıntı okunamadı:", it["url"], e)
            rec = upsert(data, by_url, src, it, today, added=True)
            new_items.append(rec)
            print("YENİ:", src["org"], "|", rec["title"], "|", rec["url"])

    try:
        print("Yapay zekâ özeti:", enrich(data, fetch))
    except Exception as e:  # noqa: BLE001 - özet adımı bozulursa tarama sonucu yine kaydedilir
        print("Özet adımı atlandı:", type(e).__name__, e)
    data.sort(key=lambda p: p["date"], reverse=True)
    save("data.json", data)
    save("seen.json", seen)
    save("status.json", {"last_check": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                         "ok": ok, "errors": errors, "new": len(new_items)})

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"### Yeni yayın: {len(new_items)}\n")
            for r in new_items:
                f.write(f"- {r['org']} · {r['title']} ({r['url']})\n")
            for k, v in errors.items():
                f.write(f"- ⚠ {k}: {v}\n")

    if new_items:
        send_mail(new_items)
    if errors:
        print("Okunamayan kaynaklar:", json.dumps(errors, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
