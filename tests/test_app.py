"""Drive the Streamlit screen headlessly (fake model)."""
import pathlib

from streamlit.testing.v1 import AppTest

APP = str(pathlib.Path(__file__).parents[1] / "app.py")


def start() -> AppTest:
    return AppTest.from_file(APP, default_timeout=60).run()


def answers(at) -> str:
    return " ".join(m.markdown[0].value for m in at.chat_message if m.markdown)


def test_chat_replies():
    at = start()
    at.chat_input[0].set_value("hello").run()
    assert not at.exception and "hello" in answers(at)
