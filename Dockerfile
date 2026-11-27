FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY stockbrief ./stockbrief
COPY config.example.yaml ./config.example.yaml
# Mount your config and output folders:
#   docker run --rm --env-file .env -v $PWD/config.yaml:/app/config.yaml -v $PWD/reports:/app/reports daily-stock-brief
ENTRYPOINT ["python", "-m", "stockbrief"]
CMD ["run", "--config", "config.yaml"]
