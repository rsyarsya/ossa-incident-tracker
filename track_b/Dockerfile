FROM python:3.12-slim AS service
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY track_b/requirements.txt track_b/requirements-http.txt ./
COPY handler.py .
EXPOSE 8000

FROM service AS reporting
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements-http.txt
COPY track_b/reporting.py track_b/
USER 65532:65532
CMD ["uvicorn", "track_b.reporting:app", "--host", "0.0.0.0", "--port", "8000"]

FROM service AS api
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt
COPY samples/ samples/
COPY track_b/app.py track_b/db.py track_b/seed.py track_b/schema.sql track_b/
USER 65532:65532
CMD ["uvicorn", "track_b.app:app", "--host", "0.0.0.0", "--port", "8000"]
