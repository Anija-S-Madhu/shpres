"""AWS Lambda entrypoint wrapping the Shpres Flask app via apig-wsgi (HTTP API v2)."""

from __future__ import annotations

import logging

from apig_wsgi import make_lambda_handler

from backend.app import create_app

logging.getLogger().setLevel(logging.INFO)

app = create_app()
handler = make_lambda_handler(app, binary_support=False)
