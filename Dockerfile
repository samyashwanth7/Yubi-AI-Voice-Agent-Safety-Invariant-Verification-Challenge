FROM python:3.12.8-slim
WORKDIR /app
COPY requirements.txt requirements.txt
RUN python -m pip install --no-cache-dir --require-hashes -r requirements.txt
COPY config config
COPY data data
COPY src src
COPY web web
CMD ["python", "-m", "src.audit", "--input", "data/sample_calls.json", "--policy", "config/policy.json"]
