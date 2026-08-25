"""
Every tool that touches a specific customer or deal goes through here first.

The LLM only ever supplies free-text names ("Ravi", "the bakery guy's deal").
This module is the single place that turns that text into a real row id -
or explicitly refuses to guess. Nothing downstream is allowed to pick a
"probably right" match on its own.
"""
from rapidfuzz import fuzz, process

from tools.db import get_connection

FUZZY_THRESHOLD = 82   # below this, we don't trust the match at all
CLEAR_WINNER_GAP = 15  # top match must beat runner-up by this much to auto-pick


def resolve_customer(name: str) -> dict:
    if not name or not name.strip():
        return {"status": "not_found", "message": "No customer name was given."}

    conn = get_connection()
    rows = conn.execute("SELECT id, name, email, company FROM customers").fetchall()
    conn.close()

    if not rows:
        return {"status": "not_found", "message": "There are no customers in the CRM yet."}

    by_name = {r["name"]: dict(r) for r in rows}

    # 1. Exact, case-insensitive match always wins outright - no fuzziness needed.
    for n, row in by_name.items():
        if n.strip().lower() == name.strip().lower():
            return {"status": "found", "customer": row}

    # 2. Fuzzy match against all customer names in the CRM.
    matches = process.extract(name, list(by_name.keys()), scorer=fuzz.WRatio, limit=3)
    good = [m for m in matches if m[1] >= FUZZY_THRESHOLD]

    if not good:
        return {"status": "not_found", "message": f"No customer matching '{name}' was found in the CRM."}

    if len(good) == 1 or (good[0][1] - good[1][1] >= CLEAR_WINNER_GAP):
        return {"status": "found", "customer": by_name[good[0][0]]}

    return {
        "status": "ambiguous",
        "message": f"'{name}' could match more than one customer. Which one did you mean?",
        "candidates": [m[0] for m in good],
    }


def resolve_deal(customer_id: int, deal_title: str | None = None) -> dict:
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, title, value, status, updated_at FROM deals WHERE customer_id = ?",
        (customer_id,),
    ).fetchall()
    conn.close()

    if not rows:
        return {"status": "not_found", "message": "This customer has no deals on file."}

    if deal_title:
        by_title = {r["title"]: dict(r) for r in rows}
        matches = process.extract(deal_title, list(by_title.keys()), scorer=fuzz.WRatio, limit=3)
        good = [m for m in matches if m[1] >= FUZZY_THRESHOLD]
        if not good:
            return {"status": "not_found", "message": f"No deal titled '{deal_title}' found for this customer."}
        if len(good) == 1 or (good[0][1] - good[1][1] >= CLEAR_WINNER_GAP):
            return {"status": "found", "deal": by_title[good[0][0]]}
        return {
            "status": "ambiguous",
            "message": "More than one deal matches that title. Which one did you mean?",
            "candidates": [m[0] for m in good],
        }

    if len(rows) == 1:
        return {"status": "found", "deal": dict(rows[0])}

    return {
        "status": "ambiguous",
        "message": "This customer has more than one deal - which one do you mean?",
        "candidates": [f"{r['title']} (#{r['id']}, {r['status']})" for r in rows],
    }
