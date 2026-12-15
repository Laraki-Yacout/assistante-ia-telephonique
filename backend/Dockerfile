FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Voix Piper (moteur local facultatif) : l'image se construit même si le téléchargement échoue
RUN python -m piper.download_voices fr_FR-siwis-medium --download-dir /app/voices \
    || echo "Voix Piper non téléchargée : le moteur local Piper sera indisponible (Edge reste utilisable)"

COPY app ./app
COPY dashboard ./dashboard

# Le serveur ne tourne pas en administrateur (root) : une faille éventuelle aurait moins de pouvoir
RUN useradd --create-home --uid 1000 plateforme && chown -R plateforme /app
USER plateforme

EXPOSE 8000 9092
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/sante', timeout=4)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
