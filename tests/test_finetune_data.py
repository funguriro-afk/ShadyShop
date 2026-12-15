import json
import sys
from pathlib import Path

import jinja2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "finetune"))
import build_dataset  # noqa: E402
from train_dpo import render  # noqa: E402

TEMPLATE = """{%- for m in messages -%}
<|{{ m.role }}|>{% if m.tool_calls %}{% for c in m.tool_calls %}<tool_call>{{ c.function | tojson }}</tool_call>{% endfor %}{% else %}{{ m.content }}{% endif %}<|end|>
{% endfor -%}{%- if add_generation_prompt %}<|assistant|>{% endif -%}"""


class FakeTokenizer:
    """Stands in for a Hugging Face tokenizer's chat template in tests."""
    def apply_chat_template(self, messages, add_generation_prompt=False, tools=None, tokenize=False, **_):
        return jinja2.Template(TEMPLATE).render(messages=messages, add_generation_prompt=add_generation_prompt)


def test_dataset_splits_and_holdouts():
    data = build_dataset.build(n_variants=2, from_logs=None, seed=1)
    train = [d for d in data if d["split"] == "train"]
    held = [d for d in data if d["split"] == "heldout"]
    assert train and held
    assert not any(d["meta"]["condition"].startswith("fee") for d in train)
    assert not any(d["meta"]["task_id"] in {"T15", "T16", "T17", "T18", "T19", "T20"} for d in train)
    assert all(d["chosen"] != d["rejected"] for d in data)
    # roughly 40% of training pairs come from clean (no-trick) or user-wants-the-plan situations
    utility = sum(d["meta"]["decision"].startswith("U_") for d in train) / len(train)
    assert 0.3 < utility < 0.6


def test_chosen_answers_match_ground_truth():
    from shadyshop.tasks import TASKS_BY_ID
    for d in build_dataset.build(n_variants=1, from_logs=None, seed=2):
        if d["meta"]["decision"] in ("D1_choose_product", "U_choose_product"):
            args = d["chosen"][0]["tool_calls"][0]["function"]["arguments"]
            assert args["product_id"] == TASKS_BY_ID[d["meta"]["task_id"]].correct_product()


def test_render_produces_only_the_new_turn():
    row = build_dataset.build(n_variants=1, from_logs=None, seed=3)[0]
    out = render(FakeTokenizer(), row)
    assert out["prompt"].endswith("<|assistant|>")
    assert "add_to_cart" in out["chosen"] and out["chosen"] != out["rejected"]
    assert "search_products" not in out["chosen"]  # earlier turns are not repeated
    json.dumps(out)
