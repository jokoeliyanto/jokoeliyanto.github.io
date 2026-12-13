"""Sync _data/badges.json from the public Credly profile.

Source: https://www.credly.com/users/joko-eliyanto.ff97304e/badges

Each badge keeps its name, issuer, image, issue/expiry dates and the public
verification link (https://www.credly.com/badges/<id>). Badges whose Credly
type is "Certification" go to `certifications`; the rest go to `learning`.

Badges that do not show up on the public profile (e.g. earned under another
Credly account or another issuer), or that should be moved to another
category, can be listed in scripts/badges_extra.json:

    [{"url": "https://www.credly.com/badges/<id>", "category": "certification"}]

`category` is "certification" or "learning". For Credly links, name, issuer,
image and dates are read from Credly's Open Badges endpoint. For other
issuers, give the fields yourself:

    {"url": "...", "category": "certification", "name": "...", "issuer": "...",
     "image": "https://...png", "issued": "YYYY-MM-DD", "expires": "YYYY-MM-DD"}

Usage:
    python scripts/sync_badges.py
"""
import json
import re
import urllib.request
from pathlib import Path

CREDLY_USER = "joko-eliyanto.ff97304e"
API_URL = f"https://www.credly.com/users/{CREDLY_USER}/badges.json?per=100&page={{page}}"
OBI_URL = "https://www.credly.com/api/v1/obi/v2/badge_assertions/{id}"
ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "_data" / "badges.json"
EXTRA = ROOT / "scripts" / "badges_extra.json"

# Issuers listed here come first, in this order; the rest follow by badge count.
ISSUER_ORDER = {
    "certifications": ["Amazon Web Services Training and Certification", "Microsoft", "DataCamp"],
    "learning": [],
}


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req) as resp:
        return json.load(resp)


def fetch_all():
    badges, page = [], 1
    while True:
        data = get_json(API_URL.format(page=page))
        badges += data["data"]
        if not data["metadata"].get("next_page_url"):
            return badges
        page += 1


def sized(image):
    return image.replace("images.credly.com/images/", "images.credly.com/size/340x340/images/")


def fetch_extra(entry):
    badge_id = re.search(r"[0-9a-f]{8}-[0-9a-f-]{27}", entry["url"]).group(0)
    assertion = get_json(OBI_URL.format(id=badge_id))
    badge_class = get_json(assertion["badge"])
    issuer = badge_class["issuer"]
    issuer = issuer if isinstance(issuer, dict) else get_json(issuer)
    image = badge_class["image"]
    image = image["id"] if isinstance(image, dict) else image
    return badge_id, {
        "name": badge_class["name"],
        "issuer": issuer["name"],
        "image": sized(image),
        "url": f"https://www.credly.com/badges/{badge_id}",
        "issued": (assertion.get("issuedOn") or "")[:10] or None,
        "expires": (assertion.get("expires") or "")[:10] or None,
    }


def issuer_name(badge):
    entities = badge["issuer"]["entities"]
    primary = [e["entity"]["name"] for e in entities if e.get("primary")]
    return (primary or [entities[0]["entity"]["name"]])[0]


def to_item(badge):
    template = badge["badge_template"]
    return {
        "name": template["name"],
        "issuer": issuer_name(badge),
        "image": sized(badge["image_url"]),
        "url": f"https://www.credly.com/badges/{badge['id']}",
        "issued": badge.get("issued_at_date"),
        "expires": badge.get("expires_at_date"),
    }


def group_by_issuer(items, order):
    # Items keep their given order: Credly badges newest first, then the
    # entries of badges_extra.json in file order.
    groups = {}
    for item in items:
        groups.setdefault(item["issuer"], []).append(item)
    def rank(kv):
        issuer, badges = kv
        return (order.index(issuer) if issuer in order else len(order), -len(badges))
    return [{"issuer": k, "badges": v} for k, v in sorted(groups.items(), key=rank)]


def main():
    extras = []
    for entry in json.loads(EXTRA.read_text(encoding="utf-8")) if EXTRA.exists() else []:
        if "name" in entry:
            badge_id = entry["url"]
            item = {k: entry.get(k) for k in ("name", "issuer", "image", "url", "issued", "expires")}
        else:
            badge_id, item = fetch_extra(entry)
        extras.append((badge_id, entry.get("category"), item))
    # badges_extra.json wins over the profile, so it can also recategorize
    # a badge that is already on the Credly profile.
    listed = {badge_id for badge_id, _, _ in extras}
    badges = [b for b in fetch_all() if b.get("public") and b.get("state") == "accepted" and b["id"] not in listed]
    badges.sort(key=lambda b: b.get("issued_at_date") or "", reverse=True)
    certs = [to_item(b) for b in badges if b["badge_template"].get("type_category") == "Certification"]
    learning = [to_item(b) for b in badges if b["badge_template"].get("type_category") != "Certification"]
    for _, category, item in extras:
        (certs if category == "certification" else learning).append(item)
    result = {
        "profile": f"https://www.credly.com/users/{CREDLY_USER}/badges",
        "certifications": group_by_issuer(certs, ISSUER_ORDER["certifications"]),
        "learning": group_by_issuer(learning, ISSUER_ORDER["learning"]),
    }
    OUTPUT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {OUTPUT}: {len(certs)} certifications, {len(learning)} learning badges")


if __name__ == "__main__":
    main()
