"""
Concours alerts: read new concours from emploi-public.ma, keep only the ones
that match your keywords, and email them to you through the Gmail API.

The Gmail API runs over HTTPS, so it works on Render's free tier (which blocks
SMTP ports). Already-sent concours are remembered by reading your own past
alert emails, so no database or disk is needed.

Run once from the command line:  python alerts.py
Dry run (print, don't send):     python alerts.py --dry-run
"""
import base64
import email
import html
import os
import re
import sys
import unicodedata
from email.mime.text import MIMEText
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

# --------------------------------------------------------------------------
# Settings (all come from environment variables, set them in Render)
# --------------------------------------------------------------------------
SITE = "https://www.emploi-public.ma"
LIST_URLS = [u.strip() for u in os.getenv(
    "LIST_URLS", f"{SITE}/fr/concours-liste").split(",") if u.strip()]
# If the site (or a third party) offers a real RSS/Atom feed, put it here and
# it is used instead of scraping the list pages.
FEED_URL = os.getenv("FEED_URL", "").strip()
# Regex an <a href> must match to count as a concours link.
LINK_PATTERN = re.compile(os.getenv("LINK_PATTERN", r"/concours(?!-liste)[^?#]*[/=-]\w"), re.I)
PAGES = int(os.getenv("PAGES", "3"))  # how many list pages to read each run

KEYWORDS = [k.strip() for k in os.getenv("KEYWORDS", "").split(",") if k.strip()]
EXCLUDE = [k.strip() for k in os.getenv("EXCLUDE_KEYWORDS", "").split(",") if k.strip()]

MAIL_TO = os.getenv("MAIL_TO", "")
SUBJECT_TAG = os.getenv("SUBJECT_TAG", "[Concours alert]")

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REFRESH_TOKEN = os.getenv("GOOGLE_REFRESH_TOKEN", "")

HEADERS = {"User-Agent": "Mozilla/5.0 (concours-alerts personal script)"}
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"


# --------------------------------------------------------------------------
# Keyword matching (case and accent insensitive, works for Arabic too)
# --------------------------------------------------------------------------
def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).lower()


def matches(text: str):
    """Return the list of keywords found in text, or [] if it should be skipped."""
    t = norm(text)
    if any(norm(x) in t for x in EXCLUDE):
        return []
    if not KEYWORDS:  # no keywords = everything matches
        return ["(all)"]
    return [k for k in KEYWORDS if norm(k) in t]


# --------------------------------------------------------------------------
# Getting the concours
# --------------------------------------------------------------------------
def from_feed(url):
    import feedparser
    feed = feedparser.parse(url, request_headers=HEADERS)
    for e in feed.entries:
        text = " ".join([e.get("title", ""), BeautifulSoup(e.get("summary", ""), "html.parser").get_text(" ")])
        yield {"url": e.get("link", ""), "title": e.get("title", "").strip(), "text": text}


def card_text(a):
    """Text of the block around a link (the 'card' of one concours)."""
    best = a
    node = a
    for _ in range(5):
        node = node.parent
        if node is None:
            break
        # stop climbing once the block holds links to more than one concours
        hrefs = {x["href"] for x in node.find_all("a", href=True) if LINK_PATTERN.search(x["href"])}
        if len(hrefs) > 1:
            break
        best = node
    return re.sub(r"\s+", " ", best.get_text(" ")).strip()


def from_pages():
    seen = set()
    for base in LIST_URLS:
        for page in range(1, PAGES + 1):
            url = base if page == 1 else f"{base}{'&' if '?' in base else '?'}page={page}"
            r = requests.get(url, headers=HEADERS, timeout=30)
            r.raise_for_status()
            soup = BeautifulSoup(r.text, "html.parser")
            found = 0
            for a in soup.find_all("a", href=True):
                href = urljoin(url, a["href"])
                if not LINK_PATTERN.search(href) or href in seen:
                    continue
                seen.add(href)
                found += 1
                title = a.get_text(" ", strip=True) or a.get("title", "")
                yield {"url": href, "title": title, "text": card_text(a)}
            if found == 0:
                break


def get_concours():
    items = list(from_feed(FEED_URL) if FEED_URL else from_pages())
    print(f"Read {len(items)} concours")
    return items


# --------------------------------------------------------------------------
# Gmail API (HTTPS only, free)
# --------------------------------------------------------------------------
def access_token():
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": GOOGLE_CLIENT_ID,
        "client_secret": GOOGLE_CLIENT_SECRET,
        "refresh_token": GOOGLE_REFRESH_TOKEN,
        "grant_type": "refresh_token",
    }, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def already_sent_urls(token):
    """Collect every concours link found in our past alert emails (last 180 days)."""
    h = {"Authorization": f"Bearer {token}"}
    q = f'in:sent subject:"{SUBJECT_TAG}" newer_than:180d'
    r = requests.get(f"{GMAIL}/messages", headers=h, params={"q": q, "maxResults": 100}, timeout=30)
    r.raise_for_status()
    urls = set()
    for m in r.json().get("messages", []):
        msg = requests.get(f"{GMAIL}/messages/{m['id']}", headers=h, params={"format": "raw"}, timeout=30).json()
        mime = email.message_from_bytes(base64.urlsafe_b64decode(msg.get("raw", "") + "=="))
        for part in mime.walk():
            body = part.get_payload(decode=True)
            if body:
                urls.update(re.findall(r'data-concours="([^"]+)"', body.decode("utf-8", "ignore")))
    return urls


def send_mail(token, subject, body_html):
    msg = MIMEText(body_html, "html", "utf-8")
    msg["To"] = MAIL_TO
    msg["Subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    r = requests.post(f"{GMAIL}/messages/send", headers={"Authorization": f"Bearer {token}"},
                      json={"raw": raw}, timeout=30)
    r.raise_for_status()


def build_email(new):
    rows = []
    for it in new:
        url = html.escape(it["url"])
        rows.append(
            f'<li data-concours="{url}" style="margin-bottom:14px">'
            f'<a href="{url}"><b>{html.escape(it["title"] or it["url"])}</b></a><br>'
            f'<small>Mots-clés : {html.escape(", ".join(it["hits"]))}</small><br>'
            f'<span style="color:#555">{html.escape(it["text"][:400])}</span></li>'
        )
    return f"<p>{len(new)} nouveau(x) concours :</p><ul>{''.join(rows)}</ul>"


# --------------------------------------------------------------------------
def run(dry_run=False):
    items = get_concours()
    picked = []
    for it in items:
        hits = matches(it["title"] + " " + it["text"])
        if hits:
            it["hits"] = hits
            picked.append(it)
    print(f"{len(picked)} match your keywords")

    if dry_run:
        for it in picked:
            print(f"- {it['title']}  ->  {it['url']}  ({', '.join(it['hits'])})")
        return len(picked)

    token = access_token()
    sent = already_sent_urls(token)
    new = [it for it in picked if html.escape(it["url"]) not in sent]
    print(f"{len(new)} are new")
    if new:
        send_mail(token, f"{SUBJECT_TAG} {len(new)} nouveau(x) concours", build_email(new))
        print("Email sent")
    return len(new)


if __name__ == "__main__":
    run(dry_run="--dry-run" in sys.argv)
