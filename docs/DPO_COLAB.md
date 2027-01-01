# DPO Fine-Tuning on Google Colab (Free T4)

This guide turns Accept/Reject feedback collected by Revlo PR into a DPO preference dataset and fine-tunes `Qwen/Qwen2.5-Coder-3B-Instruct` with Unsloth.

## 1. Export the dataset

Review some PRs with the extension, click **Accept**/**Reject** on suggestions, then open the popup's **Feedback / DPO** tab and click **Export DPO dataset**. The extension downloads `revlo-dpo-dataset.jsonl` from your own per-installation feedback (isolated by the anonymous `X-Revlo-Client-Id` header).

The API endpoint returns the JSONL as content rather than writing a file on the server:

```powershell
# Self-hosted HTTPS backend (add your install's client ID header)
curl -X POST https://<your-backend-url>/feedback/export-dpo `
  -H "X-Revlo-Client-Id: <your-installation-id>"

# Local/self-hosted backend (no header required in local mode)
curl -X POST http://127.0.0.1:8000/feedback/export-dpo
# -> {"exported": 12, "skipped_malformed": 0, "filename": "revlo-dpo-dataset.jsonl", "content": "..."}
```

The popup's **Export DPO dataset** button handles the download for you. `GET /feedback/stats` (with the same client ID when the backend runs in hosted-safety mode) shows the number of usable preference pairs.

At least a few dozen accepted and rejected pairs with non-empty `original_code` / `suggested_code` give usable signal.

## 2. Colab setup

In a new Colab notebook (Runtime -> Change runtime type -> **T4 GPU**):

```python
!pip install -q -r https://raw.githubusercontent.com/<your-user>/<your-repo>/main/backend/requirements-dpo.txt
# Unsloth recommends its own pinned install for Colab; if the line above conflicts, use:
# !pip install -q unsloth trl peft accelerate datasets bitsandbytes
```

Upload `revlo-dpo-dataset.jsonl` to Colab (Files panel or `google.colab.files.upload()`), along with `train_dpo.py`.

## 3. Train

```python
!python train_dpo.py \
  --dataset revlo-dpo-dataset.jsonl \
  --model Qwen/Qwen2.5-Coder-3B-Instruct \
  --output dpo-model \
  --epochs 1 \
  --learning-rate 5e-5
```

The script:
- loads the dataset (`prompt`, `chosen`, `rejected`),
- attaches LoRA adapters (`r=16`, all attention/MLP projections),
- runs `DPOTrainer` with `beta=0.1` and gradient accumulation,
- saves the adapter + tokenizer to `dpo-model/`.

## 4. Compare baseline vs fine-tuned

Run this locally (or in Colab with the `dpo_comparison.py` script) after downloading `dpo-model/`:

```bash
python evaluation/dpo_comparison.py \
  --dataset revlo-dpo-dataset.jsonl \
  --model Qwen/Qwen2.5-Coder-3B-Instruct \
  --adapter dpo-model \
  --output evaluation/results
```

It computes preference accuracy (how often `chosen` has higher per-token log-likelihood than `rejected` under each model) and writes `dpo_comparison.json` + `dpo_comparison.png` for your report/resume.

## Optional: serve the fine-tuned model locally

Merge the adapter or serve it with vLLM/Ollama and point Revlo PR at it (`--provider ollama --model <name>` with a local/self-hosted backend). For DPO adapters, merge into the base model first (e.g. `model.merge_and_unload()`) and export to GGUF for Ollama.
