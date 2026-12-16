FROM python:3.11-slim

WORKDIR /app

COPY ./model-api/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r /app/requirements.txt

RUN useradd --create-home --shell /usr/sbin/nologin appuser

COPY ./model-api/app /app/app
COPY ./shared /app/shared

RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]