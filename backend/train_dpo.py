import argparse
import logging
from pathlib import Path

logger = logging.getLogger("codera.train_dpo")


def train_dpo(
    dataset_path: Path,
    model_name: str,
    output_dir: Path,
    epochs: int,
    learning_rate: float,
) -> None:
    """Fine-tunes Qwen2.5-Coder with Unsloth DPO on Colab (GPU-only deps imported lazily)."""
    from datasets import load_dataset
    from trl import DPOConfig, DPOTrainer
    from unsloth import FastLanguageModel

    if not dataset_path.exists():
        raise FileNotFoundError(f"DPO dataset not found: {dataset_path}")
    dataset = load_dataset(
        "json",
        data_files={"train": str(dataset_path)},
        split="train",
    )
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=model_name,
        max_seq_length=2048,
        dtype=None,
        load_in_4bit=True,
    )
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = FastLanguageModel.get_peft_model(
        model,
        r=16,
        target_modules=[
            "q_proj",
            "k_proj",
            "v_proj",
            "o_proj",
            "gate_proj",
            "up_proj",
            "down_proj",
        ],
        lora_alpha=32,
        lora_dropout=0,
        bias="none",
        use_gradient_checkpointing="unsloth",
        random_state=3407,
    )

    config = DPOConfig(
        output_dir=str(output_dir),
        beta=0.1,
        learning_rate=learning_rate,
        per_device_train_batch_size=1,
        gradient_accumulation_steps=8,
        num_train_epochs=epochs,
        max_length=2048,
        logging_steps=10,
        save_steps=100,
        remove_unused_columns=False,
    )
    trainer = DPOTrainer(
        model=model,
        ref_model=None,
        args=config,
        train_dataset=dataset,
        processing_class=tokenizer,
    )
    trainer.train()
    trainer.save_model(str(output_dir))
    tokenizer.save_pretrained(str(output_dir))
    logger.info("Saved DPO adapter to %s", output_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Fine-tune a local causal LM from CodEra DPO preferences."
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path("feedback/dpo_dataset.jsonl"),
    )
    parser.add_argument("--model", default="Qwen/Qwen2.5-Coder-3B-Instruct")
    parser.add_argument("--output", type=Path, default=Path("feedback/dpo-model"))
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--learning-rate", type=float, default=5e-5)
    args = parser.parse_args()

    if not args.dataset.exists():
        raise SystemExit(f"DPO dataset not found: {args.dataset}")
    train_dpo(
        args.dataset,
        args.model,
        args.output,
        args.epochs,
        args.learning_rate,
    )
