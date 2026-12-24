FROM python:3.12-slim

# Create aiden user
RUN useradd -m aiden

WORKDIR /opt/aiden

# Copy Aiden files
COPY --chown=aiden:aiden ./ /opt/aiden/

# Install deps
RUN pip install --no-cache-dir transformers huggingface_hub torch

# Set env
ENV AIDEN_SANDBOX=1 AIDEN_CONTAINER=1

CMD ["bash", "-c", "source /opt/aiden/venv/bin/activate && exec aiden chat"]
