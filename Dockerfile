# Cloud Run image: web app + chat + on-demand video rendering
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg espeak-ng fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "anthropic[vertex]"
COPY . .
ENV CFO_TTS=espeak PORT=8080
RUN python -m cfo_agent seed
CMD ["sh", "-c", "python -m cfo_agent serve --host 0.0.0.0 --port ${PORT}"]
