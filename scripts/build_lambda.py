"""Build the Shpres AWS Lambda deployment zip (Windows-compatible).

Bundles only the backend code and lightweight pure/manylinux Python 3.12 wheels:
  Flask, flask-cors, python-dotenv, requests, apig-wsgi
Heavy numerical libraries (numpy, pandas) come from the AWS-managed
AWSSDKPandas-Python312 layer (scipy has an exact pure-stdlib fallback in
backend/ml/forecasting.py because AWSSDKPandas does not include scipy).

Excludes venv, tests, docs, scripts, .env, and data/synthetic.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = ROOT / "build" / "lambda_pkg"
ZIP_PATH = ROOT / "build" / "shpres-lambda.zip"

LAMBDA_DEPS = [
    "Flask==3.1.3",
    "flask-cors==6.0.5",
    "python-dotenv==1.2.4",
    "requests==2.34.2",
    "apig-wsgi",
]

EXCLUDED_NAMES = {"__pycache__", ".env", ".env.example", "requirements.txt"}


def build() -> Path:
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    ZIP_PATH.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--platform",
        "manylinux2014_x86_64",
        "--implementation",
        "cp",
        "--python-version",
        "3.12",
        "--only-binary=:all:",
        "--target",
        str(BUILD_DIR),
        "--no-cache-dir",
        *LAMBDA_DEPS,
    ]
    print("Installing Lambda dependencies into", BUILD_DIR)
    subprocess.run(cmd, check=True)

    # Copy backend/ source only (exclude caches, .env, requirements.txt).
    src_backend = ROOT / "backend"
    dst_backend = BUILD_DIR / "backend"
    for item in src_backend.rglob("*"):
        if any(part in EXCLUDED_NAMES for part in item.relative_to(src_backend).parts):
            continue
        if item.suffix in {".pyc", ".pyo"}:
            continue
        target = dst_backend / item.relative_to(src_backend)
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)

    if ZIP_PATH.exists():
        ZIP_PATH.unlink()

    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(BUILD_DIR.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, file_path.relative_to(BUILD_DIR))

    size_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
    print(f"Built {ZIP_PATH} ({size_mb:.2f} MB)")
    return ZIP_PATH


if __name__ == "__main__":
    build()
