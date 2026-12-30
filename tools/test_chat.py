#!/usr/bin/env python3
"""Поболтать с моделью на ПК в терминале (тот же venv, что для обучения).

  python tools/test_chat.py                    # новая модель из kshchk-full
  python tools/test_chat.py kshchk-medium      # сравнить со старой
"""
import sys

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

path = sys.argv[1] if len(sys.argv) > 1 else "./kshchk-full"
device = "cuda" if torch.cuda.is_available() else "cpu"
tok = AutoTokenizer.from_pretrained(path)
model = AutoModelForCausalLM.from_pretrained(path).to(device)
print(f"Кшчк на {device}. Пиши сообщения, выход — Ctrl+C. Модель: {path}")
while True:
    s = input("Ты: ").strip()
    if not s:
        continue
    ids = tok.encode(f"Чат: {s}\nКшчк:", return_tensors="pt").to(device)
    with torch.no_grad():
        out = model.generate(
            ids, max_new_tokens=50, do_sample=True,
            temperature=0.72, top_k=40, top_p=0.9,
            repetition_penalty=1.2, no_repeat_ngram_size=2,
            pad_token_id=tok.eos_token_id, eos_token_id=tok.eos_token_id)
    text = tok.decode(out[0][ids.shape[1]:], skip_special_tokens=True).split("\n")[0].strip()
    print(f"Кшчк: {text}\n")
