FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# Pinned, tested dependencies (see requirements.lock.txt).
COPY requirements.lock.txt .
RUN pip install -r requirements.lock.txt

COPY trader ./trader

# day_state.json lives in /app/data, which fly.toml mounts as a persistent volume.
# Logs go to stdout (fly logs); logs/trader.log on the container disk is disposable.
CMD ["python", "-m", "trader.scheduler"]
