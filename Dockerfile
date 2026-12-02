FROM python:3.12.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements-gateway.txt ./
RUN python -m pip install --no-cache-dir -r requirements-gateway.txt

COPY trustroute/*.py ./trustroute/
COPY runs/grok-openrouter-final/src/router.py runs/grok-openrouter-final/src/verifier.py runs/grok-openrouter-final/src/grader.py ./runs/grok-openrouter-final/src/

USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "trustroute.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
