"""
Wipes and rebuilds data/crm.db with a small, realistic mock dataset.

Run directly:  python -m db.seed_data
"""
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.db import DB_PATH  # noqa: E402

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def days_ago(n: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=n)).strftime("%Y-%m-%d %H:%M:%S")


CUSTOMERS = [
    # name, email, phone, company
    ("Ravi Kumar", "ravi.kumar@example.com", "9840011122", "Kumar Textiles"),
    ("Priya Shankar", "priya.s@example.com", "9840022233", "Green Leaf Cafe"),
    ("Arjun Menon", "arjun.menon@example.com", "9840033344", "Menon Auto Works"),
    ("Divya Bala", "divya.bala@example.com", "9840044455", "Bala Digital Studio"),
    ("Suresh Iyer", "suresh.iyer@example.com", "9840055566", "Iyer Fitness Center"),
    ("Meena Rajan", "meena.rajan@example.com", "9840066677", "Rajan Home Decor"),
    ("Karthik Raja", "karthik.raja@example.com", "9840077788", "Raja Electricals"),
    ("Lakshmi Narayanan", "lakshmi.n@example.com", "9840088899", "Narayanan Bakery"),
]

# (customer_index, title, value, status, assigned_to, updated_days_ago)
DEALS = [
    (0, "Website redesign", 15000, "Contacted", "Anita", 20),   # >10k, stale -> should surface
    (1, "Menu + online ordering site", 8000, "New", "Ravi S.", 2),
    (2, "Service booking landing page", 12000, "Contacted", "Anita", 3),
    (3, "Portfolio site refresh", 6000, "Won", "Ravi S.", 5),
    (4, "Gym membership landing page", 11000, "Contacted", "Anita", 18),  # >10k, stale
    (5, "Catalog + WhatsApp inquiry site", 9000, "New", "Ravi S.", 1),
    (6, "Business site + Google listing", 7000, "Lost", "Anita", 30),
    (7, "Bakery storefront site", 13500, "Contacted", "Ravi S.", 6),
]

NOTES = [
    (0, 0, "Sent initial proposal and pricing sheet.", "Anita", 25),
    (0, 0, "Customer asked for a follow-up call next week.", "Anita", 21),
    (4, 4, "Demo call completed, customer liked the layout.", "Anita", 19),
    (2, 2, "Requested a booking calendar integration.", "Anita", 3),
]


def seed():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA_PATH.read_text())

    customer_ids = []
    for name, email, phone, company in CUSTOMERS:
        cur = conn.execute(
            "INSERT INTO customers (name, email, phone, company) VALUES (?, ?, ?, ?)",
            (name, email, phone, company),
        )
        customer_ids.append(cur.lastrowid)

    deal_ids = []
    for cust_idx, title, value, status, assigned_to, days_stale in DEALS:
        ts = days_ago(days_stale)
        cur = conn.execute(
            """INSERT INTO deals (customer_id, title, value, status, assigned_to, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (customer_ids[cust_idx], title, value, status, assigned_to, ts, ts),
        )
        deal_ids.append(cur.lastrowid)

    for cust_idx, deal_idx, text, author, days_old in NOTES:
        conn.execute(
            "INSERT INTO notes (customer_id, deal_id, text, author, created_at) VALUES (?, ?, ?, ?, ?)",
            (customer_ids[cust_idx], deal_ids[deal_idx], text, author, days_ago(days_old)),
        )

    conn.commit()
    conn.close()
    print(f"Seeded {len(customer_ids)} customers, {len(deal_ids)} deals, {len(NOTES)} notes -> {DB_PATH}")


if __name__ == "__main__":
    seed()
