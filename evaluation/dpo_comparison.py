import argparse
import json
from pathlib import Path


def load_dpo_pairs(dataset_path: Path) -> list[dict]:
    pairs = []
    with dataset_path.open("r", encoding="utf-8") as dataset_file:
        for line in dataset_file:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("prompt") and row.get("chosen") and row.get("rejected"):
                pairs.append(row)
    return pairs


def preference_accuracy(results: list[dict]) -> float:
    if not results:
        return 0.0
    wins = sum(
        1
        for result in results
        if result["chosen_log_likelihood"] > result["rejected_log_likelihood"]
    )
    return wins / len(results) * 100


def sequence_log_likelihood(model, tokenizer, prompt: str, response: str) -> float:
    import torch

    prompt_ids = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    full_ids = tokenizer(
        prompt + response,
        add_special_tokens=False,
        return_tensors="pt",
    ).input_ids.to(model.device)
    response_ids = tokenizer(response, add_special_tokens=False)["input_ids"]

    if len(full_ids[0]) < len(prompt_ids) + len(response_ids):
        raise ValueError("Tokenizer did not preserve prompt and response tokens.")

    labels = full_ids.clone()
    labels[:, : len(prompt_ids)] = -100
    with torch.no_grad():
        logits = model(input_ids=full_ids, labels=labels).logits
        log_probs = torch.log_softmax(logits[:, :-1, :], dim=-1)
        target_ids = full_ids[:, 1:]
        response_mask = labels[:, 1:] != -100
        token_log_probs = log_probs.gather(
            dim=-1,
            index=target_ids.unsqueeze(-1),
        ).squeeze(-1)
        return float(
            (token_log_probs * response_mask).sum().item()
            / response_mask.sum().clamp_min(1).item()
        )


def evaluate_model(model, tokenizer, pairs: list[dict]) -> list[dict]:
    results = []
    for pair in pairs:
        chosen = sequence_log_likelihood(
            model,
            tokenizer,
            pair["prompt"],
            pair["chosen"],
        )
        rejected = sequence_log_likelihood(
            model,
            tokenizer,
            pair["prompt"],
            pair["rejected"],
        )
        results.append(
            {
                "chosen_log_likelihood": chosen,
                "rejected_log_likelihood": rejected,
            }
        )
    return results


def load_model(model_name: str, adapter_path: Path | None = None):
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        torch_dtype=torch.float16,
        device_map="auto",
    )
    if adapter_path:
        model = PeftModel.from_pretrained(model, str(adapter_path))
    model.eval()
    return model, tokenizer


def plot_comparison(
    baseline_accuracy: float,
    fine_tuned_accuracy: float,
    output_path: Path,
) -> None:
    import matplotlib.pyplot as plt

    labels = ["Baseline", "Fine-tuned"]
    scores = [baseline_accuracy, fine_tuned_accuracy]
    colors = ["#8b949e", "#3fb950"]

    plt.figure(figsize=(7, 4.5))
    bars = plt.bar(labels, scores, color=colors)
    plt.ylim(0, 105)
    plt.ylabel("Preference accuracy (%)")
    plt.title("Baseline vs DPO Fine-tuned Qwen2.5-Coder")
    plt.grid(axis="y", linestyle="--", alpha=0.35)
    for bar, score in zip(bars, scores, strict=False):
        plt.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 2,
            f"{score:.1f}%",
            ha="center",
            fontweight="bold",
        )
    plt.tight_layout()
    plt.savefig(output_path, dpi=150)
    plt.close()


def compare_models(
    dataset_path: Path,
    model_name: str,
    adapter_path: Path,
    output_dir: Path,
) -> dict:
    pairs = load_dpo_pairs(dataset_path)
    if not pairs:
        raise ValueError("DPO dataset contains no valid preference pairs.")

    baseline_model, tokenizer = load_model(model_name)
    baseline_results = evaluate_model(baseline_model, tokenizer, pairs)
    baseline_accuracy = preference_accuracy(baseline_results)

    fine_tuned_model, tokenizer = load_model(model_name, adapter_path)
    fine_tuned_results = evaluate_model(fine_tuned_model, tokenizer, pairs)
    fine_tuned_accuracy = preference_accuracy(fine_tuned_results)

    output_dir.mkdir(parents=True, exist_ok=True)
    comparison = {
        "samples": len(pairs),
        "baseline_accuracy": round(baseline_accuracy, 1),
        "fine_tuned_accuracy": round(fine_tuned_accuracy, 1),
        "improvement": round(fine_tuned_accuracy - baseline_accuracy, 1),
    }
    (output_dir / "dpo_comparison.json").write_text(
        json.dumps(comparison, indent=2),
        encoding="utf-8",
    )
    plot_comparison(
        baseline_accuracy,
        fine_tuned_accuracy,
        output_dir / "dpo_comparison.png",
    )
    return comparison


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Compare baseline and DPO fine-tuned code model preference accuracy."
    )
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--model", default="Qwen/Qwen2.5-Coder-3B-Instruct")
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("evaluation/results"))
    args = parser.parse_args()

    print(
        json.dumps(
            compare_models(
                args.dataset,
                args.model,
                args.adapter,
                args.output,
            ),
            indent=2,
        )
    )
