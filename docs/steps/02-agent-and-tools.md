# 02 · Agent and tools

**Where it fits:** the Agent loop and Tools layers. The model can now act.

## What you build
- `src/harness_demo/agent.py`: `build_agent()` calls `create_agent(model, tools, system_prompt, context_schema)`. LangChain runs the loop: the model asks for a tool, our code runs it, the result goes back, repeat until it answers.
- `src/harness_demo/tools.py`: two tools.
  - `search_docs` searches CreateHQ's handbook in `data/docs/`. HR-only sections are skipped **before** ranking, so restricted text never reaches the model.
  - `calculator` does exact maths (the model never guesses numbers).
- `src/harness_demo/user_context.py`: who is asking (`UserContext`). It travels with each run as `context=`, and tools read it from `runtime`. The model never sees it, so it can't fake it.
- `src/harness_demo/prompts.py`: the settings profile: short rules re-sent on every call.
- `src/harness_demo/run.py`: streams each step (tool request, tool result) and the answer tokens. The app and the tests use it.

## Try it
```bash
uv run streamlit run app.py
uv run python learn/02_tool_by_hand.py    # the loop by hand, one tool call
uv run python learn/03_agent_loop.py      # the same loop, run by create_agent
```
- Ask: *How many days of annual leave do I get?* Watch the `search_docs` step.
- Sign in as Mayank and ask about *salary bands*: nothing. Sign in as Alex (HR): the bands.

## Look at
`git diff 01-mini-chatgpt 02-agent-and-tools -- src/` shows the whole change.

## Still missing
The tools are all ours. Next: tools served by other programs (MCP), including real web search.
