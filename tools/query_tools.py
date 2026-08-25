"""
Read-only tools. These never modify data, so they execute immediately -
no confirmation step needed. Every function returns real rows from SQLite
(or an explicit empty/error result) - never a value the LLM invented.
"""
from datetime import datetime, timedelta, timezone

from agent.entity_resolver import resolve_customer
from tools.db import get_connection

VALID_STATUSES = ("New", "Contacted", "Won", "Lost")


def _validate_status(status: str):
    status = (status or "").strip().title()
    if status not in VALID_STATUSES:
        return None, {"error": f"'{status}' isn't a valid status. Valid values: {', '.join(VALID_STATUSES)}."}
    return status, None


def count_deals_by_status(status: str) -> dict:
    """How many deals/leads currently sit in a given status."""
    status, err = _validate_status(status)
    if err:
        return err
    conn = get_connection()
    n = conn.execute("SELECT COUNT(*) FROM deals WHERE status = ?", (status,)).fetchone()[0]
    conn.close()
    return {"status": status, "count": n}


def list_deals_by_status(status: str) -> dict:
    """All deals currently in a given status, with customer names attached."""
    status, err = _validate_status(status)
    if err:
        return err
    conn = get_connection()
    rows = conn.execute(
        """SELECT deals.id, deals.title, deals.value, deals.status, deals.assigned_to,
                  deals.updated_at, customers.name AS customer_name
           FROM deals JOIN customers ON deals.customer_id = customers.id
           WHERE deals.status = ?
           ORDER BY deals.updated_at DESC""",
        (status,),
    ).fetchall()
    conn.close()
    return {"status": status, "count": len(rows), "deals": [dict(r) for r in rows]}


def get_stale_high_value_deals(min_value: float = 0, days_since_update: int = 14) -> dict:
    """Open deals worth at least min_value that haven't been touched in N days."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days_since_update)).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    rows = conn.execute(
        """SELECT deals.id, deals.title, deals.value, deals.status, deals.updated_at,
                  customers.name AS customer_name
           FROM deals JOIN customers ON deals.customer_id = customers.id
           WHERE deals.value >= ? AND deals.updated_at <= ? AND deals.status NOT IN ('Won','Lost')
           ORDER BY deals.updated_at ASC""",
        (min_value, cutoff),
    ).fetchall()
    conn.close()
    return {
        "min_value": min_value,
        "days_since_update": days_since_update,
        "count": len(rows),
        "deals": [dict(r) for r in rows],
    }


def get_customer_summary(customer_name: str) -> dict:
    """Everything on file for one customer: profile, deals, and note history."""
    resolved = resolve_customer(customer_name)
    if resolved["status"] != "found":
        return resolved
    customer = resolved["customer"]
    conn = get_connection()
    deals = conn.execute(
        "SELECT id, title, value, status, assigned_to, updated_at FROM deals WHERE customer_id = ?",
        (customer["id"],),
    ).fetchall()
    notes = conn.execute(
        "SELECT text, author, created_at FROM notes WHERE customer_id = ? ORDER BY created_at ASC",
        (customer["id"],),
    ).fetchall()
    conn.close()
    return {
        "status": "found",
        "customer": customer,
        "deals": [dict(r) for r in deals],
        "notes": [dict(r) for r in notes],
    }


def get_deals_at_risk(days_since_update: int = 14) -> dict:
    """Bonus 'smart' feature: open deals with no activity in N days - flagged as going cold."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days_since_update)).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    rows = conn.execute(
        """SELECT deals.id, deals.title, deals.value, deals.status, deals.updated_at,
                  customers.name AS customer_name
           FROM deals JOIN customers ON deals.customer_id = customers.id
           WHERE deals.status NOT IN ('Won','Lost') AND deals.updated_at <= ?
           ORDER BY deals.updated_at ASC""",
        (cutoff,),
    ).fetchall()
    conn.close()
    return {"days_since_update": days_since_update, "count": len(rows), "at_risk_deals": [dict(r) for r in rows]}


def suggest_next_best_action(customer_name: str) -> dict:
    """Bonus 'smart' feature: rule-based next-action suggestion per open deal.

    The suggestion text comes from fixed rules over real deal age/value/status,
    not from the LLM improvising - it only phrases what this function returns.
    """
    resolved = resolve_customer(customer_name)
    if resolved["status"] != "found":
        return resolved
    customer = resolved["customer"]
    conn = get_connection()
    deals = conn.execute(
        "SELECT id, title, value, status, updated_at FROM deals WHERE customer_id = ? ORDER BY updated_at DESC",
        (customer["id"],),
    ).fetchall()
    conn.close()

    if not deals:
        return {"status": "found", "customer": customer["name"], "suggestions": [], "note": "No deals on file."}

    now = datetime.now(timezone.utc)
    suggestions = []
    for row in deals:
        d = dict(row)
        if d["status"] in ("Won", "Lost"):
            continue
        updated = datetime.strptime(d["updated_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        days_stale = (now - updated).days

        if d["status"] == "New":
            rule = "No contact logged yet - make the first outreach call or email."
        elif d["status"] == "Contacted" and days_stale >= 14:
            rule = f"No activity in {days_stale} days - this deal is going cold, send a follow-up now."
        elif d["status"] == "Contacted" and d["value"] >= 10000:
            rule = "High-value deal in progress - consider looping in a senior salesperson."
        else:
            rule = "Recently touched and progressing - keep the current follow-up cadence."

        suggestions.append(
            {
                "deal": d["title"],
                "value": d["value"],
                "status": d["status"],
                "days_since_update": days_stale,
                "suggestion": rule,
            }
        )

    return {"status": "found", "customer": customer["name"], "suggestions": suggestions}
