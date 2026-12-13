# spiel-vorleser: Vorleser und Web-Oberflaeche, nur CPU (docs/04-architektur.md).
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends openssh-client \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.15.0
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Die PP-OCR-Modelle beim Bau laden, damit der Container ohne Netz startet.
COPY vorleser ./vorleser
RUN python -c "from vorleser.ocr import Texterkennung; Texterkennung()"

# Pocket-TTS kommt schreibgeschuetzt aus dem HF-Cache des Hosts (docker-compose.yml).
ENV HF_HOME=/hf HF_HUB_OFFLINE=1 PYTHONUNBUFFERED=1
EXPOSE 8770
CMD ["python", "-m", "vorleser"]
