"""Drive the Streamlit screen headlessly (fake model)."""
import pathlib

from streamlit.testing.v1 import AppTest

APP = str(pathlib.Path(__file__).parents[1] / "app.py")


def start() -> AppTest:
    return AppTest.from_file(APP, default_timeout=60).run()


def answers(at) -> str:
    return " ".join(md.value for m in at.chat_message for md in m.markdown)


def test_chat_replies():
    at = start()
    at.chat_input[0].set_value("hello").run()
    assert not at.exception and "hello" in answers(at)


def test_agent_answers_from_docs_and_shows_steps():
    at = start()
    at.chat_input[0].set_value("How many days of annual leave?").run()
    assert not at.exception and "24 days" in answers(at)
    assert "search_docs" in answers(at)              # the step is shown


def test_memory_crosses_chats_in_the_app():
    at = start()
    at.chat_input[0].set_value("I work on the Platform team").run()
    next(b for b in at.sidebar.button if "New chat" in b.label).click().run()
    at.chat_input[0].set_value("Which team am I on?").run()
    assert not at.exception and "Platform team" in answers(at)
