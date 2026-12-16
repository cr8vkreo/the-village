FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY vault_server ./vault_server
COPY web ./web
COPY config ./config
ENV VAULT_DB=/data/vault.db
VOLUME ["/data"]
EXPOSE 8420
CMD ["python", "-m", "vault_server"]
