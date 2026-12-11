"""Drive the Streamlit screen headlessly (fake model)."""
import pathlib

from streamlit.testing.v1 import AppTest

APP = str(pathlib.Path(__file__).parents[1] / "app.py")


def start(stage_label: str) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value(stage_label).run()
    return at


def answers(at) -> str:
    return " ".join(m.markdown[0].value for m in at.chat_message if m.markdown)


def test_v0_mini_gpt_replies():
    at = start("v0 · Mini GPT (one model call)")
    at.chat_input[0].set_value("hello").run()
    assert not at.exception and "hello" in answers(at)


def test_v1_answers_from_the_docs():
    at = start("v1 · One agent + tools")
    at.chat_input[0].set_value("How many days of annual leave?").run()
    assert not at.exception and "24 days" in answers(at)


def test_v3_approve_and_edit_flow():
    at = start("v3 · Human approval for risky actions")
    at.chat_input[0].set_value("send an email to hr@brightline.example").run()
    labels = [b.label for b in at.button]
    assert "✅ Approve" in labels and "✏️ Send edited" in labels
    next(b for b in at.button if b.label == "✅ Approve").click().run()
    assert not at.exception and "Email sent" in answers(at)


def test_v4_people_question_goes_through_mcp():
    at = start("v4 · Multi-agent: supervisor + specialists")
    at.chat_input[0].set_value("Who is Lee?").run()
    assert not at.exception and "Security" in answers(at)
