#!/usr/bin/env python3
"""Поболтать с моделью на ПК в терминале (тот же venv, что для обучения).

  python tools/test_chat.py                    # новая модель из kshchk-qwen
  python tools/test_chat.py kshchk-medium      # сравнить со старой
"""
import re
import sys

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

path = sys.argv[1] if len(sys.argv) > 1 else "./kshchk-qwen"
device = "cuda" if torch.cuda.is_available() else "cpu"
tok = AutoTokenizer.from_pretrained(path)
model = AutoModelForCausalLM.from_pretrained(
    path, torch_dtype=torch.float16 if device == "cuda" else torch.float32
).to(device)

# Разогрев: 2 короткие фирменные реплики Кшчк — держат стиль и не дают
# модели соскакивать в лор Qwen («Каэнри'ах», «логическая система 2016 года»).
WARM_UP = (
    "кто ты такая?\n"
    "Кшчк: я глупая кошка с лоботомией, пукаю в чат смешными словами\n"
    "Чат: что произошло?\n"
    "Кшчк: ничего не произошло, я просто тыгыдык сделала, ящерицы выыы\n"
    "Чат: "
)


def trim(reply: str) -> str:
    """Обрезать ответ по концу последнего предложения или по последнему слову."""
    # 1) срезаем всё после первой строки и после «Чат:» (модель иногда
    #    начинает сама дописывать реплики зрителей);
    reply = reply.split("\n")[0].split("Чат:")[0].strip()
    # 2) ищем конец предложения: . ! ? ПЕРЕД пробелом или в конце строки —
    #    это не даёт обрезать версии вроде «3.2» и сокращения «т.д.»;
    matches = list(re.finditer(r'[.!?](?=\s|$)', reply))
    if matches and matches[-1].end() >= 4:
        return reply[:matches[-1].end()].strip()
    # 3) если знаков препинания нет вообще (упёрлись в max_new_tokens) —
    #    режем последнее оборванное слово после запятой/пробела;
    if len(reply) > 15:
        return re.sub(r'[,\s]+[^\s,]*$', '', reply).strip()
    return reply


print(f"Кшчк на {device}. Пиши сообщения, выход — Ctrl+C. Модель: {path}")
while True:
    s = input("Ты: ").strip()
    if not s:
        continue
    ids = tok.encode(f"Чат: {WARM_UP}{s}\nКшчк:", return_tensors="pt").to(device)
    with torch.no_grad():
        out = model.generate(
            ids, max_new_tokens=40, do_sample=True,
            temperature=0.6, top_k=40, top_p=0.85,
            repetition_penalty=1.05, no_repeat_ngram_size=2,
            pad_token_id=tok.eos_token_id, eos_token_id=tok.eos_token_id)
    reply = tok.decode(out[0][ids.shape[1]:], skip_special_tokens=True)
    print(f"Кшчк: {trim(reply)}\n")