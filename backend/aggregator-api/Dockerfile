FROM python:3.14-slim

WORKDIR /code

COPY ./aggregator-api/requirements.txt /code/requirements.txt

RUN pip install --no-cache-dir --upgrade -r /code/requirements.txt

RUN useradd --create-home --shell /usr/sbin/nologin appuser

COPY ./aggregator-api/app /code/app
COPY ./shared /code/shared

RUN chown -R appuser:appuser /code

USER appuser

EXPOSE 8080

CMD ["fastapi", "run", "app/main.py", "--port", "8080"]