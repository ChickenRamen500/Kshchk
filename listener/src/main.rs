// tinyasr-cli: распознаёт готовый WAV-файл или непрерывный поток с stdin.
//
//   tinyasr-cli --asr en-ru-uk.tzf.gz --vad silero_vad.onnx.gz --lang ru запись.wav
//   ffmpeg ... -f f32le -ar 16000 -ac 1 pipe:1 | tinyasr-cli --stream ... > текст
//
// Модель и VAD принимаются как .tzf/.onnx или .gz; WAV — 16 кГц (моно или стерео).

use std::io::{Read, Write};
use std::time::Instant;

use flate2::read::GzDecoder;

struct Args {
    asr: String,
    vad: String,
    lang: String,
    beam: usize,
    threads: usize,
    stream: bool,
    file: Option<String>,
}

fn usage() -> ! {
    eprintln!(
        "tinyasr-cli — распознавание речи через Telegram TinyASR\n\
         \nИспользование:\n\
         \x20 tinyasr-cli --asr MODEL.tzf[.gz] --vad silero_vad.onnx[.gz] [--lang ru] \
         [--beam 4] [--threads 2] запись.wav\n\
         \x20 ... -f f32le -ar 16000 -ac 1 pipe:1 | tinyasr-cli --stream ... (одно предложение на строку)\n\
         \nWAV должен быть 16 кГц (моно/стерео, PCM16 или float32). Для другого формата сначала прогони через ffmpeg:\n\
         \x20 ffmpeg -i вход -ar 16000 -ac 1 -f f32le pipe:1"
    );
    std::process::exit(2);
}

fn parse_num(text: &str) -> usize {
    text.parse().unwrap_or_else(|_| usage())
}

fn parse_args() -> Args {
    let mut a = Args {
        asr: String::new(),
        vad: String::new(),
        lang: "ru".into(),
        beam: 4,
        threads: 2,
        stream: false,
        file: None,
    };
    let mut it = std::env::args().skip(1);
    while let Some(arg) = it.next() {
        match arg.as_str() {
            "--asr" => a.asr = it.next().unwrap_or_else(|| usage()),
            "--vad" => a.vad = it.next().unwrap_or_else(|| usage()),
            "--lang" => a.lang = it.next().unwrap_or_else(|| usage()),
            "--beam" => a.beam = parse_num(&it.next().unwrap_or_else(|| usage())),
            "--threads" => a.threads = parse_num(&it.next().unwrap_or_else(|| usage())),
            "--stream" => a.stream = true,
            "-h" | "--help" => usage(),
            _ if arg.starts_with('-') => usage(),
            _ => a.file = Some(arg),
        }
    }
    if a.asr.is_empty() || a.vad.is_empty() || (!a.stream && a.file.is_none()) {
        usage();
    }
    a
}

fn read_maybe_gz(path: &str) -> Result<Vec<u8>, String> {
    let raw = std::fs::read(path).map_err(|e| format!("{path}: {e}"))?;
    if path.ends_with(".gz") || raw.starts_with(&[0x1f, 0x8b]) {
        let mut out = Vec::new();
        GzDecoder::new(&raw[..])
            .read_to_end(&mut out)
            .map_err(|e| format!("{path}: gunzip: {e}"))?;
        Ok(out)
    } else {
        Ok(raw)
    }
}

/// Читает WAV (PCM16 или float32), приводит каналы к моно. Возвращает (частота, сэмплы f32).
fn read_wav(path: &str) -> Result<(u32, Vec<f32>), String> {
    let b = std::fs::read(path).map_err(|e| format!("{path}: {e}"))?;
    if b.len() < 44 || &b[0..4] != b"RIFF" || &b[8..12] != b"WAVE" {
        return Err(format!("{path}: не WAV-файл"));
    }
    let mut format = 0u16;
    let mut channels = 0u16;
    let mut rate = 0u32;
    let mut bits = 0u16;
    let mut data: &[u8] = &[];
    let mut pos = 12;
    while pos + 8 <= b.len() {
        let id = &b[pos..pos + 4];
        let size = u32::from_le_bytes([b[pos + 4], b[pos + 5], b[pos + 6], b[pos + 7]]) as usize;
        let body = pos + 8;
        if body + size > b.len() {
            return Err(format!("{path}: обрезанный WAV"));
        }
        match id {
            b"fmt " => {
                format = u16::from_le_bytes([b[body], b[body + 1]]);
                channels = u16::from_le_bytes([b[body + 2], b[body + 3]]);
                rate = u32::from_le_bytes([b[body + 4], b[body + 5], b[body + 6], b[body + 7]]);
                bits = u16::from_le_bytes([b[body + 14], b[body + 15]]);
            }
            b"data" => data = &b[body..body + size],
            _ => {}
        }
        pos = body + size + (size & 1);
    }
    if channels == 0 || data.is_empty() {
        return Err(format!("{path}: нет данных в WAV"));
    }
    let samples = match (format, bits) {
        (1, 16) => data
            .chunks_exact(2)
            .map(|c| i16::from_le_bytes([c[0], c[1]]) as f32 / 32768.0)
            .collect::<Vec<f32>>(),
        (3, 32) => data
            .chunks_exact(4)
            .map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]]))
            .collect::<Vec<f32>>(),
        (f, b) => {
            return Err(format!(
                "{path}: формат {f}, {b} бит — не поддерживается. Прогони через ffmpeg."
            ))
        }
    };
    if channels > 1 {
        let mono = samples
            .chunks(channels as usize)
            .map(|c| c.iter().sum::<f32>() / channels as f32)
            .collect();
        return Ok((rate, mono));
    }
    Ok((rate, samples))
}

