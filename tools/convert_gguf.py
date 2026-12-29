#!/usr/bin/env python3
"""Конвертация дообученной ruGPT3 (архитектура GPT-2) в GGUF для llama.cpp.

    python tools/convert_gguf.py --llama ../llama.cpp --model ./model/kshchk-medium-cat \
        --out ./model/kshchk.gguf --quant q8_0

Патчит известную проблему: pre-tokenizer ruGPT3 отсутствует в таблице
convert_hf_to_gguf.py. Для русского/английского текста он совпадает с gpt-2
(разница только в явной кириллице вместо общего класса букв),
поэтому подставляем "gpt-2".
"""
import argparse
import hashlib
import importlib
import sys
from pathlib import Path

CHECKTXT = ('\n \n\n \n\n\n \t \t\t \t\n  \n   \n    \n     \n🚀 (normal) 😶\u200d🌫️ (multiple emojis '
            'concatenated) ✅ 🦙🦙 3 33 333 3333 33333 333333 3333333 33333333 3.3 3..3 3...3 កាន់តែពិសេសអាច😁 '
            '?我想在apple工作1314151天～ ------======= нещо на Български \'\'\'\'\'\'```````""""......!!!!!!?????? '
            "I've been 'told he's there, 'RE you sure? 'M not sure I'll make it, 'D you like some tea? We'Ve a'lL")

# Контрольная сумма pre-tokenizer'а ruGPT3 (ai-forever/rugpt3*). Одинаковая у
# small/medium/large — общий словарь.
RUGPT_CHKHSH = "6af741926fc734a2f14336f72b696c7154611be519447976ff95930fdc0fa6f4"


def patch_converter(llama_dir):
    sys.path.insert(0, str(llama_dir))
    base = importlib.import_module("conversion.base")
    original = base.TextModel.get_vocab_base_pre

    def get_vocab_base_pre(self, tokenizer):
        try:
            return original(self, tokenizer)
        except NotImplementedError:
            chktok = tokenizer.encode(CHECKTXT)
            chkhsh = hashlib.sha256(str(chktok).encode()).hexdigest()
            if chkhsh == RUGPT_CHKHSH:
                return "gpt-2"  # ruGPT3-токенизатор: сплиты для ru/en совпадают с gpt-2
            raise

    base.TextModel.get_vocab_base_pre = get_vocab_base_pre


def main():
    ap = argparse.ArgumentParser(description="ruGPT3 (GPT-2) → GGUF с авто-патчем pre-tokenizer")
    ap.add_argument("--llama", required=True, help="папка клона llama.cpp (в ней convert_hf_to_gguf.py)")
    ap.add_argument("--model", required=True, help="папка дообученной модели (config.json, model.safetensors)")
    ap.add_argument("--out", required=True, help="итоговый .gguf файл")
    ap.add_argument("--quant", default="q8_0", help="квантование: q8_0 (по умолчанию), q4_k_m, f16")
    args = ap.parse_args()

    llama = Path(args.llama).resolve()
    if not (llama / "convert_hf_to_gguf.py").is_file():
        raise SystemExit(f"Нет {llama}/convert_hf_to_gguf.py — укажи папку клона llama.cpp в --llama.")

    patch_converter(llama)
    import runpy
    sys.argv = [
        str(llama / "convert_hf_to_gguf.py"),
        args.model, "--outfile", args.out, "--outtype", args.quant,
    ]
    print("Запускаю:", " ".join(sys.argv))
    runpy.run_path(str(llama / "convert_hf_to_gguf.py"), run_name="__main__")


if __name__ == "__main__":
    main()
