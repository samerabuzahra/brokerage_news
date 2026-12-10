#!/usr/bin/env python3
"""Pick the top 10 Brokerage Brief stories of the last 24 hours and render an email.

Usage: python3 scripts/daily_top10.py [--out DIR]
Writes DIR/top10.html, DIR/top10.txt and DIR/top10.json (subject + stories).

Ranking: stories from the last 24h (widened to 48h if fewer than 15). Each story
scores on recency, on how many other outlets ran the same story, and gets a small
boost in the two core sections (People Moves, Technology & Infrastructure).
Selection guarantees one story per section where available, then fills by score,
with at most 3 per section and 2 per source, and drops near-duplicate headlines.
"""
import argparse, datetime as dt, html, json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://samerabuzahra.github.io/brokerage_news/"
SECTIONS = [("people", "People Moves"), ("tech", "Technology & Infrastructure"),
            ("regulation", "Regulation & Compliance"), ("deals", "Deals & Corporate"),
            ("wealth", "Wealth Management"), ("markets", "Markets & Products"),
            ("digital", "Digital Assets")]
NAMES = dict(SECTIONS)
BOOST = {"people": 0.6, "tech": 0.6, "regulation": 0.3, "deals": 0.3}
STOP = set("a an the of to in on for and or with by at from as is are its new says after over into how why what".split())


def toks(t):
    return {w for w in re.findall(r"[a-z0-9$]+", t.lower()) if w not in STOP and len(w) > 2}


def sim(a, b):
    return len(a & b) / max(1, len(a | b))


def parse(ts):
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def pick(articles, now):
    for hours in (24, 48, 96):
        pool = [a for a in articles if 0 <= (now - parse(a["published"])).total_seconds() / 3600 <= hours]
        if len(pool) >= 15:
            break
    for a in pool:
        a["_t"] = toks(a["title"])
        a["_age"] = (now - parse(a["published"])).total_seconds() / 3600
    for a in pool:
        others = {b["source"] for b in pool if b is not a and b["source"] != a["source"] and sim(a["_t"], b["_t"]) >= 0.35}
        a["_cov"] = len(others)
        a["_score"] = (1 - a["_age"] / hours) + 0.8 * min(a["_cov"], 3) + BOOST.get(a["section"], 0)
    pool.sort(key=lambda a: a["_score"], reverse=True)

    chosen, per_sec, per_src = [], {}, {}

    def ok(a):
        return (per_sec.get(a["section"], 0) < 3 and per_src.get(a["source"], 0) < 2
                and all(sim(a["_t"], c["_t"]) < 0.35 for c in chosen))

    def take(a):
        chosen.append(a)
        per_sec[a["section"]] = per_sec.get(a["section"], 0) + 1
        per_src[a["source"]] = per_src.get(a["source"], 0) + 1

    for sec, _ in SECTIONS:
        for a in pool:
            if a["section"] == sec and ok(a):
                take(a)
                break
    for a in pool:
        if len(chosen) >= 10:
            break
        if a not in chosen and ok(a):
            take(a)
    chosen.sort(key=lambda a: a["_score"], reverse=True)
    return chosen[:10], hours


def render(stories, now, hours):
    date = now.strftime("%a %d %b %Y")
    subject = f"Brokerage Brief: top 10 stories, {date}"
    rows, txt = [], [subject, ""]
    for i, a in enumerate(stories, 1):
        meta = f"{NAMES.get(a['section'], a['section'])} · {a['source']} · {parse(a['published']).strftime('%d %b %H:%M')} UTC"
        if a["_cov"]:
            meta += f" · also covered by {a['_cov']} other outlet{'s' if a['_cov'] > 1 else ''}"
        summ = (a.get("summary") or "").strip()
        if len(summ) > 260:
            summ = summ[:257].rsplit(" ", 1)[0] + "…"
        rows.append(
            f'<tr><td style="padding:14px 0;border-bottom:1px solid #e5e7eb;vertical-align:top;width:34px;'
            f'font:700 18px Georgia,serif;color:#9ca3af">{i}</td>'
            f'<td style="padding:14px 0;border-bottom:1px solid #e5e7eb">'
            f'<div style="font:600 11px Arial,sans-serif;letter-spacing:.04em;text-transform:uppercase;color:#b45309">{html.escape(meta)}</div>'
            f'<a href="{html.escape(a["link"])}" style="display:block;margin:4px 0;font:700 17px Georgia,serif;color:#111827;text-decoration:none">{html.escape(a["title"])}</a>'
            f'<div style="font:14px/1.45 Arial,sans-serif;color:#4b5563">{html.escape(summ)}</div></td></tr>')
        txt += [f"{i}. {a['title']}", f"   {meta}", f"   {a['link']}", ""]
    window = "24 hours" if hours == 24 else f"{hours} hours (a quiet day, so the window was widened)"
    body = (f'<div style="max-width:640px;margin:0 auto;padding:16px;background:#fff">'
            f'<div style="font:700 24px Georgia,serif;color:#111827">Brokerage Brief</div>'
            f'<div style="font:13px Arial,sans-serif;color:#6b7280;margin:2px 0 10px">Top 10 stories from the last {window} · {date}</div>'
            f'<table cellpadding="0" cellspacing="0" style="width:100%;border-collapse:collapse">{"".join(rows)}</table>'
            f'<p style="font:13px Arial,sans-serif;color:#6b7280;margin-top:16px">More on the site: '
            f'<a href="{SITE}" style="color:#b45309">{SITE}</a></p></div>')
    txt += [f"More: {SITE}"]
    return subject, body, "\n".join(txt)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="/tmp")
    args = p.parse_args()
    articles = json.load(open(os.path.join(ROOT, "data", "articles.json")))
    now = dt.datetime.now(dt.timezone.utc)
    stories, hours = pick(articles, now)
    subject, body, text = render(stories, now, hours)
    os.makedirs(args.out, exist_ok=True)
    open(os.path.join(args.out, "top10.html"), "w").write(body)
    open(os.path.join(args.out, "top10.txt"), "w").write(text)
    json.dump({"subject": subject, "count": len(stories),
               "stories": [{k: a[k] for k in ("title", "link", "source", "section", "published")} for a in stories]},
              open(os.path.join(args.out, "top10.json"), "w"), indent=1)
    print(text)


if __name__ == "__main__":
    main()
