FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Voix française Piper téléchargée une fois pour toutes dans l'image
RUN python -m piper.download_voices fr_FR-siwis-medium --download-dir /app/voices

COPY app ./app
COPY dashboard ./dashboard

EXPOSE 8000 9092
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
