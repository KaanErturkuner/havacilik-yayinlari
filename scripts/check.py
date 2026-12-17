"""Resmi havacılık yayın sayfalarını tarar, yeni sayıları data.json'a ekler ve mail atar.

Sadece Python standart kütüphanesi kullanır. Ortam değişkenleri:
  GMAIL_USER, GMAIL_APP_PASSWORD, MAIL_TO  (mail için; yoksa mail atlanır)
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
from email.message import EmailMessage
from urllib.parse import urljoin, urldefrag
from urllib.request import Request, urlopen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
MAX_NEW = 8  # bir kaynakta bundan fazla "yeni" çıkarsa sayfa yapısı değişmiş say, mail atma

ORG_NAMES = {"FAA": "FAA", "ICAO": "ICAO", "EASA": "EASA",
             "EUROCONTROL": "EUROCONTROL", "FSF": "Flight Safety Foundation",
             "AAIB": "AAIB (İngiltere)", "BEA": "BEA (Fransa)", "TSB": "TSB (Kanada)",
             "NASA": "NASA", "NTSB": "NTSB (ABD)"}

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
         textpat=r"No\.\s*\d+\s+([A-Z0-9][A-Z0-9,'’&:\-]*(?:\s+[A-Z0-9][A-Z0-9,'’&:\-]*)+)(?=\s+[A-Z]?[a-z]|\s*$)", title_fmt="ICAO Journal: {0}"),
    dict(id="hindsight", org="EUROCONTROL", pub="HindSight", kind="links",
         url="https://skybrary.aero/articles/hindsight-eurocontrol",
         extra_urls=["https://www.eurocontrol.int/keyword/activity/safety"],
         href=r"(hindsight-?\d+|/publication/hindsight-)", text=r"^Hind[Ss]ight\s*\d+",
         textpat=r"Hind[Ss]ight\s*(\d{2,3})\b", title_fmt="HindSight {0}",
         url_fmt="https://skybrary.aero/articles/hindsight-{0}"),
    dict(id="aerosafety-world", org="FSF", pub="AeroSafety World", kind="links",
         url="https://flightsafety.org/aerosafety-world/past-issues/",
         href=r"(aerosafety|asw)[^\s]*20\d\d"),
    dict(id="aaib-reports", org="AAIB", pub="AAIB Investigation Report", kind="links",
         url="https://www.gov.uk/aaib-reports",
         href=r"/aaib-reports/aaib-investigation-to-[a-z0-9-]+$"),
    dict(id="bea-notified", org="BEA", pub="BEA Notified Event", kind="links",
         url="https://bea.aero/en/investigation-reports/notified-events/",
         href=r"/investigation-reports/notified-events/detail/[a-z0-9-]+$"),
    dict(id="tsb-aviation", org="TSB", pub="TSB Investigation Report", kind="links",
         url="https://www.tsb.gc.ca/eng/rapports-reports/aviation/index.html",
         href=r"/eng/enquetes-investigations/aviation/\d{4}/[a-z0-9]+/[a-z0-9]+\.html$"),
    dict(id="asrs-callback", org="NASA", pub="ASRS CALLBACK", kind="links",
         url="https://asrs.arc.nasa.gov/publications/callback.html",
         href=r"/callback/cb_(\d+)\.html$", title_fmt="ASRS CALLBACK No. {0}"),
    # NTSB rapor listesi SharePoint'te; sayfa JS ile yüklendiği için listenin veri API'si (Atom) okunur
    dict(id="ntsb-aviation", org="NTSB", pub="NTSB Aviation Investigation Report", kind="ntsb_api",
         url="https://www.ntsb.gov/investigations/AccidentReports/_api/web/lists/getbytitle('Reports')/items"
             "?%24filter=startswith(NTSBReportNumber,'AIR')&%24orderby=Report_x0020_Date_x0020_Adopted%20desc&%24top=50"),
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
    with urlopen(req, timeout=45) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")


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
                          "url": src.get("url_fmt", src["url"]).format(name), "date": None}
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


SCANNERS = {"links": scan_links, "easa_sib": scan_easa_sib, "ntsb_api": scan_ntsb}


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
                f"Resmi link: {it['url']}\n\n"
                f"Tüm liste: {site}\n")
            s.send_message(msg)
            print("Mail gönderildi:", msg["Subject"])


def main():
    data = load("data.json", [])
    seen = load("seen.json", {})
    known_urls = {norm(p["url"]) for p in data}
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
            back = [it for it in items if it["date"] and it["date"] >= cutoff and norm(it["url"]) not in known_urls]
            for it in back:  # tarihi belli olanlardan son 12 ay listeye eklenir
                data.append({"org": src["org"], "pub": src["pub"], "title": it["title"],
                             "date": it["date"], "url": it["url"], "note": ""})
                known_urls.add(norm(it["url"]))
            print(f"{src['id']}: ilk tarama, {len(keys)} kayıt işaretlendi, {len(back)} tanesi listeye eklendi")
            continue
        fresh = [it for it in items if it["key"] not in seen[src["id"]] and norm(it["url"]) not in known_urls]
        seen[src["id"]] = sorted(set(seen[src["id"]]) | set(keys))
        if len(fresh) > MAX_NEW:
            errors[src["id"]] = f"{len(fresh)} yeni bağlantı birden çıktı; sayfa değişmiş olabilir, eklenmedi"
            continue
        for it in fresh:
            rec = {"org": src["org"], "pub": src["pub"], "title": it["title"],
                   "date": it["date"] or today, "url": it["url"],
                   "note": "" if it["date"] else "Otomatik eklendi; tarih bulunduğu gün"}
            data.append(rec)
            known_urls.add(norm(it["url"]))
            new_items.append(rec)
            print("YENİ:", src["org"], "|", rec["title"], "|", rec["url"])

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
