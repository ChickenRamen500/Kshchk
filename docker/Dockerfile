# syntax=docker/dockerfile:1

########## 1. Прослушка (Rust, Telegram TinyASR) ##########
# tinyasr-cli собирается из listener/ — библиотека подтягивается с GitHub.
# Rust по умолчанию компилирует под базовый x86-64 (SSE2) — работает на любом CPU.
FROM rust:1-slim-bookworm AS listener
WORKDIR /src
COPY tinyasr /tinyasr
COPY listener/ .
RUN cargo build --release 

########## 2. Мозг (llama.cpp: llama-server) ##########
# GGML_NATIVE=OFF: без AVX2/AVX-512 — бинарник заведётся на старом железе
# (AMD Athlon X4 840: есть только AVX первой версии и SSE4.2).
FROM debian:bookworm-slim AS llama
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential git ca-certificates cmake ninja-build && \
    rm -rf /var/lib/apt/lists/*
# ВАЖНО: ветка main llama.cpp нестабильна (цель llama-server переименована
# в llama-app и временно сломана) — пинуем релизный тег v1.3.0.
RUN git clone --depth 1 --branch v1.3.0 https://github.com/ggml-org/llama.cpp /src
RUN cmake -S /src -B /src/build -G Ninja \
        -DCMAKE_BUILD_TYPE=Release \
        -DBUILD_SHARED_LIBS=OFF \
        -DGGML_NATIVE=OFF \
        -DGGML_AVX2=OFF \
        -DGGML_FMA=OFF \
        -DGGML_F16C=OFF \
        -DGGML_BMI2=OFF \
        -DLLAMA_CURL=OFF \
        -DLLAMA_BUILD_TESTS=OFF \
        -DLLAMA_BUILD_EXAMPLES=OFF \
        -DLLAMA_BUILD_TOOLS=ON \
        -DLLAMA_BUILD_SERVER=ON && \
    cmake --build /src/build --target llama-server -j 2


########## 3. Рантайм ##########
FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-pip ffmpeg bash curl ca-certificates procps && \
    rm -rf /var/lib/apt/lists/* && \
    pip install --break-system-packages --no-cache-dir streamlink
WORKDIR /app
COPY --from=listener /src/target/release/tinyasr-cli /app/bin/tinyasr-cli
COPY --from=llama /src/build/bin/ /app/bin/
COPY bot/ /app/bot/
COPY docker/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh
CMD ["/app/entrypoint.sh"]