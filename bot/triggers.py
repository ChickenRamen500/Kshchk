"""Заготовленные ответы на частые вопросы. Правятся без кода — в replies.json."""
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (регулярка на сообщение, список ответов). Можно менять в replies.json по той же схеме.
DEFAULTS = [
    (r"\b(кто|чё за|что за|че за)\s+(стример|админ|автор|хозяин)\b", [
        "это мой кожаный раб, который забывает насыпать корм",
        "стример? а, это тот чел, который в монитор орёт",
        "мой кормилец, но гладит маловато, ставлю 4/10",
        "главный по кнопкам, а я тут вообще-то за порядком слежу",
    ]),
    (r"\b(кто|где)\s+(модер|модеры|модератор|модера)\b", [
        "модеры спят, я за них на страже тапка",
        "осторожнее, у них банхаммер тяжелее моей миски",
        "модеры тут злые, даже мне по клавиатуре ходить запрещают",
        "они следят, чтобы чат не превратился в лоток",
    ]),
    (r"\b(кто ты|ты кто|ты бот|как тебя зовут|что ты такое)\b", [
        "я Кшчк, местный шерстяной дух этого чата, мяу",
        "не бот я, у меня лапки и справка от ветеринара",
        "я просто кошка, сижу на системнике и грею пузо",
        "главная по тыгыдыку в 3 часа ночи",
    ]),
    (r"\b(как дела|как ты|как жизнь)\b", [
        "меня не кормили уже пять минут, я умираю мяу",
        "норм, лежу на клавиатуре, мешаю стримить",
        "у меня одна извилина и та от миски с вискасом",
    ]),
    (r"\b(что ты делаешь|чем занимаешься)\b", [
        "лежу на клавиатуре мешаю стримить мурр",
        "слежу за чатом и роняю кружки со стола",
    ]),
    (r"\b(спой песню|спой)\b", [
        "мяу мяу мяу бляяя мяу",
        "муррррр *кусает за палец*",
    ]),
]


class TriggerBook:
    def __init__(self):
        patterns = DEFAULTS
        file = ROOT / "replies.json"
        if file.is_file():
            try:
                data = json.loads(file.read_text(encoding="utf-8"))
                patterns = [(item["pattern"], item["replies"]) for item in data]
                print(f"Заготовки: {len(patterns)} шт. из replies.json")
            except (ValueError, KeyError, TypeError) as e:
                print("replies.json повреждён, беру встроенные заготовки:", e)
        self.rules = [(re.compile(p, re.I), rs) for p, rs in patterns]
        self.last = {}  # чтобы подряд не повторять одну и ту же

    def match(self, text):
        for i, (rx, replies) in enumerate(self.rules):
            if rx.search(text.lower()):
                fresh = [r for r in replies if r != self.last.get(i)]
                reply = random.choice(fresh or replies)
                self.last[i] = reply
                return reply
        return None
