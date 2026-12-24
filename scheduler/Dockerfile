FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY scheduler/requirements.txt ./scheduler/requirements.txt
RUN pip install --no-cache-dir -r scheduler/requirements.txt

COPY scheduler ./scheduler

CMD ["python", "scheduler/daily_scheduler.py"]
