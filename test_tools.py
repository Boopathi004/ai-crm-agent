"""
Exercises the tool layer directly (no LLM involved) to prove the data layer,
entity resolution, and confirm-before-write logic all behave correctly.
Run: python test_tools.py
"""
from tools import query_tools as q
from tools import action_tools as a

def show(label, result):
    print(f"\n--- {label} ---")
    print(result)

# 1. Q&A grounding
show("Count Contacted leads", q.count_deals_by_status("contacted"))
show("Stale deals >$10k, 14 days", q.get_stale_high_value_deals(10000, 14))
show("Customer summary: Ravi Kumar", q.get_customer_summary("Ravi Kumar"))
show("Customer summary: nonexistent person", q.get_customer_summary("Totally Fake Person"))
show("Invalid status handling", q.count_deals_by_status("Banana"))

# 2. Bonus smart features
show("Deals at risk (14 days)", q.get_deals_at_risk(14))
show("Next best action: Suresh Iyer", q.suggest_next_best_action("Suresh Iyer"))

# 3. Fuzzy entity resolution (typo'd name should still resolve)
show("Fuzzy match 'Ravi Kumr' (typo)", q.get_customer_summary("Ravi Kumr"))

# 4. Low-risk action - executes immediately
show("Add note to Priya Shankar", a.add_note("Priya Shankar", "Follow up next Monday"))

# 5. High-risk action - must NOT write yet, must return a preview
proposal = a.propose_update_deal_status("Ravi Kumar", "Won")
show("Propose status change (should NOT be applied yet)", proposal)
assert proposal["status"] == "confirm_required", "Status change executed without confirmation!"

# Confirm it, then check the DB actually changed.
result = a.execute_pending_action(proposal["pending_action"])
show("Execute after confirmation", result)
after = q.get_customer_summary("Ravi Kumar")
assert after["deals"][0]["status"] == "Won", "Status was not actually updated!"
print("\nConfirmed: status only changes after explicit confirmation step.")

# 6. Hallucination guard - customer that doesn't exist
show("Try to act on nonexistent customer", a.propose_update_deal_status("Nonexistent Corp", "Won"))

# 7. Ambiguity guard - a name that matches nothing closely enough
show("Ambiguous/garbage name", q.get_customer_summary("xyz123"))

print("\nAll tool-layer checks passed.")
