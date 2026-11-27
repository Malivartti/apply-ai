FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home app && mkdir /data && chown app /data
COPY . .
ENV DJANGO_SETTINGS_MODULE=config.settings DATA_DIR=/data PYTHONDONTWRITEBYTECODE=1
RUN DJANGO_SECRET_KEY=build python -m django collectstatic --noinput
USER app
CMD ["sh", "-c", "python -m django migrate --noinput && exec gunicorn config.wsgi:application --bind 0.0.0.0:8001 --threads 4 --timeout 120"]
