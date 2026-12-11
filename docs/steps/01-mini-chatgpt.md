# 01 · Mini ChatGPT

**Where it fits:** the Interface and Model layers. Everything else is still missing, on purpose.

## What you build
- `app.py`: a Streamlit chat screen. The answer streams in word by word.
- `src/harness_demo/chat.py`: the whole AI part. A chat is a list of messages; every turn sends the **whole** list, because the model remembers nothing between calls.
- `src/harness_demo/models.py`: `get_model()` picks the model from `MODEL`. Nothing else names a provider (Strategy pattern), so switching from OpenAI to Anthropic or OpenRouter is a one-line `.env` change.
- `src/harness_demo/fake_model.py`: an offline stand-in so the app and tests run with no key.
- `scripts/check_setup.py`: checks Python, `.env` and the model connection.

## Try it
```bash
uv run python scripts/check_setup.py
uv run streamlit run app.py
uv run python learn/01_chatbot.py "Hi!" "How many days of leave do I get?"
```
Ask: *How many days of annual leave do I get?* A real model answers in general terms; it doesn't know CreateHQ's policy. That's the next branch.

## What breaks if 5,000 employees use this tomorrow?
It can't read company documents, can't act, forgets everything on refresh, has no limits, and nobody can see what it did. Branches 02–08 fix these one at a time.
