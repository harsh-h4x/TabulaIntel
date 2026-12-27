FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src/ src/
RUN pip install --no-cache-dir . && useradd --create-home --uid 10001 argus && mkdir /data && chown argus:argus /data
USER argus
EXPOSE 8080
VOLUME ["/data"]
ENTRYPOINT ["argus-service","--db","/data/argus.sqlite"]
CMD ["serve","--host","0.0.0.0","--port","8080"]
