# Isolated runner for Anki's upstream mediasrv + Playwright E2E harness.
# Source revision is pinned to the immutable 26.11 release tag.
FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive
ARG ANKI_REF=26.11
ARG ANKI_COMMIT=3bd448040c3dd432134fa2e0284dd9a703b0b726
ARG UV_VERSION=0.13.7

ENV CI=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON=3.13 \
    UV_BINARY=/usr/local/bin/uv \
    UV_PYTHON_INSTALL_DIR=/opt/uv/python \
    UV_CACHE_DIR=/opt/uv/cache \
    CARGO_HOME=/opt/cargo \
    RUSTUP_HOME=/opt/rustup \
    PATH=/opt/cargo/bin:/usr/local/bin:/root/.local/bin:${PATH}

RUN apt-get update && apt-get install --yes --no-install-recommends \
    autoconf bash build-essential ca-certificates curl findutils g++ gcc git grep \
    libasound2t64 libbz2-dev libdbus-1-3 libegl1 libffi-dev libfontconfig1 libgl1 \
    libglib2.0-0 libgstreamer-gl1.0-0 libgstreamer-plugins-base1.0-0 \
    libgstreamer1.0-0 libice6 liblzma-dev libminizip1 libnss3 libpulse-mainloop-glib0 \
    libreadline-dev libsm6 libsqlite3-dev libssl-dev libunwind-dev libx11-6 libxext6 \
    libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render0 \
    libxcb-render-util0 libxcb-shape0 libxcb-shm0 libxcb-xfixes0 libxcb-xinerama0 \
    libxcb-xinput0 libxcb-xkb1 libxcomposite1 libxcursor1 libxdamage1 libxi6 libxkbcommon-x11-0 libxkbcommon0 \
    libxkbfile1 libxrandr2 libxrender1 libxtst6 make ninja-build pkg-config \
    portaudio19-dev python3-dev rsync unzip zlib1g-dev zstd \
    && rm -rf /var/lib/apt/lists/*

# Rust version is selected automatically from the checked-out Anki rust-toolchain.toml.
RUN mkdir -p /opt/cargo /opt/rustup /opt/uv/python /opt/uv/cache \
    && curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | env CARGO_HOME=/opt/cargo RUSTUP_HOME=/opt/rustup sh -s -- -y \
    && curl -LsSf "https://astral.sh/uv/${UV_VERSION}/install.sh" | sh \
    && install -m 0755 /root/.local/bin/uv /usr/local/bin/uv

RUN useradd --create-home --uid 10001 --shell /bin/bash anki \
    && mkdir -p /opt/uv/python /opt/uv/cache \
    && chown -R anki:anki /opt/uv

WORKDIR /opt/anki
RUN git clone --depth 1 --branch "${ANKI_REF}" https://github.com/ankitects/anki.git . \
    && test "$(git rev-parse HEAD)" = "${ANKI_COMMIT}" \
    && CARGO_HOME=/opt/cargo RUSTUP_HOME=/opt/rustup cargo install just --locked \
    && install -m 0755 /opt/cargo/bin/just /usr/local/bin/just \
    && ./tools/install-n2 \
    && UV_PYTHON_INSTALL_DIR=/opt/uv/python uv python install 3.13 --default \
    && chown -R anki:anki /opt/cargo /opt/rustup /opt/uv

COPY --chmod=0755 run-e2e.sh /usr/local/bin/run-e2e

CMD ["/usr/local/bin/run-e2e"]
