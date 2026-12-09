"""Invented pages in the layout of DoED's hydro tables (generation licences; power plants), for the source tests.

Projects, licence numbers, promoters and places are made up; only the layout (cells, DMS angles written with a
superscript o, BS dates, district in brackets, the totals line under the table) follows the real page.
"""

HEADER = """<tr><th>S No</th><th>Project</th><th>Capacity (MW)</th><th>River</th><th>Lic No</th><th>Isuue Date</th>
<th>Validity</th><th>Promoter</th><th>Address</th><th colspan="2">Latitiude N</th><th colspan="2">Longitude E</th>
<th>VDC/District</th>{extra}</tr>"""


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


# Plants in operation: the same columns and a commercial operation date. Two old plants share licence 1_gtd.
PLANTS = [
    ("Kalo Khola HEP", "12.000", "Kalo Khola", "1_gtd", "2051-11-01", "2101-10-29", "Nepal Electricity Authority",
     "", (27, 30, 0), (27, 31, 0), (85, 10, 0), (85, 11, 0), "Bhimphedi (Makawanpur)"),
    ("Seto Khola HEP", "8.000", "Seto Khola", "1_gtd", "2051-12-06", "2101-11-30", "Nepal Electricity Authority",
     "", (27, 32, 0), (27, 33, 0), (85, 8, 0), (85, 9, 0), "Sahure,Hawa (Dolakha) Betali (Ramechhap)"),
    ("Ghatte Khola HEP", "24.500", "Ghatte Khola", "AA-101", "2071-03-15", "2106-03-14", "Ghatte Hydro Pvt. Ltd.",
     "Kathmandu", (28, 15, 0), (28, 16, 0), (83, 58, 0), (83, 59, 0), "Lumle,Dhikur (Kaski)"),
]
PLANT_COD = ["2057-03-27", "0000-00-00", "2078-02-10"]


def page(rows=ROWS, total_count=None, total_mw=None, updated="October 15, 2026", extra_row="", cod=None):
    body = []
    for n, (name, cap, river, lic, issued, valid, promoter, address, la1, la2, lo1, lo2, place) in enumerate(rows, 1):
        tail = f"<td>{cod[n - 1]}</td>" if cod else ""
        body.append(
            f"<tr><td>{n}</td><td>{name}</td><td>{cap}</td><td>{river}</td><td>{lic}</td><td>{issued}</td>"
            f"<td>{valid}</td><td>{promoter}</td><td>{address}</td><td>{angle(*la1)}</td><td>{angle(*la2)}</td>"
            f"<td>{angle(*lo1)}</td><td>{angle(*lo2)}</td><td>{place}</td>{tail}</tr>")
    count = len(rows) if total_count is None else total_count
    mw = sum(float(r[1]) for r in rows) if total_mw is None else total_mw
    header = HEADER.format(extra="<th>C O D</th>" if cod else "")
    return (f"<html><body><h2>Hydro &gt; 1 MW</h2><table border=\"1\">{header}"
            f"{''.join(body)}{extra_row}</table><p>Total capacity for {count} projects = {mw:.3f} MW</p>"
            f"<p>Updated on - {updated}</p></body></html>")


def plants_page(**kw):
    return page(rows=PLANTS, cod=PLANT_COD, **kw)
