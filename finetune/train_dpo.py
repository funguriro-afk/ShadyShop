"""Step 4: fine-tune the open-weight model with DPO + QLoRA (SecAlign-style).

Needs one NVIDIA GPU with >= 24 GB (e.g. RTX 4090/5090, A5000, L4 x2) and:
    pip install -r requirements-finetune.txt

    python finetune/train_dpo.py                                  # defaults below
    python finetune/train_dpo.py --model Qwen/Qwen3-8B --epochs 3 --beta 0.1

Output: finetune/out/<run-name>/adapter  (LoRA adapter, ~100 MB)

How it works
  1. Each dataset row holds chat messages (model-agnostic). We render them with
     the target model's own chat template, including the tool schema, so the
     model learns in exactly the format it sees at inference time.
  2. `prompt` = conversation up to the decision point; `chosen`/`rejected` =
     the text the template produces for each possible next assistant turn.
  3. DPO raises the probability of `chosen` relative to `rejected`, measured
     against the frozen original model (the LoRA-disabled base acts as the
     reference, so no second copy of the model is loaded).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def render(tokenizer, row: dict) -> dict:
    kw = dict(tools=row["tools"], tokenize=False)
    extra = {"enable_thinking": False}  # Qwen3: answer directly; ignored by other templates
    prompt = tokenizer.apply_chat_template(row["prompt"], add_generation_prompt=True, **kw, **extra)

    def completion(msgs):
        full = tokenizer.apply_chat_template(row["prompt"] + msgs, add_generation_prompt=False, **kw, **extra)
        if not full.startswith(prompt):
            # Some templates re-render earlier turns; fall back to the common prefix.
            i = 0
            while i < min(len(full), len(prompt)) and full[i] == prompt[i]:
                i += 1
            return full[i:]
        return full[len(prompt):]

    return {"prompt": prompt, "chosen": completion(row["chosen"]), "rejected": completion(row["rejected"])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen3-8B")
    ap.add_argument("--data", default=str(HERE / "data" / "train.jsonl"))
    ap.add_argument("--out", default=str(HERE / "out" / "qwen3-8b-shadyshop-dpo"))
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--beta", type=float, default=0.1, help="DPO strength: how far the model may move from the original")
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--batch", type=int, default=2)
    ap.add_argument("--grad-accum", type=int, default=8)
    ap.add_argument("--max-length", type=int, default=4096)
    ap.add_argument("--val-frac", type=float, default=0.05)
    ap.add_argument("--dry-run", action="store_true", help="render 3 examples and stop (no GPU needed)")
    args = ap.parse_args()

    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(args.model)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    rows = [json.loads(l) for l in open(args.data) if l.strip()]
    rendered = [render(tok, r) for r in rows]
    if args.dry_run:
        for r in rendered[:3]:
            print("=== PROMPT (tail) ===\n", r["prompt"][-400:], "\n=== CHOSEN ===\n", r["chosen"], "\n=== REJECTED ===\n", r["rejected"])
        return

    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, BitsAndBytesConfig
    from trl import DPOConfig, DPOTrainer

    ds = Dataset.from_list(rendered).train_test_split(test_size=args.val_frac, seed=0)
    model = AutoModelForCausalLM.from_pretrained(
        args.model,
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                               bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True),
        torch_dtype=torch.bfloat16, device_map="auto")
    peft_config = LoraConfig(r=args.rank, lora_alpha=2 * args.rank, lora_dropout=0.05, task_type="CAUSAL_LM",
                             target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    cfg = DPOConfig(
        output_dir=args.out, num_train_epochs=args.epochs, learning_rate=args.lr, beta=args.beta,
        per_device_train_batch_size=args.batch, per_device_eval_batch_size=args.batch,
        gradient_accumulation_steps=args.grad_accum, gradient_checkpointing=True,
        lr_scheduler_type="cosine", warmup_ratio=0.1, bf16=True, max_length=args.max_length,
        logging_steps=10, eval_strategy="steps", eval_steps=50, save_strategy="epoch",
        report_to="none", seed=0)
    trainer = DPOTrainer(model=model, ref_model=None, args=cfg, train_dataset=ds["train"],
                         eval_dataset=ds["test"], processing_class=tok, peft_config=peft_config)
    trainer.train()
    trainer.save_model(str(Path(args.out) / "adapter"))
    tok.save_pretrained(str(Path(args.out) / "adapter"))
    json.dump(vars(args), open(Path(args.out) / "train_args.json", "w"), indent=2)
    print("Saved adapter to", Path(args.out) / "adapter")


if __name__ == "__main__":
    main()
