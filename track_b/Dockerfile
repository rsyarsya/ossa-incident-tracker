FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY track_b/requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt
COPY handler.py .
COPY samples/ samples/
COPY track_b/app.py track_b/db.py track_b/seed.py track_b/schema.sql track_b/
USER 65532:65532
EXPOSE 8000
CMD ["uvicorn", "track_b.app:app", "--host", "0.0.0.0", "--port", "8000"]
