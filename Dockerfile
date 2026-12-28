# why: stay on bookworm so the builder glibc matches the debian:bookworm-slim
# runtime stage; a trixie-based rust image links a newer glibc and the binary
# dies at startup on the slim image. 1.100 matches what dev/CI use and meets
# the current dependency MSRVs (uuid 1.30 -> 1.89, icu/encoding_rs -> 1.88).
FROM rust:1.100-bookworm AS builder

WORKDIR /build

COPY Cargo.toml Cargo.lock* ./
RUN mkdir src && echo "fn main() {}" > src/main.rs
RUN cargo build --release && rm -rf src

COPY src/ src/
COPY src/frontend/ src/frontend/
RUN touch src/main.rs && cargo build --release

FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=builder /build/target/release/aiden /app/aiden
COPY --from=builder /build/src/frontend/index.html /app/index.html

RUN mkdir -p /app/docs

EXPOSE 8081

ENV RUST_LOG=info

CMD ["./aiden"]
