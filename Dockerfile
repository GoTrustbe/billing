FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-nld tesseract-ocr-eng tesseract-ocr-fra \
    libpango-1.0-0 libpangoft2-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 libffi8 shared-mime-info fonts-dejavu-core libpq5 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
# python-jose 3.4.0 caps pyasn1<0.5 (vulnerable); jose uses the cryptography backend here, keep the fixed pyasn1
RUN pip install --no-cache-dir --no-deps pyasn1==0.6.4
COPY . /app
EXPOSE 3005
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "3005"]
