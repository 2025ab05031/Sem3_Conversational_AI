"""VaxAssist on Hugging Face Spaces: a Gradio app that calls the dialogue manager directly.

Run locally:  python app.py   (then open http://127.0.0.1:7860)
On the Space: Hugging Face runs this file (app_file: app.py in the Space README).

There is no FastAPI or Streamlit here: each message goes straight to
vaxassist.dm.handle_turn(session_id, text). Settings come from environment
variables through vaxassist.config.SETTINGS, exactly as in the rest of the app.
Synthetic data only. Not medical advice.
"""
import uuid
from functools import partial

# ZeroGPU: Hugging Face recommends importing `spaces` before other libraries.
# It is only installed on the Space; locally the import fails and we skip it.
try:
    import spaces
except ImportError:
    spaces = None

import gradio as gr

from vaxassist.config import SETTINGS
from vaxassist.dm import handle_turn, policy
from vaxassist.dm.state import SessionStore
from vaxassist.services import review

TITLE = "VaxAssist: Vaccination Records Assistant"
FOOTER = "Synthetic data for a student project. Not medical advice."

DEMO_RECORDS = [
    ("VX-1024", "2023-03-14"),
    ("VX-1042", "2021-08-02"),
    ("VX-2210", "2026-08-20"),
]

# The UC1-UC5 messages from eval/dialogues.py, grouped by use case.
USE_CASE_EXAMPLES = {
    "UC1 Look up a record": ["Show my son's vaccination record", "VX-1024", "2023-03-14"],
    "UC2 Follow-up questions": ["Has he had the MR vaccine?", "When is the next dose due?"],
    "UC3 Correct a wrong record ID": ["I need the record for VX-1042", "2023-03-14",
                                      "Sorry, I meant VX-1024"],
    "UC4 Missing doses and review ticket": ["Is anything missing?", "Yes, please flag it"],
    "UC5 Clinic guide questions": ["What should I do if a dose was missed?",
                                   "When is the desk open?"],
}


# ------------------------------------------------------------------ setup

def prepare_space_storage() -> None:
    """On a Space, create /tmp/vaxassist and send review tickets there instead of data/.

    services/review.py writes to data/tickets.json by default. We do not edit that
    module (it belongs to M3); like eval/dialogues.py, we hand the dialogue manager
    a create_ticket that uses another path. Locally nothing changes.
    """
    if not SETTINGS.on_space:
        return
    SETTINGS.state_dir.mkdir(parents=True, exist_ok=True)
    policy.create_ticket = partial(review.create_ticket,
                                   path=SETTINGS.state_dir / "tickets.json")


if spaces is not None:
    @spaces.GPU
    def zerogpu_probe() -> None:
        """Never called. ZeroGPU refuses to start a Space without one @spaces.GPU function.

        VaxAssist needs no GPU: the rules run on CPU and Gemini runs at Google.
        """
        return None


# ---------------------------------------------------------- small helpers

def new_session_id() -> str:
    """Return a fresh, random session id for one browser tab, e.g. "hf-3f2a9c1d"."""
    return f"hf-{uuid.uuid4().hex[:8]}"


def demo_records_markdown() -> str:
    """Markdown table of the synthetic demo records a user can try."""
    lines = ["| Record ID | Date of birth |", "|---|---|"]
    lines += [f"| {pid} | {dob} |" for pid, dob in DEMO_RECORDS]
    return "\n".join(lines)


def record_card_markdown(card: dict) -> str:
    """Markdown for a record card: one heading line and a dose table."""
    lines = [
        f"**{card['record_id']} · {card['name']} · DOB {card['dob']}**",
        "",
        "| Code | Vaccine | Dose | Date | Lot |",
        "|---|---|---|---|---|",
    ]
    for dose in card["doses"]:
        lines.append(f"| {dose['code']} | {dose['vaccine']} | {dose['dose_number']} | "
                     f"{dose['date']} | {dose['lot']} |")
    return "\n".join(lines)


