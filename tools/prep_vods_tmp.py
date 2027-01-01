#!/usr/bin/env python3
"""prep_vods_tmp.py — разведка VOD'ов: чистка мусора и умная нарезка на чанки.

Из каждой пары dataset/vodN.json + vodN.vtt собирает «блоки-кандидаты»:

  [СТРИМЕР->ЧАТ] — фраза стримера + реакции чата (чат в Твиче живой, поэтому
                   реакции берутся ВО ВРЕМЯ фразы и в окне до ~16 с после её
                   конца — как align_speech_with_chat в build_full.py);
  [ЧАТ->ЧАТ]     — перепалки чата в паузах речи (сообщения, не прилипшие
                   ни к одной фразе стримера).

Мусор выкидывается ДО нарезки:
  - односложка («+», «да», «лол», «жиза»...), смайлы/эмодзи-только, эмоты;
  - обрывки Whisper короче 15 симв. или из одних слов-паразитов;
  - спам-пасты (одинаковый текст 3+ раз за VOD — остаётся первое вхождение);
  - ссылки, @юзернеймы, команды ботов (чистка как в build_full.py).

Лучшие блоки (по числу и объёму реакций) раскладываются в
dataset/tmp_vod_chunks/vchunk_001.txt ... — 12–16 чанков для ручной обработки.

  python tools/prep_vods_tmp.py [--chunks 14] [--chunk-bytes 30000]
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_full import load_json, vod_messages, vtt_cues  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "dataset"
OUT = DATA / "tmp_vod_chunks"

# ---------- фильтры мусора ----------

JUNK_EXACT = {
    "+", "-", "++", "да", "нет", "угу", "ага", "ок", "окей", "го", "вот", "вот это",
    "ну да", "да да", "нет нет", "лол", "lol", "кек", "kek", "жиза", "факт", "имба",
    "кринж", "краш", "хай", "привет", "ку", "ку.", "здарова", "gg", "ez", "изи",
    "плюс", "минус", "спс", "спасибо", "пасиб", "q", "qq", "ff", "хз", "ап", "up",
}
LAUGH = re.compile(r"^(а*х+а+[ха]*|х+а+х+[ах]*|а{2,}|о{2,}|ы{2,}|э{2,}|п+ф+)$", re.I)
EMOTES = {
    "kappa", "pogchamp", "pog", "lul", "kekw", "kekew", "sadge", "monkas", "omegalul",
    "catjam", "4head", "biblethump", "trihard", "copium", "jebaited", "clap", "ez",
    "peepohappy", "peeposad", "pepega", "sussy", "hydrapog", "widepeepo", "komodo",
}
SMILE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u00A9\u00AE\u203C\u2049\u2122]")
FILLER = {"э", "ну", "короче", "типа", "вот", "так", "это", "а", "мм", "эм", "блин",
          "значит", "как", "бы", "в", "общем", "то", "есть", "просто", "да", "нет",
          "окей", "знать", "знаю", "говорит", "говорю", "ба", "ммм", "ээ", "ый"}
MUSIC = re.compile(r"[\[(]\s*(музыка|music|аплодисменты|applause|смех|laughter|шум|звук)[^\])]*[\])]", re.I)


def chat_ok(text):
    """Сообщение чата стоит показывать в чанке?"""
    t = re.sub(r"\s+", " ", text).strip()
    low = t.lower()
    if len(low) < 5 or low in JUNK_EXACT or low in EMOTES:
        return False
    if LAUGH.match(low):
        return False
    bare = SMILE.sub("", t).strip()
    if len(bare.replace(" ", "")) < 4:                      # только смайлы
        return False
    if not re.search(r"[а-яё]", t) and len(bare) < 10:      # короткое не-русское
        return False
    return True


def speech_ok(text):
    """Фраза стримера осмысленная? (≥15 симв. и ≥3 содержательных слов)"""
    t = MUSIC.sub("", text).strip()
    if len(t) < 15:
        return False
    words = [w for w in re.findall(r"[а-яёa-z]+", t.lower()) if w not in FILLER]
    return len(words) >= 3


def drop_pastas(msgs):
    """Спам-пасты: одинаковый текст 3+ раз за VOD — оставляем первые 2 вхождения."""
    seen = {}
    out = []
    for m in msgs:
        k = re.sub(r"\s+", " ", m[2].casefold())[:80]
        seen[k] = seen.get(k, 0) + 1
        if seen[k] <= 2:
            out.append(m)
    return out


# ---------- сборка блоков ----------

def tc(sec):
    return f"{int(sec // 3600):02d}:{int(sec % 3600 // 60):02d}:{int(sec % 60):02d}"


def blocks_for(vod_json, vtt):
    """([блоки], сырых сообщений, сообщений оставлено, фраз речи)."""
    name = Path(vod_json).stem
    raw_n = len(load_json(vod_json).get("comments", []))
    msgs = drop_pastas([m for m in vod_messages(vod_json) if chat_ok(m[2])])
    cues = [(s, e, t) for (s, e, t) in vtt_cues(vtt) if speech_ok(t)]

    # раскладка сообщений: «текущая» фраза стримера (чат реагирует на лету)
    assign, ci = {}, 0
    for mi, m in enumerate(msgs):
        while ci + 1 < len(cues) and cues[ci + 1][0] <= m[0]:
            ci += 1
        if ci < len(cues) and cues[ci][0] - 2 <= m[0] <= cues[ci][1] + 16.5:
            assign[mi] = ci

    blocks = []
    for ci_b, (cs, ce, ct) in enumerate(cues):
        reac = [msgs[mi] for mi, c in assign.items() if c == ci_b]
        if reac:
            blocks.append({"vod": name, "t0": cs, "t1": ce, "kind": "S",
                           "speech": ct, "reac": reac})

    # перепалки в паузах: сообщения без фразы рядом, подряд с разрывами ≤45 с
    burst = []

    def flush():
        if len(burst) >= 2:
            blocks.append({"vod": name, "t0": burst[0][0], "t1": burst[-1][0],
                           "kind": "C", "speech": "", "reac": list(burst)})
        burst.clear()

    for mi, m in enumerate(msgs):
        if mi in assign:
            if burst:
                flush()
            continue
        if burst and m[0] - burst[-1][0] > 45:
            flush()
        burst.append(m)
    flush()
    return blocks, raw_n, len(msgs), len(cues)


def score(b):
    lens = sum(min(len(m[2]), 120) for m in b["reac"])
    kind = 1.0 if b["kind"] == "S" else 0.55
    return (len(b["reac"]) * 8 + lens * 0.2) * kind


def render_block(b):
    out = []
    if b["kind"] == "S":
        sp = b["speech"] if len(b["speech"]) <= 400 else b["speech"][:390].rsplit(" ", 1)[0] + "…"
        out.append(f"=== {b['vod']} {tc(b['t0'])}-{tc(b['t1'])} [СТРИМЕР->ЧАТ] ===")
        out.append("[РЕЧЬ] " + sp)
    else:
        out.append(f"=== {b['vod']} {tc(b['t0'])} [ЧАТ->ЧАТ] ===")
    for sec, user, body in b["reac"][:8]:
        out.append(f"[{tc(sec)}] {user}: {body[:180]}")
    if len(b["reac"]) > 8:
        out.append(f"(и ещё {len(b['reac']) - 8} реакций)")
    return "\n".join(out)


def pair_candidates(blocks):
    """Прикидка: сколько соседних реплик разных юзеров проходят в длины пар."""
    n = 0
    for b in blocks:
        r = b["reac"]
        for (s1, u1, t1), (s2, u2, t2) in zip(r, r[1:]):
            if u1 != u2 and 5 <= len(t1) <= 140 and 5 <= len(t2) <= 180:
                n += 1
    return n


def main():
    ap = argparse.ArgumentParser(description="Разведка VOD'ов: чистка + нарезка на чанки")
    ap.add_argument("--chunks", type=int, default=14, help="целевое число чанков (12–16)")
    ap.add_argument("--chunk-bytes", type=int, default=30000, help="целовый объём чанка")
    args = ap.parse_args()

    pairs = sorted((f, f.with_suffix(".vtt")) for f in DATA.glob("vod*.json")
                   if f.with_suffix(".vtt").is_file())
    all_blocks, stat_lines = [], []
    tot_raw = tot_kept = tot_cues = 0
    for jf, vf in pairs:
        bs, raw_n, kept_n, cue_n = blocks_for(jf, vf)
        all_blocks += bs
        tot_raw += raw_n; tot_kept += kept_n; tot_cues += cue_n
        n_s = sum(1 for b in bs if b["kind"] == "S")
        stat_lines.append(f"  {jf.stem}: сообщений {raw_n} → оставлено {kept_n}, "
                          f"фраз речи {cue_n}, блоков {len(bs)} (речевых {n_s})")

    budget = args.chunks * args.chunk_bytes
    all_blocks.sort(key=score, reverse=True)
    kept, vol = [], 0
    for b in all_blocks:
        r = render_block(b)
        if vol + len(r) > budget:
            break
        kept.append((r, b))
        vol += len(r)

    # порядок чтения: по VOD'у и времени; чанки равного объёма
    def vkey(item):
        b = item[1]
        return (int(b["vod"][3:]), b["t0"])
    kept.sort(key=vkey)

    n_chunks = min(args.chunks, max(1, round(vol / args.chunk_bytes) or 1))
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("vchunk_*.txt"):
        old.unlink()
    per = vol / n_chunks + 1
    cur, size, idx = [], 0, 1
    for r, _b in kept:
        cur.append(r)
        size += len(r)
        if size >= per and idx < n_chunks:
            (OUT / f"vchunk_{idx:03d}.txt").write_text("\n\n".join(cur) + "\n",
                                                       encoding="utf-8")
            cur, size = [], 0
            idx += 1
    if cur:
        (OUT / f"vchunk_{idx:03d}.txt").write_text("\n\n".join(cur) + "\n",
                                                   encoding="utf-8")
        idx += 1

    prog = OUT / "progress.txt"
    if not prog.is_file():
        prog.write_text("", encoding="utf-8")

    print("=== РАЗВЕДКА VOD'ОВ ===")
    print("\n".join(stat_lines))
    print(f"всего: сообщений {tot_raw} → оставлено {tot_kept} | фраз речи {tot_cues}")
    print(f"блоков-кандидатов: {len(all_blocks)} → в чанки взято лучших {len(kept)}")
    print(f"потенциальных пар «сосед-сосед» в отобранных блоках: {pair_candidates([b for _, b in kept])}")
    print(f"объём отобранного: {vol} симв. → чанков: {idx - 1} (по ~{args.chunk_bytes} симв.)")
    print(f"выход: {OUT}/vchunk_001.txt ... | progress.txt {'создан' if prog.read_text(encoding='utf-8') == '' else 'уже есть'}")


if __name__ == "__main__":
    main()
