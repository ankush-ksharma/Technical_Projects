#!/bin/bash
set -e

echo "Starting data ingestion..."
python src/ingest_data.py
INGEST_EXIT=$?

if [ $INGEST_EXIT -eq 0 ]; then
    echo "Data ingestion complete. Starting Streamlit app..."
    exec streamlit run src/app.py --server.port=8501 --server.address=0.0.0.0
else
    echo "Data ingestion failed with exit code $INGEST_EXIT"
    exit $INGEST_EXIT
fi
