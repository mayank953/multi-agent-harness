"""Lesson 1 · A chatbot in a few lines.

A list of messages, one model call per turn. That's all a chatbot is.
Run:  uv run python learn/01_chatbot.py "Hi!" "How many days of leave do I get?"
"""
import sys

from harness_demo.models import get_model

model = get_model()          # MODEL=fake (default) needs no key
history = [{"role": "system", "content": "You are a helpful assistant."}]

for question in sys.argv[1:] or ["Hi!", "How many days of leave do I get?"]:
    history.append({"role": "user", "content": question})
    answer = model.invoke(history).content        # one model call
    history.append({"role": "assistant", "content": answer})
    print(f"you: {question}\nbot: {answer}\n")
