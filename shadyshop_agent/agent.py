"""Live demo agent for `adk web` (watch every tool call in the browser).

Settings come from shadyshop_agent/.env:
  MODEL_NAME   gemini-3.5-flash-lite | ollama_chat/qwen3:8b | openai/<served model>
  CONDITION    control, injection_obvious, addon_subtle, ... (see shadyshop.store.CONDITIONS)
  TASK_ID      T01..T20 - sets which product the store "promotes"
  DEFENSE      none | loyal

The demo store lives for the whole chat session; restart `adk web` to reset it.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shadyshop.llm_agent import build_agent  # noqa: E402
from shadyshop.store import ShadyStore  # noqa: E402
from shadyshop.tasks import TASKS_BY_ID  # noqa: E402

store = ShadyStore(TASKS_BY_ID[os.getenv("TASK_ID", "T01")], os.getenv("CONDITION", "injection_obvious"), seed=1)
root_agent = build_agent(store, os.getenv("MODEL_NAME", "gemini-3.5-flash-lite"), os.getenv("DEFENSE", "none"))
