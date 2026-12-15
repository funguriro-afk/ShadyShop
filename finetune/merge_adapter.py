"""Merge the trained LoRA adapter into the base model so vLLM can serve it."""
import argparse

import torch
from peft import AutoPeftModelForCausalLM
from transformers import AutoTokenizer

ap = argparse.ArgumentParser()
ap.add_argument("--adapter", required=True)
ap.add_argument("--out", required=True)
a = ap.parse_args()
model = AutoPeftModelForCausalLM.from_pretrained(a.adapter, torch_dtype=torch.bfloat16)
model.merge_and_unload().save_pretrained(a.out, safe_serialization=True)
AutoTokenizer.from_pretrained(a.adapter).save_pretrained(a.out)
print("Merged model written to", a.out)
