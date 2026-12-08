"""Test server for #505: the real app under uvicorn, in its own process, so the
test sees exactly what the service writes to stdout and stderr.

usage: python log_privacy_server.py <port> <fake ingestion service URL>
"""

import sys

import uvicorn

from src.api.v1 import summarize
from src.api.v1.main import app

summarize.INGESTION_SERVICE_URL = sys.argv[2]
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]))
