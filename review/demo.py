"""Invented people, locations and identifier formats. No external data."""
import csv
from io import StringIO
from math import log2
from random import Random

from .ingest import Queue, load_queue

FIELDS = (
    "unique_id", "surname", "first_name", "middle_name", "date_of_birth",
    "identification_number", "unit_number", "building_number", "street_name",
    "street_type", "municipality", "postal_code", "registration_effective_date",
    "record_status",
)


def _demo_scores(queue: Queue) -> Queue:
    # Enrich only built-in demos after hashing so saved reviews still load.
    probabilities = queue.rows["match_probability"].astype(float)
    queue.rows["match_weight"] = [f"{log2(p / (1 - p)):.5f}" for p in probabilities]
    return queue


def demo_queue() -> Queue:
    return _demo_scores(load_queue("Synthetic demo.csv", demo_csv()))


def demo_csv(count: int = 120) -> bytes:
    rng = Random(410)
    names = [
        ("MacKenzie", "Mackenzie", "Catherine", "Katherine"),
        ("Chen", "Cheng", "Evan", "Ivan"),
        ("O’Neill", "O'Neil", "Marina", "Maria"),
        ("Patel", "Patel", "Nisha", "Nishaa"),
        ("Tremblay", "Tremblay", "Renée", "Renee"),
        ("Silva", "Da Silva", "Gabriel", "Gabe"),
        ("Okafor", "Okafor", "Ada", "Adah"),
    ]
    output = StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow([f"{f}_{side}" for f in FIELDS for side in "lr"] + ["match_probability"])
    for i in range(count):
        surname, variant, first, alias = names[i % len(names)]
        day, month = rng.randint(1, 12), rng.randint(1, 12)
        year = rng.randint(1945, 2002)
        left = dict(zip(FIELDS, (
            f"VR-{104285 + i * 23}", surname, first,
            rng.choice(["Alex", "Jordan", "Lee", "Jean"]),
            f"{year}-{month:02}-{day:02}", f"DX{rng.randrange(10**7):07}",
            "" if i % 3 == 0 else str(rng.randint(1, 105)), str(rng.randint(10, 5999)),
            rng.choice(["Cedar Ridge", "Larkspur", "Juniper", "Aspen Grove"]),
            rng.choice(["Avenue", "Road", "Street"]), rng.choice(["Westhaven", "Alder Bay"]),
            f"Z{rng.randrange(10)}K 2R{rng.randrange(10)}", f"201{rng.randrange(10)}-04-18",
            "Active",
        ), strict=True))
        right = dict(left, unique_id=f"VR-{108792 + i * 31}")
        case = i % 6
        if case in (0, 1, 5):
            right.update(surname=variant, registration_effective_date="2021-04-18")
        if case in (0, 2):
            right.update(middle_name="", street_type=left["street_type"][:2])
        if case in (1, 3):
            right.update(first_name=alias, date_of_birth=f"{year}-{day:02}-{month:02}")
        if case == 2:
            right.update(unit_number="17", building_number="85", street_name="Cobalt")
        if case == 4:
            left["identification_number"] = ""
        if case == 5:
            right.update(first_name=names[(i+2) % len(names)][2], record_status="Inactive",
                         identification_number=f"DX{rng.randrange(10**7):07}")
        writer.writerow([r[f] for f in FIELDS for r in (left, right)] +
                        [round(rng.uniform(0.25, 0.99), 5)])
    return output.getvalue().encode("utf-8")


def cluster_demo() -> Queue:
    """Independent demo queue, leaving the original prediction file and reviews intact."""
    data = """cluster_id,source_dataset,unique_id,surname,first_name,middle_name,date_of_birth,unit_number,building_number,street_name,municipality,postal_code,record_status
C-001,North,0017,MacKenzie,Catherine,Jean,1978-03-11,2,410,Juniper,Westhaven,Z2K 2R3,Active
C-001,Central,0104,Mackenzie,Cathy,,1978-03-11,2,410,Juniper,West Haven,Z2K 2R3,Active
C-001,North,0206,MacKenzie,Catherine,J,1978-11-03,,410,Juniper,Westhaven,Z2K 2R3,Inactive
C-001,Central,0221,MacKenzie,Clare,May,1984-07-14,5,410,Juniper,Westhaven,Z2K 2R3,Active
C-002,North,0035,Silva,Gabriel,,1965-09-08,,801,Cedar Ridge,Alder Bay,Z1K 2R5,Active
C-002,Central,0035,Da Silva,Gabe,,1965-09-08,,801,Cedar Ridge,Alderbay,Z1K 2R5,Inactive
C-002,Central,0318,Silva,Gabriel,Lee,1965-09-08,4,808,Cedar Ridge,Alder Bay,Z1K 2R5,Active
"""
    queue = load_queue("Synthetic clusters.csv", data.encode("utf-8"))
    queue.rows["match_probability"] = ["0.972", "0.913", "0.084", "0.967", "0.124"]
    return _demo_scores(queue)
