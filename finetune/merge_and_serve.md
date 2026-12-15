# Using the fine-tuned model in the experiment

1. Merge the LoRA adapter into the base model (one-off, ~5 min):

   ```bash
   python finetune/merge_adapter.py --adapter finetune/out/qwen3-8b-shadyshop-dpo/adapter \
       --out finetune/out/qwen3-8b-shadyshop-dpo/merged
   ```

2. Serve it with an OpenAI-compatible server (vLLM):

   ```bash
   pip install vllm
   vllm serve finetune/out/qwen3-8b-shadyshop-dpo/merged \
       --served-model-name shadyshop-qwen3-8b-dpo \
       --enable-auto-tool-choice --tool-call-parser hermes --port 8001
   ```

3. Point the agent at it and re-run Step 2 (same tasks, same seeds):

   ```bash
   export OPENAI_API_BASE=http://localhost:8001/v1 OPENAI_API_KEY=not-needed
   python -m shadyshop.runner --agents openai/shadyshop-qwen3-8b-dpo --out results/finetuned
   ```

   For a fair comparison, serve the *original* Qwen3-8B the same way
   (`--served-model-name qwen3-8b-base`) and run it with `--out results/base_vllm`,
   so both models use the same serving stack and quantization.
