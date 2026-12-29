#!/usr/bin/env python3
"""Дообучение Кшчк поверх уже обученной модели (продолжение, не с нуля). ПК, GPU.

  python tools/train.py --base model/kshchk-medium-cat --data dataset/train_new.txt \
      --out model/kshchk-v2 --epochs 4 --lr 2e-5

Настройки — те же, что работали в первый раз (adafactor + gradient
checkpointing влезают в 6 ГБ VRAM у RTX 2060).
Ориентиры: loss к концу ~1.5–2.2 — норм; ниже 1.0 — зазубрила
датасет, в следующий раз ставь меньше эпох.
"""
import argparse

import torch
from datasets import load_dataset
from transformers import (AutoModelForCausalLM, AutoTokenizer,
                          DataCollatorForLanguageModeling, Trainer,
                          TrainingArguments)


def main():
    ap = argparse.ArgumentParser(description="Дообучение Кшчк поверх готовой модели")
    ap.add_argument("--base", required=True, help="уже обученная модель (папка с config.json)")
    ap.add_argument("--data", required=True, help="train.txt: строки «Чат: ...\\nКшчк: ...</s>»")
    ap.add_argument("--out", required=True, help="куда сохранить итог")
    ap.add_argument("--epochs", type=float, default=4, help="новых данных немного — хватит 3–5")
    ap.add_argument("--lr", type=float, default=2e-5, help="низкий: продолжаем, а не учим заново")
    ap.add_argument("--bs", type=int, default=4, help="батч; для medium на 6 ГБ VRAM — 4 с adafactor")
    ap.add_argument("--accum", type=int, default=2)
    ap.add_argument("--max-len", type=int, default=128)
    ap.add_argument("--no-fp16", action="store_true", help="если без GPU")
    args = ap.parse_args()

    tokenizer = AutoTokenizer.from_pretrained(args.base)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(args.base)

    raw = load_dataset("text", data_files={"train": args.data})

    def tokenize(batch):
        return tokenizer(batch["text"], truncation=True, max_length=args.max_len)

    tokenized = raw.map(tokenize, batched=True, remove_columns=["text"])
    collator = DataCollatorForLanguageModeling(tokenizer=tokenizer, mlm=False)

    targs = TrainingArguments(
        output_dir=args.out,
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.bs,
        gradient_accumulation_steps=args.accum,
        learning_rate=args.lr,
        warmup_steps=10,
        weight_decay=0.01,
        optim="adafactor",
        gradient_checkpointing=True,
        save_steps=500,
        save_total_limit=1,
        logging_steps=25,
        fp16=not args.no_fp16,
        report_to="none",
    )
    trainer = Trainer(model=model, args=targs, data_collator=collator,
                      train_dataset=tokenized["train"])
    trainer.train()
    trainer.save_model(args.out)
    tokenizer.save_pretrained(args.out)
    print(f"Готово: {args.out}. Дальше: .\\tools\\convert_gguf.ps1 -Model {args.out} "
          f"→ model/kshchk.gguf → перезапустить кошку.")


if __name__ == "__main__":
    main()
