import os

import streamlit as st
from google import genai
from google.genai import types

from agent import llm_client
from tools import action_tools, query_tools

st.set_page_config(page_title="CRM Agent", page_icon="", layout="wide")

st.markdown(
    """
    <style>
    :root {
        --ink: #20303a;
        --muted: #64737b;
        --panel: rgba(255, 255, 255, 0.82);
        --line: #d8dedb;
        --accent: #c85c4a;
    }
    .stApp {
        background: radial-gradient(circle at 8% 0%, #e8f0ee 0, transparent 34%),
                    linear-gradient(135deg, #f7f5f0 0%, #edf1ef 100%);
        color: var(--ink);
    }
    [data-testid="stSidebar"] { background: #20303a; }
    [data-testid="stSidebar"] * { color: #f4f1ea; }
    [data-testid="stSidebar"] [data-testid="stMetricValue"] { color: #f3c7bb; }
    .crm-header {
        padding: 1.3rem 0 1rem;
        border-bottom: 1px solid var(--line);
        margin-bottom: 1.2rem;
    }
    .crm-kicker {
        color: var(--accent);
        font-size: 0.74rem;
        font-weight: 700;
        letter-spacing: 0.12em;
        text-transform: uppercase;
        margin-bottom: 0.35rem;
    }
    .crm-header h1 { color: var(--ink); font-size: 2.55rem; line-height: 1.05; margin: 0; }
    .crm-header p { color: var(--muted); font-size: 1rem; margin: 0.55rem 0 0; }
    .crm-card {
        background: var(--panel);
        border: 1px solid var(--line);
        border-radius: 8px;
        padding: 1rem 1.1rem;
        min-height: 118px;
        box-shadow: 0 8px 24px rgba(32, 48, 58, 0.05);
    }
    .crm-card strong { color: var(--ink); display: block; margin-bottom: 0.35rem; }
    .crm-card span { color: var(--muted); font-size: 0.9rem; line-height: 1.45; }
    .crm-section-label { color: var(--ink); font-size: 0.9rem; font-weight: 700; margin: 1.25rem 0 0.65rem; }
    </style>
    """,
    unsafe_allow_html=True,
)

CONFIRM_WORDS = {"confirm", "yes", "y", "do it", "go ahead", "proceed", "yep", "sure"}
CANCEL_WORDS = {"cancel", "no", "n", "stop", "nevermind", "never mind", "don't"}

# ---------- session state ----------
if "display_history" not in st.session_state:
    st.session_state.display_history = []  # [{"role": "user"/"assistant", "text": ...}]
if "gemini_history" not in st.session_state:
    st.session_state.gemini_history = []  # list[types.Content]
if "pending_action" not in st.session_state:
    st.session_state.pending_action = None

# ---------- sidebar: API key + live DB snapshot ----------
with st.sidebar:
    st.subheader("Gemini API key")
    env_key = os.environ.get("GEMINI_API_KEY")
    if env_key:
        st.success("Using GEMINI_API_KEY from environment.")
        api_key = env_key
    else:
        api_key = st.text_input("Paste your Gemini API key", type="password")
        st.caption("Only kept for this session - not written anywhere.")

    st.divider()
    st.subheader("CRM snapshot")
    for status in query_tools.VALID_STATUSES:
        st.metric(status, query_tools.count_deals_by_status(status)["count"])

    st.divider()
    st.subheader("Recent agent activity")
    from tools.db import get_connection
    conn = get_connection()
    rows = conn.execute(
        "SELECT action_type, details, timestamp FROM activity_log ORDER BY id DESC LIMIT 8"
    ).fetchall()
    conn.close()
    if rows:
        for r in rows:
            st.caption(f"**{r['action_type']}** - {r['details']} ({r['timestamp'][:16]})")
    else:
        st.caption("No actions taken yet.")

st.markdown(
    """
    <div class="crm-header">
        <div class="crm-kicker">Customer operations workspace</div>
        <h1>CRM Agent</h1>
        <p>Turn customer and deal data into a clear next step. Ask a question, find a record, or prepare an update for confirmation.</p>
    </div>
    <div class="crm-section-label">What can you work on today?</div>
    """,
    unsafe_allow_html=True,
)

overview = st.columns(3)
with overview[0]:
    st.markdown('<div class="crm-card"><strong>Inspect the pipeline</strong><span>Find open deals, compare stages, and surface valuable opportunities that have gone quiet.</span></div>', unsafe_allow_html=True)
with overview[1]:
    st.markdown('<div class="crm-card"><strong>Understand a customer</strong><span>Pull together deal history, notes, ownership, and a grounded recommendation for the next conversation.</span></div>', unsafe_allow_html=True)
with overview[2]:
    st.markdown('<div class="crm-card"><strong>Keep records current</strong><span>Add a note immediately. Status changes and reassignments are previewed before anything is saved.</span></div>', unsafe_allow_html=True)

st.markdown('<div class="crm-section-label">Ask the agent</div>', unsafe_allow_html=True)

if not api_key:
    st.info("Add your Gemini API key in the sidebar to start chatting.")
    st.stop()

try:
    client = genai.Client(api_key=api_key)
except Exception as e:
    st.error(f"Couldn't set up the Gemini client: {e}")
    st.stop()

# ---------- render history ----------
for msg in st.session_state.display_history:
    with st.chat_message(msg["role"]):
        st.markdown(msg["text"])

# ---------- handle new input ----------
user_message = st.chat_input("e.g. 'How many leads are Contacted?' or 'Move Ravi Kumar's deal to Won'")

if user_message:
    st.session_state.display_history.append({"role": "user", "text": user_message})
    with st.chat_message("user"):
        st.markdown(user_message)

    normalized = user_message.strip().lower()

    # --- Case 1: there's a pending state-changing action awaiting confirmation ---
    if st.session_state.pending_action is not None:
        if normalized in CONFIRM_WORDS:
            result = action_tools.execute_pending_action(st.session_state.pending_action)
            reply = result["message"]
            st.session_state.pending_action = None
            # Keep the model's own conversation history in sync so later turns
            # know this actually happened.
            st.session_state.gemini_history.append(
                types.Content(role="user", parts=[types.Part.from_text(text=user_message)])
            )
            st.session_state.gemini_history.append(
                types.Content(role="model", parts=[types.Part.from_text(text=reply)])
            )
        elif normalized in CANCEL_WORDS:
            reply = "Cancelled - nothing was changed."
            st.session_state.pending_action = None
            st.session_state.gemini_history.append(
                types.Content(role="user", parts=[types.Part.from_text(text=user_message)])
            )
            st.session_state.gemini_history.append(
                types.Content(role="model", parts=[types.Part.from_text(text=reply)])
            )
        else:
            # User moved on without confirming - drop the stale proposal and
            # process this as a normal new message instead of guessing intent.
            st.session_state.pending_action = None
            reply, updated_history, pending = llm_client.run_turn(
                client, st.session_state.gemini_history, user_message
            )
            st.session_state.gemini_history = updated_history
            st.session_state.pending_action = pending

    # --- Case 2: normal turn through the agent ---
    else:
        try:
            reply, updated_history, pending = llm_client.run_turn(
                client, st.session_state.gemini_history, user_message
            )
            st.session_state.gemini_history = updated_history
            st.session_state.pending_action = pending
        except Exception as e:
            reply = f"Something went wrong talking to Gemini: {e}"

    st.session_state.display_history.append({"role": "assistant", "text": reply})
    with st.chat_message("assistant"):
        st.markdown(reply)
