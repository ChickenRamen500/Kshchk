#!/usr/bin/env python3
"""Дообучение Qwen2.5-1.5B (base) под Кшчк через QLoRA. ПК, GPU (RTX 2060, 6 ГБ).

Флоу (после проверок нагрузки):
  1) python tools\\build_full.py --format qwen     → dataset/train_full_qwen.txt
  2) python tools\\train_qwen.py                   → kshchk-qwen/ (merge, полный вес)
  3) .\\tools\\convert_gguf.ps1 -Model .\\kshchk-qwen -Out .\\model\\kshchk-qwen.gguf -Quant q4_k_m
  4) кнопка «Квен» на вебе (:9999) — model/kshchk-qwen.gguf уже прописан в compose.

QLoRA = база в 4 битах + обучаемые адаптеры (~50 МБ) — 1.5B влезает в 6 ГБ VRAM.
Ориентир по времени: ~30–60 минут на ~6-15 тыс. пар, 3 эпохи.
Перед первым запуском: pip install peft bitsandbytes datasets
"""
import argparse

import torch
from datasets import load_dataset
from peft import LoraConfig, get_peft_model
from transformers import (AutoModelForCausalLM, AutoTokenizer,
                          BitsAndBytesConfig, DataCollatorForLanguageModeling,
                          Trainer, TrainingArguments)

BASE = "Qwen/Qwen2.5-1.5B"  # именно base, не Instruct — чище учится на «Чат:/Кшчк:»


def main():
    ap = argparse.ArgumentParser(description="QLoRA-дообучение Qwen2.5-1.5B под Кшчк")
    ap.add_argument("--base", default=BASE, help="базовая модель с Hugging Face")
    ap.add_argument("--data", default="dataset/train_full_qwen.txt",
                    help="датасет из tools/build_full.py --format qwen")
    ap.add_argument("--out", default="kshchk-qwen", help="куда сохранить merge-модель")
    ap.add_argument("--epochs", type=float, default=3, help="большой датасет — 2–3 эпохи")
    ap.add_argument("--lr", type=float, default=2e-4, help="для LoRA стандарт 1e-4–3e-4")
    ap.add_argument("--bs", type=int, default=4, help="батч; 4 бит + LoRA влезает в 6 ГБ")
    ap.add_argument("--accum", type=int, default=2)
    ap.add_argument("--max-len", type=int, default=256, help="Qwen держит больше контекста, чем 128")
    args = ap.parse_args()

    tokenizer = AutoTokenizer.from_pretrained(args.base)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    bnb = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.float16,
    )
    model = AutoModelForCausalLM.from_pretrained(
        args.base, quantization_config=bnb, torch_dtype=torch.float16, device_map="auto")
    model.config.use_cache = False

    lora = LoraConfig(
        r=16, lora_alpha=32, lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                        "gate_proj", "up_proj", "down_proj"],
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    raw = load_dataset("text", data_files={"train": args.data})

    def tokenize(batch):
        return tokenizer(batch["text"], truncation=True, max_length=args.max_len)

    tokenized = raw.map(tokenize, batched=True, remove_columns=["text"])
    collator = DataCollatorForLanguageModeling(tokenizer=tokenizer, mlm=False)

    targs = TrainingArguments(
        output_dir=args.out + "-lora",
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.bs,
        gradient_accumulation_steps=args.accum,
        learning_rate=args.lr,
        warmup_steps=20,
        weight_decay=0.01,
        logging_steps=25,
        save_steps=500,
        save_total_limit=1,
        fp16=True,
        report_to="none",
    )
    trainer = Trainer(model=model, args=targs, data_collator=collator,
                      train_dataset=tokenized["train"])
    trainer.train()

    # merge: адаптеры вливаются в базу → обычная модель, готовая к GGUF-конвертации
    merged = model.merge_and_unload()
    merged = merged.to(torch.float16)
    merged.save_pretrained(args.out)
    tokenizer.save_pretrained(args.out)
    print(f"Готово: {args.out}. Дальше: .\\tools\\convert_gguf.ps1 -Model .\\{args.out} "
          f"-Out .\\model\\kshchk-qwen.gguf -Quant q4_k_m")


if __name__ == "__main__":
    main()
