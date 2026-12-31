FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt requirements.lock ./
RUN pip install -r requirements.txt -c requirements.lock

COPY . .

RUN useradd --no-create-home app
USER app

EXPOSE 8000

# Coolify memindahkan pengunjung ke versi baru hanya setelah ini berhasil, dan
# membaca angkanya dari baris ini. Selama start-period kegagalan tidak dihitung.
HEALTHCHECK --interval=5s --timeout=5s --start-period=20s --retries=12 CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/health', timeout=4)"

# SETUP_ON_START=true: siapkan tabel dan data AI dulu; tabel milik backend harus
# sudah ada. Bila gagal, server tidak menyala.
# Cloud Run memberi PORT; di tempat lain 8000.
CMD ["sh", "-c", "if [ \"$SETUP_ON_START\" = true ]; then python -m scripts.setup_database || exit 1; fi; exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
