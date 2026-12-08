"""An invented page in the layout of DoED's construction-licence table, for the government-source tests.

Projects, licence numbers, promoters and places are made up; only the layout (cells, DMS angles written with a
superscript o, BS dates, district in brackets, the totals line under the table) follows the real page.
"""

HEADER = """<tr><th>S No</th><th>Project</th><th>Capacity (MW)</th><th>River</th><th>Lic No</th><th>Isuue Date</th>
<th>Validity</th><th>Promoter</th><th>Address</th><th colspan="2">Latitiude N</th><th colspan="2">Longitude E</th>
<th>VDC/District</th></tr>"""


def angle(d, m, s):
    return f"{d}<sup>o</sup> {m}&#39; {s}&quot;"


ROWS = [
    # name, capacity, river, licence, issued (BS), valid to (BS), promoter, address, lat from/to, lon from/to, place
    ("Ghatte Khola HEP", "24.500", "Ghatte Khola", "AA-101", "2071-03-15", "2106-03-14", "Ghatte Hydro Pvt. Ltd.",
     "Kathmandu", (28, 15, 0), (28, 16, 0), (83, 58, 0), (83, 59, 0), "Lumle,Dhikur (Kaski)"),
    ("Rato Khola Upper HEP", "30.000", "Rato Khola", "AA-102", "2072-05-01", "2099-04-30", "Rato Energy Ltd.",
     "Lalitpur", (27, 40, 0), (27, 41, 0), (86, 5, 0), (86, 6, 0), "Jiri (Dolakha)"),
    ("Seti Pani HEP", "10.000", "Seti Pani", "AA-103", "2075-01-01", "2110-01-01", "Pani Bijuli Co.",
     "Pokhara", (29, 1, 0), (29, 2, 0), (81, 1, 0), (81, 2, 0), "Somewhere (Atlantis)"),
]


def page(rows=ROWS, total_count=None, total_mw=None, updated="October 15, 2026", extra_row=""):
    body = []
    for n, (name, cap, river, lic, issued, valid, promoter, address, la1, la2, lo1, lo2, place) in enumerate(rows, 1):
        body.append(
            f"<tr><td>{n}</td><td>{name}</td><td>{cap}</td><td>{river}</td><td>{lic}</td><td>{issued}</td>"
            f"<td>{valid}</td><td>{promoter}</td><td>{address}</td><td>{angle(*la1)}</td><td>{angle(*la2)}</td>"
            f"<td>{angle(*lo1)}</td><td>{angle(*lo2)}</td><td>{place}</td></tr>")
    count = len(rows) if total_count is None else total_count
    mw = sum(float(r[1]) for r in rows) if total_mw is None else total_mw
    return (f"<html><body><h2>Construction License (Hydro &gt; 1 MW)</h2><table border=\"1\">{HEADER}"
            f"{''.join(body)}{extra_row}</table><p>Total capacity for {count} projects = {mw:.3f} MW</p>"
            f"<p>Updated on - {updated}</p></body></html>")
