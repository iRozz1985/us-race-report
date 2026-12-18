#!/usr/bin/env python3
"""Build index.html: today's US horse races from Sporting Life.

Usage:
    python build_us_report.py              build index.html next to this script
    python build_us_report.py --selftest   run the built-in unit tests
"""
import html
import json
import re
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

BASE = "https://www.sportinglife.com"
LIST_URL = BASE + "/racing/racecards"
RACE_URL = BASE + "/racing/racecards/{date}/{slug}/racecard/{rid}/race"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.9",
}
OUT = Path(__file__).resolve().parent / "index.html"
MAX_WORKERS = 4
QH_YARDS = 880  # under 4 furlongs
NEXT_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
NORMAL_STATUS = {"RUNNER", "NONRUNNER"}
AE_STATUS_WORDS = ("RESERVE", "ALSO", "AE")


# ---------- rules ----------
def distance_yards(text):
    """'1f 80y' -> 300, '1m 1f 110y' -> 2090. Returns None if unparseable."""
    if not text:
        return None
    parts = re.findall(r"(\d+)\s*([mfy])", str(text).lower())
    if not parts:
        return None
    mult = {"m": 1760, "f": 220, "y": 1}
    return sum(int(n) * mult[u] for n, u in parts)


def is_quarter_horse(distance, name):
    if name and "quarter" in str(name).lower():
        return True
    y = distance_yards(distance)
    return y is not None and y < QH_YARDS


# ---------- fetching ----------
def get(session, url):
    delay = 2
    for attempt in range(5):
        r = session.get(url, headers=HEADERS, timeout=30)
        if r.status_code in (403, 429, 503) and attempt < 4:
            time.sleep(delay)
            delay *= 2
            continue
        r.raise_for_status()
        return r.text
    raise RuntimeError("unreachable")


def next_data(page):
    m = NEXT_RE.search(page)
    if not m:
        raise ValueError("__NEXT_DATA__ not found")
    return json.loads(m.group(1))


def us_races(data):
    """Return list of meetings: {course, races:[...]} for USA only."""
    out = []
    for m in data["props"]["pageProps"].get("meetings") or []:
        ms = m.get("meeting_summary") or {}
        course = ms.get("course") or {}
        if ((course.get("country") or {}).get("short_name") or "").upper() != "USA":
            continue
        races = []
        for r in m.get("races") or []:
            rid = (r.get("race_summary_reference") or {}).get("id")
            races.append({
                "id": rid,
                "name": r.get("name") or "",
                "time": r.get("time") or "",
                "date": r.get("date") or "",
                "surface": ((r.get("course_surface") or {}).get("surface") or "").upper(),
                "distance": r.get("distance") or "",
                "runners": r.get("ride_count"),
                "stage": r.get("race_stage") or "",
            })
        races.sort(key=lambda x: (x["time"] < "06:00", x["time"]))
        out.append({"course": course.get("name") or "Unknown", "races": races})
    out.sort(key=lambda m: m["course"])
    return out


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "course"


