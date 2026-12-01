FROM python:3.12-slim

# OpenCV (used by the OCR engine) needs these system libraries
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

ENV CREDSBANKING_DB=/app/.data/credsbanking.db
EXPOSE 8501
# PORT is set by Render / Railway / Cloud Run; Hugging Face Spaces uses 7860 (set PORT=7860 there)
CMD streamlit run app.py --server.port=${PORT:-8501} --server.address=0.0.0.0 --server.headless=true
