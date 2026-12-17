#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${M3_DATABASE_URL:?Set M3_DATABASE_URL for the development database}"
: "${M3_M1_TOKEN:?Set the M3 to M1 service credential}"
: "${D_M3_TOKEN:?Set the M3 to D service credential}"
export M3_MODE=development
export D_BASE_URL="${D_BASE_URL:-http://127.0.0.1:3104}"
export M3_M1_BASE_URL="${M3_M1_BASE_URL:-http://127.0.0.1:3101}"
exec "${M3_PYTHON:-.venv/bin/python}" -m uvicorn services.m3.main:app --host 127.0.0.1 --port 3103
