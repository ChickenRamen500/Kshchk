# syntax=docker/dockerfile:1

########## 1. Прослушка (Rust, Telegram TinyASR) ##########
FROM rust:1-slim-bookworm AS listener
WORKDIR /src
COPY tinyasr /tinyasr
COPY listener/ .
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/usr/local/cargo/git \
    --mount=type=cache,target=/src/target \
    cargo build --release && \
    cp /src/target/release/tinyasr-cli /usr/local/bin/tinyasr-cli

########## 2. Мозг (llama.cpp: llama-server) ##########
FROM debian:bookworm-slim AS llama
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
        build-essential git ca-certificates cmake ninja-build
RUN git clone --depth 1 --branch v1.3.0 https://github.com /src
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
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    --mount=type=cache,target=/root/.cache/pip \
    apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-pip ffmpeg bash curl ca-certificates procps && \
    pip install --break-system-packages streamlink
WORKDIR /app
COPY --from=listener /usr/local/bin/tinyasr-cli /app/bin/tinyasr-cli
COPY --from=llama /src/build/bin/ /app/bin/
COPY bot/ /app/bot/
COPY docker/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh
CMD ["/app/entrypoint.sh"]
