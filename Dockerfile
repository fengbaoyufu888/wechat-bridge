FROM python:3.12-slim
WORKDIR /app
COPY server.py .
ENV HOST=0.0.0.0
CMD ["python3", "server.py"]
