import argparse
import json
import os
import sys
import time
from pathlib import Path

import matplotlib.pyplot as plt
from dotenv import load_dotenv
from google import genai

load_dotenv()  # Automatically finds .env at project root

# Allow importing backend/agents.py directly from project root
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "backend"))

from agents import (
    _call_gemini_structured,
    annotate_patch_with_line_numbers,
    build_rag_context,
    run_full_review_pipeline,
)

DATASET_PATH = ROOT_DIR / "evaluation" / "dataset.json"
RESULTS_DIR = ROOT_DIR / "evaluation" / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def run_single_prompt_baseline(sample: dict, api_key: str) -> list[dict]:
    """Mode 1: Single generic prompt, no repo context, no Critic."""
    client = genai.Client(api_key=api_key)
    diff_text = (
        f"=== FILE: {sample['filename']} ===\n"
        f"{annotate_patch_with_line_numbers(sample['diff'])}"
    )
    prompt = f"""Review this GitHub PR diff for bugs, security vulnerabilities, or code quality issues.
Use the exact line number from the [R<line>] markers.

PR Diff:
{diff_text}
"""
    return _call_gemini_structured(client, prompt)


def run_rag_only(sample: dict, api_key: str) -> list[dict]:
    """Mode 2: Single prompt + Repo-RAG context, no Critic."""
    client = genai.Client(api_key=api_key)
    changed_files = [{"filename": sample["filename"], "status": "modified", "patch": sample["diff"]}]
    rag_context = build_rag_context(changed_files, sample.get("repo_files", []))
    diff_text = (
        f"=== FILE: {sample['filename']} ===\n"
        f"{annotate_patch_with_line_numbers(sample['diff'])}"
    )
    prompt = f"""Review this GitHub PR diff for bugs, security vulnerabilities, or code quality issues using the repository context below.
Use the exact line number from the [R<line>] markers.

Repository Context:
{rag_context}

PR Diff:
{diff_text}
"""
    return _call_gemini_structured(client, prompt)


def run_full_revlo(sample: dict, api_key: str) -> list[dict]:
    """Mode 3: Full Revlo PR (Repo-RAG + Hunter + Context Verifier + Patch Generator + Sandbox)."""
    changed_files = [{"filename": sample["filename"], "status": "modified", "patch": sample["diff"]}]
    return run_full_review_pipeline(
        changed_files=changed_files,
        repo_files=sample.get("repo_files", []),
        gemini_api_key=api_key,
        include_style_tips=False,
    )


def is_match(predicted: dict, expected: dict, line_tolerance: int = 2) -> bool:
    """Counts as True Positive if line is within tolerance and concept matches."""
    pred_line = int(predicted.get("line", -999))
    line_ok = abs(pred_line - expected["line"]) <= line_tolerance
    text = f"{predicted.get('category', '')} {predicted.get('comment', '')}".lower()
    keyword_ok = any(kw.lower() in text for kw in expected["keywords"])
    return line_ok and keyword_ok


def evaluate_mode(mode_name: str, runner_fn, dataset: list[dict], delay_sec: float) -> dict:
    tp = fp = fn = 0
    latencies = []

    for idx, sample in enumerate(dataset, start=1):
        print(f"  [{mode_name}] ({idx}/{len(dataset)}) {sample['id']}...", end=" ", flush=True)
        start = time.perf_counter()
        try:
            predictions = runner_fn(sample)
        except Exception as exc:
            print(f"ERROR: {exc}")
            predictions = []
        elapsed = time.perf_counter() - start
        latencies.append(elapsed)

        expected_list = sample["expected_issues"]
        matched_expected = set()
        sample_tp = sample_fp = 0

        for pred in predictions:
            found_match = False
            for e_idx, exp in enumerate(expected_list):
                if e_idx not in matched_expected and is_match(pred, exp):
                    matched_expected.add(e_idx)
                    found_match = True
                    break
            if found_match:
                tp += 1
                sample_tp += 1
            else:
                fp += 1
                sample_fp += 1

        sample_fn = len(expected_list) - len(matched_expected)
        fn += sample_fn
        print(f"TP={sample_tp} FP={sample_fp} FN={sample_fn} ({elapsed:.1f}s)")

        if delay_sec > 0 and idx < len(dataset):
            time.sleep(delay_sec)

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    fpr = fp / (tp + fp) if (tp + fp) else 0.0
    avg_latency = sum(latencies) / len(latencies) if latencies else 0.0

    return {
        "mode": mode_name,
        "samples": len(dataset),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision * 100, 1),
        "recall": round(recall * 100, 1),
        "f1": round(f1 * 100, 1),
        "false_positive_rate": round(fpr * 100, 1),
        "avg_latency_sec": round(avg_latency, 2),
    }


def plot_results(results: list[dict], out_path: Path):
    modes = [r["mode"] for r in results]
    precision = [r["precision"] for r in results]
    recall = [r["recall"] for r in results]
    f1 = [r["f1"] for r in results]

    x = list(range(len(modes)))
    width = 0.25

    plt.figure(figsize=(8.5, 4.8))
    plt.bar([i - width for i in x], precision, width=width, label="Precision (%)", color="#2f81f7")
    plt.bar(x, recall, width=width, label="Recall (%)", color="#3fb950")
    plt.bar([i + width for i in x], f1, width=width, label="F1 Score (%)", color="#a371f7")

    plt.xticks(x, modes)
    plt.ylim(0, 110)
    plt.ylabel("Score (%)")
    plt.title("Revlo PR Benchmark: Baseline vs RAG vs Multi-Agent + Critic")
    plt.legend()
    plt.grid(axis="y", linestyle="--", alpha=0.35)
    plt.tight_layout()
    plt.savefig(out_path, dpi=150)
    plt.close()


def print_markdown_table(results: list[dict]):
    print("\n### Benchmark Results (Copy into README.md)\n")
    print("| Pipeline Mode | TP | FP | FN | Precision | Recall | F1 Score | False Positive Rate | Avg Latency |")
    print("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for r in results:
        print(
            f"| {r['mode']} | {r['tp']} | {r['fp']} | {r['fn']} | "
            f"{r['precision']}% | {r['recall']}% | **{r['f1']}%** | "
            f"{r['false_positive_rate']}% | {r['avg_latency_sec']}s |"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Benchmark Revlo PR PR review modes.")
    parser.add_argument("--limit", type=int, default=0, help="Run only first N samples (0 = all).")
    parser.add_argument("--delay", type=float, default=4.0, help="Seconds to sleep between samples.")
    args = parser.parse_args()

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("Error: Set GEMINI_API_KEY in your environment first.")

    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    if args.limit > 0:
        dataset = dataset[: args.limit]

    runners = [
        ("Single Prompt", lambda s: run_single_prompt_baseline(s, api_key)),
        ("RAG Only", lambda s: run_rag_only(s, api_key)),
        ("Full Revlo PR (Multi-Agent + Critic)", lambda s: run_full_revlo(s, api_key)),
    ]

    all_results = []
    for name, fn in runners:
        print(f"\nRunning {name} on {len(dataset)} PR samples...")
        all_results.append(evaluate_mode(name, fn, dataset, delay_sec=args.delay))

    out_json = RESULTS_DIR / "benchmark_results.json"
    out_chart = RESULTS_DIR / "benchmark_chart.png"
    out_json.write_text(json.dumps(all_results, indent=2), encoding="utf-8")
    plot_results(all_results, out_chart)

    print_markdown_table(all_results)
    print(f"\nSaved JSON:  {out_json}")
    print(f"Saved Chart: {out_chart}")