def guide_card_markdown(card: dict) -> str:
    """Markdown for a clinic-guide card: the citation and the top retrieved sections."""
    source = card["citation"] or "not found in the clinic guide"
    lines = [f"**Source:** {source}"]
    if card["hits"]:
        hits = ", ".join(f"{hit['citation']} ({hit['score']})" for hit in card["hits"])
        lines.append(f"*Top sections (BM25 score):* {hits}")
    return "\n\n".join(lines)


def card_markdown(card: dict | None) -> str:
    """Markdown for any card the dialogue manager returns, or "" if there is none."""
    if not card:
        return ""
    if card.get("type") == "record":
        return record_card_markdown(card)
    if card.get("type") == "guide":
        return guide_card_markdown(card)
    return ""


def bot_message(text: str, card: dict | None) -> str:
    """The chat bubble text: the reply, then the card (if any) below it."""
    extra = card_markdown(card)
    return f"{text}\n\n{extra}" if extra else text


def run_turn(session_id: str, text: str, store: SessionStore | None = None) -> dict:
    """Send one message to the dialogue manager and return what the UI shows.

    Returns a dict with "message" (chat text with card), "trace" (e.g. "nlu → guard → respond"),
    "nlu" (intent, slots, source, invalid_id) and "state" (the saved DialogueState).
    """
    reply = handle_turn(session_id, text, store)
    return {
        "message": bot_message(reply.text, reply.card),
        "trace": " → ".join(reply.trace),
        "nlu": reply.nlu,
        "state": reply.state,
    }


# --------------------------------------------------------- event handlers

def respond(text: str, history: list[dict], session_id: str):
    """Gradio handler for one message: update the chat, clear the box, fill the inspector."""
    result = run_turn(session_id, text)
    history = history + [
        {"role": "user", "content": text or "(empty message)"},
        {"role": "assistant", "content": result["message"]},
    ]
    return history, "", result["trace"], result["nlu"], result["state"]


def reset_session():
    """Gradio handler for "New session": new session id, empty chat and inspector."""
    return new_session_id(), [], "", "", None, None


# ------------------------------------------------------------------- layout

def build_demo() -> gr.Blocks:
    """Build the Gradio Blocks app (nothing is started until launch())."""
    with gr.Blocks(title=TITLE) as demo:
        session_id = gr.State(new_session_id)

        gr.Markdown(f"# {TITLE}")
        with gr.Sidebar():
            gr.Markdown(f"**NLU mode:** `{SETTINGS.nlu_mode}`  \n**Today (fixed):** {SETTINGS.today}")
            gr.Markdown("### Demo records (synthetic)")
            gr.Markdown(demo_records_markdown())

        chatbot = gr.Chatbot(label="VaxAssist", height=480)
        message = gr.Textbox(placeholder="Type a message, e.g. Show my child's vaccination record",
                             show_label=False)
        with gr.Row():
            send = gr.Button("Send", variant="primary")
            new_session = gr.Button("New session")

        with gr.Accordion("Example messages (click to fill the box)", open=False):
            for label, examples in USE_CASE_EXAMPLES.items():
                gr.Examples(examples=[[e] for e in examples], inputs=[message], label=label)

        with gr.Accordion("Inspector", open=False):
            trace = gr.Textbox(label="Trace", interactive=False)
            nlu = gr.JSON(label="NLU result (intent, slots, source)")
            state = gr.JSON(label="Dialogue state")

        gr.Markdown(f"*{FOOTER}*")

        outputs = [chatbot, message, trace, nlu, state]
        message.submit(respond, [message, chatbot, session_id], outputs)
        send.click(respond, [message, chatbot, session_id], outputs)
        new_session.click(reset_session, None, [session_id, chatbot, message, trace, nlu, state])
    return demo


prepare_space_storage()
demo = build_demo()

if __name__ == "__main__":
    demo.launch()
