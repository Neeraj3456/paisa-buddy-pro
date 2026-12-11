#!/usr/bin/env bash
# One container, two processes: FastAPI (8000, internal) + Streamlit (7860, public).
set -e
uvicorn api.main:app --host 0.0.0.0 --port 8000 &
exec streamlit run ui/app.py --server.port 7860 --server.address 0.0.0.0 \
  --server.headless true --server.enableCORS false --server.enableXsrfProtection false
