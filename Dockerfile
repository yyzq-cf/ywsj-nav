FROM python:3.12-slim
WORKDIR /app

# 版本号：CI 构建时通过 --build-arg APP_VERSION 注入；否则取打包时的 UTC+8 时间
ARG APP_VERSION=""
RUN if [ -n "$APP_VERSION" ]; then echo "$APP_VERSION" > /app/VERSION; \
    else date -u -d '+8 hours' +v%Y%m%d-%H%M > /app/VERSION; fi
ENV APP_VERSION=${APP_VERSION} TZ=Asia/Shanghai PYTHONUNBUFFERED=1

# 先装依赖，方便复用构建缓存
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py auth.py public.py admin.py api.py services.py seed_data.py ./
COPY schema.sql ./
COPY templates ./templates
COPY static ./static

ENV DATA_DIR=/data PORT=8080
RUN mkdir -p /data
VOLUME /data
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"

CMD ["gunicorn", "-w", "2", "-b", "0.0.0.0:8080", "--access-logfile", "-", "--error-logfile", "-", "app:app"]