# ---------- coupled / also-eligible detection ----------
def analyse_rides(rides):
    """Return dict: coupled(list), ae(list), runners(int), statuses(set), cloth_odd(set)."""
    coupled, ae, statuses, odd = [], [], set(), set()
    seen = {}
    runners = 0
    for ride in rides or []:
        status = str(ride.get("ride_status") or "").strip()
        statuses.add(status)
        up = status.upper().replace(" ", "_")
        horse = ride.get("horse") or {}
        hname = horse.get("name") or "?"
        cloth = ride.get("cloth_number")
        label = "%s %s" % (cloth, hname) if cloth not in (None, "") else hname
        is_ae = (up not in NORMAL_STATUS and any(w in up for w in AE_STATUS_WORDS))
        blob = json.dumps({k: v for k, v in ride.items() if k != "horse"}, default=str).lower()
        blob += json.dumps(horse, default=str).lower()
        if "also eligible" in blob or "also_eligible" in blob:
            is_ae = True
        if is_ae:
            ae.append(label)
        elif up == "RUNNER":
            runners += 1
        if isinstance(cloth, bool) or not isinstance(cloth, int):
            if cloth not in (None, ""):
                odd.add(repr(cloth))
                if isinstance(cloth, str) and re.search(r"[A-Za-z]", cloth):
                    coupled.append(label)
                elif isinstance(cloth, str) and not cloth.strip().isdigit():
                    coupled.append(label)
        key = cloth if isinstance(cloth, int) else str(cloth)
        if cloth not in (None, ""):
            seen.setdefault(key, []).append(label)
        for flag in ("coupled", "is_coupled", "coupled_entry", "entry"):
            if ride.get(flag) is True or horse.get(flag) is True:
                coupled.append(label)
    for key, labels in seen.items():
        if len(labels) > 1:
            coupled.extend(labels)
    coupled = list(dict.fromkeys(coupled))
    odd_status = {s for s in statuses if s.upper() not in NORMAL_STATUS}
    return {"coupled": coupled, "ae": ae, "runners": runners,
            "odd_status": odd_status, "odd_cloth": odd}


def fetch_race(session, race, slug):
    time.sleep(0.3)
    url = RACE_URL.format(date=race["date"], slug=slug, rid=race["id"])
    try:
        d = next_data(get(session, url))
        rides = d["props"]["pageProps"]["race"].get("rides")
        if rides is None:
            raise ValueError("no rides")
        return analyse_rides(rides), None
    except Exception as e:  # never fail the build for one race
        return None, "%s: %s" % (type(e).__name__, e)


# ---------- rendering ----------
E = html.escape


def surface_tag(s):
    if s == "TURF":
        return '<span class="tag turf">Turf</span>'
    if s == "DIRT":
        return '<span class="tag dirt">Dirt</span>'
    return '<span class="tag">%s</span>' % (E(s.title()) if s else "?")


def cell_list(items):
    if not items:
        return "&ndash;"
    return E(", ".join(items))


CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f2f3f5;color:#222;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;font-size:14px}
header{background:#4ec3ff;color:#fff;padding:18px 24px}
header h1{margin:0;font-size:26px}
header p{margin:4px 0 0;font-size:14px}
header a{color:#fff;font-weight:600}
main{max-width:1100px;margin:0 auto;padding:16px}
.pills{display:flex;flex-wrap:wrap;gap:10px;margin:0 0 16px}
.pill{background:#fff;border-radius:20px;padding:6px 14px;box-shadow:0 1px 2px rgba(0,0,0,.1)}
.pill b{font-size:16px;margin-right:4px}
.card{background:#fff;border-radius:8px;box-shadow:0 1px 3px rgba(0,0,0,.12);padding:14px 16px;margin:0 0 16px}
.card h2{margin:0 0 10px;font-size:17px}
.note{background:#fff8e1;border-left:4px solid #f5b400}
table{width:100%;border-collapse:collapse;table-layout:fixed;background:#fff}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #eee;vertical-align:top;overflow-wrap:anywhere}
th{background:#fafafa;font-size:12px;text-transform:uppercase;color:#555}
.tag{display:inline-block;border-radius:4px;padding:1px 8px;font-size:12px;font-weight:600;background:#ddd}
.tag.turf{background:#c8f0cf;color:#14602a}
.tag.dirt{background:#f1dcc4;color:#6b4216}
.tag.qh{background:#e3d4fa;color:#4b2a85}
ul.quick{margin:0;padding-left:18px}
.small{color:#666;font-size:12px}
footer{max-width:1100px;margin:0 auto;padding:0 16px 24px;color:#666;font-size:12px}
"""

COLS = ("9%", "30%", "11%", "10%", "10%", "9%", "11%", "10%")


def render(meetings, details, errors, now, report_date):
    all_races = [(m["course"], r) for m in meetings for r in m["races"]]
    turf = [x for x in all_races if x[1]["surface"] == "TURF"]
    dirt = [x for x in all_races if x[1]["surface"] == "DIRT"]
    qh = [x for x in all_races if x[1]["qh"]]
    uk = now.strftime("%H:%M %Z")
    nice_date = report_date.strftime("%A %d %B %Y")
    out = ['<!DOCTYPE html>\n<html lang="en-GB">\n<head>\n<meta charset="utf-8">\n'
           '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
           '<title>US Race Report</title>\n<style>%s</style>\n</head>\n<body>\n' % CSS]
    out.append('<header><h1>US Race Report</h1><p>%s &middot; Updated %s &middot; '
               '<a href="paste.html">Equibase paste-in page</a> (coupled entries and '
               'also-eligibles)</p></header>\n<main>\n'
               % (E(nice_date), E(uk)))
    out.append('<div class="card note"><b>Please note:</b> Sporting Life does not supply coupled '
               'entries or also-eligibles for US races. A dash in those columns means '
               '&ldquo;not in source&rdquo;, not &ldquo;none&rdquo;.</div>\n')
    pills = [("US meetings", len(meetings)), ("Races", len(all_races)),
             ("Turf races", len(turf)), ("Dirt races", len(dirt)),
             ("Quarter horse races", len(qh))]
    out.append('<div class="pills">%s</div>\n' % "".join(
        '<span class="pill"><b>%d</b>%s</span>' % (n, E(l)) for l, n in pills))

    if not meetings:
        out.append('<div class="card"><h2>No US racing today</h2><p>Sporting Life lists no US '
                   'meetings for this date. Check again after the next update.</p></div>\n')
    else:
        for title, items in (("Turf races", turf), ("Quarter horse races", qh)):
            out.append('<div class="card"><h2>%s</h2>' % title)
            if items:
                out.append('<ul class="quick">')
                for c, r in sorted(items, key=lambda x: (x[1]["time"] < "06:00", x[1]["time"])):
                    out.append("<li><b>%s</b> %s &ndash; %s</li>" % (E(r["time"]), E(c), E(r["name"])))
                out.append("</ul>")
            else:
                out.append("<p>None today.</p>")
            out.append("</div>\n")
        for m in meetings:
            out.append('<div class="card"><h2>%s</h2>\n<table>\n<colgroup>%s</colgroup>\n'
                       % (E(m["course"]), "".join('<col style="width:%s">' % w for w in COLS)))
            out.append("<thead><tr><th>Time</th><th>Race</th><th>Distance</th><th>Surface</th>"
                       "<th>Quarter horse</th><th>Runners</th><th>Coupled</th>"
                       "<th>Also eligible</th></tr></thead>\n<tbody>\n")
            for r in m["races"]:
                d = details.get(r["id"])
                out.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                           "<td>%s</td><td>%s</td><td>%s</td></tr>\n" % (
                               E(r["time"]), E(r["name"]), E(r["distance"]), surface_tag(r["surface"]),
                               '<span class="tag qh">QH</span>' if r["qh"] else "&ndash;",
                               E(str(r["runners"])) if r["runners"] is not None else "&ndash;",
                               cell_list(d["coupled"]) if d else "&ndash;",
                               cell_list(d["ae"]) if d else "&ndash;"))
            out.append("</tbody>\n</table></div>\n")

    notes = []
    statuses, cloths = set(), set()
    for d in details.values():
        statuses |= d["odd_status"]
        cloths |= d["odd_cloth"]
    if statuses:
        notes.append("Unexpected ride_status values seen: %s." % ", ".join(sorted(map(repr, statuses))))
    if cloths:
        notes.append("Unusual cloth number formats seen: %s." % ", ".join(sorted(cloths)))
    if not statuses and not cloths and meetings:
        notes.append("Only the usual ride statuses (RUNNER, NONRUNNER) and plain whole-number "
                     "cloth numbers were seen, so the source supplied no coupled or also-eligible data.")
    if errors:
        notes.append("Runner detail could not be loaded for %d race(s); the listing data is "
                     "shown instead (dash in Coupled and Also eligible): %s."
                     % (len(errors), "; ".join(sorted(errors))))
    if meetings:
        out.append('<div class="card"><h2>Data notes</h2><ul class="quick">%s</ul></div>\n'
                   % "".join("<li>%s</li>" % E(n) for n in notes))
    out.append("</main>\n<footer>Race times are shown as listed by Sporting Life (UK time). "
               "Source: sportinglife.com/racing/racecards. Quarter horse = distance under 4 "
               "furlongs, or &ldquo;quarter&rdquo; in the race name.</footer>\n</body>\n</html>\n")
    return "".join(out)


# ---------- main ----------
def build():
    now = datetime.now(ZoneInfo("Europe/London"))
    session = requests.Session()
    data = next_data(get(session, LIST_URL))
    meetings = us_races(data)
    for m in meetings:
        for r in m["races"]:
            r["qh"] = is_quarter_horse(r["distance"], r["name"])
    dates = [r["date"] for m in meetings for r in m["races"] if r["date"]]
    try:
        report_date = datetime.strptime(max(set(dates), key=dates.count), "%Y-%m-%d")
    except ValueError:
        report_date = now
    jobs = [(m, r) for m in meetings for r in m["races"] if r["id"]]
    details, errors = {}, []
    with ThreadPoolExecutor(MAX_WORKERS) as ex:
        results = ex.map(lambda j: fetch_race(session, j[1], slugify(j[0]["course"])), jobs)
        for (m, r), (det, err) in zip(jobs, results):
            if det:
                details[r["id"]] = det
                if det["runners"]:
                    r["runners"] = det["runners"]
            else:
                errors.append("%s %s (%s)" % (m["course"], r["time"], err))
    OUT.write_text(render(meetings, details, errors, now, report_date), encoding="utf-8")
    races = [r for m in meetings for r in m["races"]]
    print("US meetings: %d" % len(meetings))
    print("Races: %d" % len(races))
    print("Turf: %d" % sum(r["surface"] == "TURF" for r in races))
    print("Dirt: %d" % sum(r["surface"] == "DIRT" for r in races))
    print("Quarter horse: %d" % sum(r["qh"] for r in races))
    print("Race pages failed: %d" % len(errors))


# ---------- tests ----------
class Tests(unittest.TestCase):
    def test_yards(self):
        self.assertEqual(distance_yards("1f 80y"), 300)
        self.assertEqual(distance_yards("1f 110y"), 330)
        self.assertEqual(distance_yards("4f 110y"), 990)
        self.assertEqual(distance_yards("1m"), 1760)
        self.assertEqual(distance_yards("1m 1f 110y"), 2090)
        self.assertIsNone(distance_yards(""))

    def test_qh(self):
        self.assertTrue(is_quarter_horse("1f 80y", "Race 1"))
        self.assertTrue(is_quarter_horse("1f 110y", "Race 1"))
        self.assertFalse(is_quarter_horse("4f 110y", "Race 1"))
        self.assertFalse(is_quarter_horse("5f", "Race 1"))
        self.assertFalse(is_quarter_horse("6f 110y", "Race 1"))
        self.assertFalse(is_quarter_horse("1m", "Race 1"))
        self.assertTrue(is_quarter_horse("1m", "Race 2 - Quarter Horse Maiden"))

    def test_rides(self):
        plain = [{"cloth_number": i, "ride_status": "RUNNER", "horse": {"name": "H%d" % i}} for i in (1, 2, 3)]
        a = analyse_rides(plain)
        self.assertEqual((a["coupled"], a["ae"], a["runners"]), ([], [], 3))
        odd = [{"cloth_number": "1A", "ride_status": "RUNNER", "horse": {"name": "X"}},
               {"cloth_number": 2, "ride_status": "RESERVE", "horse": {"name": "Y"}},
               {"cloth_number": 2, "ride_status": "RUNNER", "horse": {"name": "Z"}}]
        a = analyse_rides(odd)
        self.assertEqual(len(a["coupled"]), 3)
        self.assertEqual(len(a["ae"]), 1)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    else:
        build()
