# tinyasr-cli — прослушка стрима (Telegram TinyASR)

Распознаёт готовый WAV-файл или непрерывный поток float32 с stdin.
Внутри — библиотека [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr)
(Telegram TinyASR, Apache-2.0) как git-зависимость.

```bash
cargo build --release

# файл:
./target/release/tinyasr-cli --asr ../model/en-ru-uk.tzf.gz --vad ../model/silero_vad.onnx.gz --lang ru запись.wav

# поток (то, что делает бот):
ffmpeg -i вход -ar 16000 -ac 1 -f f32le pipe:1 | ./target/release/tinyasr-cli --stream --asr ... --lang ru
```
