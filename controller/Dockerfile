FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py .

# Runs as non-root; RBAC (not container privilege) is what scopes what
# this thing can actually touch in the cluster.
RUN useradd -u 10001 selfheal
USER 10001

EXPOSE 8080
CMD ["python", "watcher.py"]
