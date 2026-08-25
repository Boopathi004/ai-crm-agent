"""
Write tools. Split by risk:

- add_note is additive and reversible-in-spirit (you can always add another
  note) - it executes immediately.
- propose_update_deal_status / propose_assign_lead change state that matters
  (closing a deal, reassigning ownership). They NEVER write to the database
  themselves. They resolve the exact target, build a plain-language preview,
  and hand back a "confirm_required" result. Only execute_pending_action(),
  called after the user explicitly confirms, actually writes.

This is what stops "move the wrong deal to Won": the model can propose,
but it cannot execute without a human saying yes to the resolved preview.
"""
from datetime import datetime, timezone

from agent.entity_resolver import resolve_customer, resolve_deal
from tools.db import get_connection

VALID_STATUSES = ("New", "Contacted", "Won", "Lost")


def _log(conn, action_type: str, target_table: str, target_id: int, details: str):
    conn.execute(
        "INSERT INTO activity_log (actor, action_type, target_table, target_id, details) VALUES (?, ?, ?, ?, ?)",
        ("agent", action_type, target_table, target_id, details),
    )


def add_note(customer_name: str, note_text: str) -> dict:
    """Add a note to a customer's record. Low-risk - executes immediately."""
    resolved = resolve_customer(customer_name)
    if resolved["status"] != "found":
        return resolved
    customer = resolved["customer"]

    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO notes (customer_id, text, author) VALUES (?, ?, ?)",
        (customer["id"], note_text, "agent"),
    )
    _log(conn, "add_note", "notes", cur.lastrowid, f"Note added for {customer['name']}: {note_text}")
    conn.commit()
    conn.close()
    return {"status": "done", "message": f"Note added for {customer['name']}: \"{note_text}\""}


def propose_update_deal_status(customer_name: str, new_status: str, deal_title: str | None = None) -> dict:
    """Resolve the exact deal and return a preview - does NOT write to the DB."""
    new_status = (new_status or "").strip().title()
    if new_status not in VALID_STATUSES:
        return {"status": "error", "message": f"'{new_status}' isn't a valid status. Valid values: {', '.join(VALID_STATUSES)}."}

    resolved_customer = resolve_customer(customer_name)
    if resolved_customer["status"] != "found":
        return resolved_customer
    customer = resolved_customer["customer"]

    resolved_deal = resolve_deal(customer["id"], deal_title)
    if resolved_deal["status"] != "found":
        return resolved_deal
    deal = resolved_deal["deal"]

    pending = {
        "tool": "update_deal_status",
        "params": {"deal_id": deal["id"], "new_status": new_status},
        "preview": f"Move {customer['name']}'s deal \"{deal['title']}\" (${deal['value']:,.0f}) "
                   f"from {deal['status']} to {new_status}",
    }
    return {
        "status": "confirm_required",
        "pending_action": pending,
        "message": f"{pending['preview']}. Reply 'confirm' to proceed or 'cancel' to stop.",
    }


def propose_assign_lead(customer_name: str, salesperson: str, deal_title: str | None = None) -> dict:
    """Resolve the exact deal and return a preview - does NOT write to the DB."""
    resolved_customer = resolve_customer(customer_name)
    if resolved_customer["status"] != "found":
        return resolved_customer
    customer = resolved_customer["customer"]

    resolved_deal = resolve_deal(customer["id"], deal_title)
    if resolved_deal["status"] != "found":
        return resolved_deal
    deal = resolved_deal["deal"]

    pending = {
        "tool": "assign_lead",
        "params": {"deal_id": deal["id"], "salesperson": salesperson},
        "preview": f"Assign {customer['name']}'s deal \"{deal['title']}\" to {salesperson}",
    }
    return {
        "status": "confirm_required",
        "pending_action": pending,
        "message": f"{pending['preview']}. Reply 'confirm' to proceed or 'cancel' to stop.",
    }


def execute_pending_action(pending_action: dict) -> dict:
    """The only function that writes deal changes to the DB. Only called after
    the user has explicitly confirmed the exact preview shown above."""
    tool = pending_action["tool"]
    params = pending_action["params"]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    conn = get_connection()
    if tool == "update_deal_status":
        conn.execute(
            "UPDATE deals SET status = ?, updated_at = ? WHERE id = ?",
            (params["new_status"], now, params["deal_id"]),
        )
        _log(conn, "update_deal_status", "deals", params["deal_id"], f"Status -> {params['new_status']}")
    elif tool == "assign_lead":
        conn.execute(
            "UPDATE deals SET assigned_to = ?, updated_at = ? WHERE id = ?",
            (params["salesperson"], now, params["deal_id"]),
        )
        _log(conn, "assign_lead", "deals", params["deal_id"], f"Assigned -> {params['salesperson']}")
    else:
        conn.close()
        return {"status": "error", "message": f"Unknown pending action '{tool}'."}

    conn.commit()
    conn.close()
    return {"status": "done", "message": pending_action["preview"] + " - done."}
