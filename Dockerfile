# LastNighter web app: a small CPU-only image (no PyTorch) that fits a 512 MB free server.
# The app lives in app/; the notebook and report in the repo root are not copied in.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    NLTK_DATA=/app/nltk_data \
    TOKENIZERS_PARALLELISM=false \
    MALLOC_ARENA_MAX=2 \
    GRADIO_SERVER_NAME=0.0.0.0 \
    GRADIO_ANALYTICS_ENABLED=False \
    PORT=7860

WORKDIR /app
COPY app/requirements.txt .
RUN pip install -r requirements.txt \
 && python -c "import nltk; [nltk.download(p, download_dir='/app/nltk_data', quiet=True) for p in ('punkt', 'punkt_tab', 'stopwords')]"

COPY app/ .
EXPOSE 7860
CMD ["python", "app.py"]
