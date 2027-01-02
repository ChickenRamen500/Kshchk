#!/usr/bin/env python3
"""Дообучение Qwen2.5-1.5B (base) под Кшчк через QLoRA. ПК, GPU (RTX 2060, 6 ГБ).

Флоу (после проверок нагрузки):
  1) python tools\\build_full.py --format qwen     → dataset/train_full_qwen.txt
  2) python tools\\train_qwen.py                   → kshchk-qwen/ (merge, полный вес)
  3) .\\tools\\convert_gguf.ps1                    → model\\kshchk-qwen.gguf (q4_k_m)
  4) cd docker && docker compose up -d — model/kshchk-qwen.gguf уже прописан в compose.

QLoRA = база в 4 битах + обучаемые адаптеры (~50 МБ) — 1.5B влезает в 6 ГБ VRAM.
Ориентир по времени: ~5–60 минут в зависимости от объёма пар.
Перед первым запуском: pip install peft bitsandbytes datasets
"""
import argparse
from pathlib import Path

import torch
from datasets import Dataset
from peft import LoraConfig, PeftModel, get_peft_model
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
    ap.add_argument("--epochs", type=float, default=3, help="на 1.5–2к пар можно 4–5 эпох")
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
        args.base,
        quantization_config=bnb,
        torch_dtype=torch.float16,
        device_map="auto",
        use_kernels=False,
    )
    model.config.use_cache = False

    lora = LoraConfig(
        r=16, lora_alpha=32, lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                        "gate_proj", "up_proj", "down_proj"],
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    # ВАЖНО: датасет состоит из пар «Чат: … \n Кшчк: …<|im_end|>».
    # Построчное чтение load_dataset("text", ...) разрывает пару — читаем блоками
    # по разделителю <|im_end|>, чтобы модель видела вопрос и ответ вместе.
    blocks = [
        b.strip() + "<|im_end|>"
        for b in Path(args.data).read_text(encoding="utf-8").split("<|im_end|>")
        if b.strip()
    ]
    raw = Dataset.from_dict({"text": blocks})
    print(f"Загружено пар: {len(blocks)}")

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
                      train_dataset=tokenized)
    trainer.train()

    # --- Правильный merge без «4-битных» артефактов ---
    # 1) сохраняем LoRA-адаптер на диск (это единственное, что нам нужно от обученной модели);
    lora_dir = args.out + "-lora-final"
    model.save_pretrained(lora_dir)
    # 2) освобождаем 4-битную модель и VRAM — Trainer держит ссылку в trainer.model,
    #    поэтому одного `del model` недостаточно, иначе fp16-база может не влезть в 6 ГБ;
    del trainer
    del model
    torch.cuda.empty_cache()
    # 3) перезагружаем базу в чистом fp16 и сливаем в неё адаптер;
    from peft import PeftModel  # локальный импорт на случай, если peft старой версии
    base_fp16 = AutoModelForCausalLM.from_pretrained(args.base, torch_dtype=torch.float16)
    merged = PeftModel.from_pretrained(base_fp16, lora_dir).merge_and_unload()
    merged.save_pretrained(args.out)
    tokenizer.save_pretrained(args.out)
    print(f"Готово: {args.out}. Дальше: .\\tools\\convert_gguf.ps1")


if __name__ == "__main__":
    main()
