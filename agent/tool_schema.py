"""
Maps every tool the LLM is allowed to call to (a) its Python implementation
and (b) the JSON schema Gemini needs to know how to call it. This is the
ONLY place the model's requests can turn into real function calls - there
is no path from model output to raw SQL.
"""
from google.genai import types

from tools import action_tools, query_tools

TOOL_REGISTRY = {
    "count_deals_by_status": query_tools.count_deals_by_status,
    "list_deals_by_status": query_tools.list_deals_by_status,
    "get_stale_high_value_deals": query_tools.get_stale_high_value_deals,
    "get_customer_summary": query_tools.get_customer_summary,
    "get_deals_at_risk": query_tools.get_deals_at_risk,
    "suggest_next_best_action": query_tools.suggest_next_best_action,
    "add_note": action_tools.add_note,
    "propose_update_deal_status": action_tools.propose_update_deal_status,
    "propose_assign_lead": action_tools.propose_assign_lead,
}

_STATUS_ENUM = ["New", "Contacted", "Won", "Lost"]

FUNCTION_DECLARATIONS = [
    types.FunctionDeclaration(
        name="count_deals_by_status",
        description="Count how many deals/leads currently have a given status.",
        parameters_json_schema={
            "type": "object",
            "properties": {"status": {"type": "string", "enum": _STATUS_ENUM}},
            "required": ["status"],
        },
    ),
    types.FunctionDeclaration(
        name="list_deals_by_status",
        description="List all deals currently in a given status.",
        parameters_json_schema={
            "type": "object",
            "properties": {"status": {"type": "string", "enum": _STATUS_ENUM}},
            "required": ["status"],
        },
    ),
    types.FunctionDeclaration(
        name="get_stale_high_value_deals",
        description="Find open deals worth at least min_value that haven't been "
                     "updated in days_since_update days.",
        parameters_json_schema={
            "type": "object",
            "properties": {
                "min_value": {"type": "number", "description": "Minimum deal value in dollars."},
                "days_since_update": {"type": "integer", "description": "Minimum days since last update."},
            },
            "required": ["min_value", "days_since_update"],
        },
    ),
    types.FunctionDeclaration(
        name="get_customer_summary",
        description="Get a customer's profile, all their deals, and their full note/conversation "
                     "history. Use this for 'summarize my history with X' type questions.",
        parameters_json_schema={
            "type": "object",
            "properties": {"customer_name": {"type": "string"}},
            "required": ["customer_name"],
        },
    ),
    types.FunctionDeclaration(
        name="get_deals_at_risk",
        description="Flag open deals that haven't had any activity in N days - deals going cold.",
        parameters_json_schema={
            "type": "object",
            "properties": {"days_since_update": {"type": "integer", "description": "Default 14."}},
        },
    ),
    types.FunctionDeclaration(
        name="suggest_next_best_action",
        description="Suggest the next best action to take on a customer's open deal(s), "
                     "based on deal age, status, and value.",
        parameters_json_schema={
            "type": "object",
            "properties": {"customer_name": {"type": "string"}},
            "required": ["customer_name"],
        },
    ),
    types.FunctionDeclaration(
        name="add_note",
        description="Add a note to a customer's record. Applies immediately, no confirmation needed.",
        parameters_json_schema={
            "type": "object",
            "properties": {
                "customer_name": {"type": "string"},
                "note_text": {"type": "string"},
            },
            "required": ["customer_name", "note_text"],
        },
    ),
    types.FunctionDeclaration(
        name="propose_update_deal_status",
        description="Prepare a deal status change for the user to confirm. Does NOT apply the "
                     "change - only call this, then relay the confirmation prompt to the user.",
        parameters_json_schema={
            "type": "object",
            "properties": {
                "customer_name": {"type": "string"},
                "new_status": {"type": "string", "enum": _STATUS_ENUM},
                "deal_title": {"type": "string", "description": "Optional - only needed if the customer has multiple deals."},
            },
            "required": ["customer_name", "new_status"],
        },
    ),
    types.FunctionDeclaration(
        name="propose_assign_lead",
        description="Prepare a lead/deal assignment for the user to confirm. Does NOT apply the "
                     "change - only call this, then relay the confirmation prompt to the user.",
        parameters_json_schema={
            "type": "object",
            "properties": {
                "customer_name": {"type": "string"},
                "salesperson": {"type": "string"},
                "deal_title": {"type": "string", "description": "Optional - only needed if the customer has multiple deals."},
            },
            "required": ["customer_name", "salesperson"],
        },
    ),
]