fn line(words: &[tinyasr::Word]) -> String {
    let mut s = String::new();
    for w in words {
        if !w.join && !s.is_empty() {
            s.push(' ');
        }
        s.push_str(&w.text);
    }
    s
}

fn emit(t: &mut tinyasr::Transcription) -> (usize, f32) {
    let stdout = std::io::stdout();
    let mut out = std::io::BufWriter::new(stdout.lock());
    let (mut lines, mut secs) = (0usize, 0.0f32);
    while let Some(words) = t.next() {
        if words.is_empty() {
            continue;
        }
        secs = words.last().map(|w| w.end).unwrap_or(secs);
        lines += 1;
        let _ = writeln!(out, "{}", line(&words));
    }
    let _ = out.flush();
    (lines, secs)
}

fn main() {
    let args = parse_args();
    let started = Instant::now();
    let asr = read_maybe_gz(&args.asr).unwrap_or_else(|e| die(&e));
    let vad = read_maybe_gz(&args.vad).unwrap_or_else(|e| die(&e));
    let mut models = tinyasr::Models::load(tinyasr::Files { asr: &asr, vad: &vad })
        .unwrap_or_else(|e| die(&format!("модель: {e}")));
    if args.threads > 1 {
        models.set_threads(args.threads);
    }
    eprintln!(
        "модель загружена за {:.1}s; язык: {}",
        started.elapsed().as_secs_f32(),
        args.lang
    );
    let mut t = tinyasr::Transcription::new(&models, &args.lang, args.beam)
        .unwrap_or_else(|e| die(&format!("язык: {e}")));

    let decode = Instant::now();
    let (mut lines, mut secs) = (0usize, 0.0f32);
    if let Some(file) = &args.file {
        let (rate, pcm) = read_wav(file).unwrap_or_else(|e| die(&e));
        if rate != tinyasr::SAMPLE_RATE {
            die(&format!(
                "WAV {rate} Гц, а нужно 16000. Прогони: ffmpeg -i вход -ar 16000 -ac 1"
            ));
        }
        t.push(&pcm);
        t.finish();
        let (l, s) = emit(&mut t);
        lines += l;
        secs = s.max(secs);
    } else {
        // --stream: сырые float32le 16 кГц моно с stdin, блоками по полсекунды.
        let mut stdin = std::io::stdin().lock();
        let mut block = [0u8; 16000 * 4 / 2];
        loop {
            let mut filled = 0;
            while filled < block.len() {
                let n = stdin
                    .read(&mut block[filled..])
                    .unwrap_or_else(|e| die(&format!("stdin: {e}")));
                if n == 0 {
                    break;
                }
                filled += n;
            }
            if filled == 0 {
                break;
            }
            let pcm: Vec<f32> = block[..filled]
                .chunks_exact(4)
                .map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]]))
                .collect();
            t.push(&pcm);
            let (l, s) = emit(&mut t);
            lines += l;
            secs = s.max(secs);
            if filled < block.len() {
                break;
            }
        }
        t.finish();
        let (l, s) = emit(&mut t);
        lines += l;
        secs = s.max(secs);
    }
    eprintln!(
        "распознано {} строк, {:.1}s звука, за {:.1}s ({:.1}x в реальном времени)",
        lines,
        secs,
        decode.elapsed().as_secs_f32(),
        if secs > 0.0 {
            secs / decode.elapsed().as_secs_f32()
        } else {
            0.0
        }
    );
}

fn die(msg: &str) -> ! {
    eprintln!("tinyasr-cli: {msg}");
    std::process::exit(1);
}