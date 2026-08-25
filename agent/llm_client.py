"""
Drives one turn of the conversation:

1. Send the user's message + conversation history to Gemini, with the tool
   schema attached.
2. If Gemini calls a tool, run the real Python function, feed the result
   back, and let Gemini phrase the final answer from that result.
3. If a tool comes back with status "confirm_required", stash the pending
   action so app.py can short-circuit the NEXT message (a "confirm"/"cancel"
   reply) without going back through the LLM at all - that's what
   guarantees a confirmed action executes exactly what was previewed.
"""
import os

from google import genai
from google.genai import types

from agent import tool_schema
from agent.system_prompt import SYSTEM_PROMPT

MODEL_NAME = "gemini-3.6-flash"
MAX_TOOL_ROUNDS = 4


def get_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Export it before running the app, e.g.\n"
            "  export GEMINI_API_KEY=your-key-here"
        )
    return genai.Client(api_key=api_key)


def run_turn(client: genai.Client, history: list, user_message: str):
    """
    history: list of types.Content from previous turns (role 'user'/'model').
    Returns (reply_text, updated_history, pending_action_or_None).
    """
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=[types.Tool(function_declarations=tool_schema.FUNCTION_DECLARATIONS)],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    contents = list(history) + [types.Content(role="user", parts=[types.Part.from_text(text=user_message)])]
    pending_action = None

    for _ in range(MAX_TOOL_ROUNDS):
        response = client.models.generate_content(model=MODEL_NAME, contents=contents, config=config)
        calls = response.function_calls

        if not calls:
            reply_text = response.text or "I'm not sure how to answer that - could you rephrase?"
            contents.append(response.candidates[0].content)
            return reply_text, contents, pending_action

        contents.append(response.candidates[0].content)

        response_parts = []
        for call in calls:
            fn = tool_schema.TOOL_REGISTRY.get(call.name)
            if fn is None:
                result = {"error": f"Unknown tool '{call.name}'."}
            else:
                try:
                    result = fn(**(call.args or {}))
                except Exception as e:  # noqa: BLE001 - surface any tool error back to the model
                    result = {"error": f"Tool '{call.name}' failed: {e}"}

            if isinstance(result, dict) and result.get("status") == "confirm_required":
                pending_action = result["pending_action"]

            response_parts.append(
                types.Part.from_function_response(
                    name=call.name,
                    response=result if isinstance(result, dict) else {"result": result},
                )
            )
        contents.append(types.Content(role="user", parts=response_parts))

    return "That request needed more steps than I could resolve - could you simplify it?", contents, pending_action
