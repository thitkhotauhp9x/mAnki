# CPU-only runtime for local translation on GitHub-hosted Ubuntu runners.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/models/huggingface \
    TRANSFORMERS_CACHE=/models/huggingface/hub \
    AI_BACKEND=local \
    LOCAL_TORCH_THREADS=2

WORKDIR /app
COPY tools/manki_translation/pyproject.toml /app/pyproject.toml
COPY tools/manki_translation/manki_translation /app/manki_translation

RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir \
       --index-url https://download.pytorch.org/whl/cpu \
       "torch>=2.6,<2.7" \
    && python -m pip install --no-cache-dir \
       "transformers>=4.48,<4.50" "accelerate>=1.2,<2" \
       "pydantic>=2.8,<3" "python-dotenv>=1.0,<2" "openai>=1.68,<3" \
    && python -m pip install --no-cache-dir --no-deps /app

ENTRYPOINT ["manki-translation"]
