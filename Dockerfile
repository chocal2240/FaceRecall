FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --timeout 90 -r requirements.txt
COPY src/relay ./src/relay

ENV PYTHONPATH=/app/src FACERECALL_HOME=/runtime PYTHONDONTWRITEBYTECODE=1
VOLUME ["/runtime"]
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "relay.main:app", "--host", "0.0.0.0", "--port", "8000"]
