#!/usr/bin/env bash
set -euo pipefail

web_bind_address="${STAGING_WEB_BIND_ADDRESS:-127.0.0.1}"
if [[ ! "$web_bind_address" =~ ^[0-9.]+$ ]]; then
  echo "STAGING_WEB_BIND_ADDRESS must be an IPv4 address" >&2
  exit 1
fi
web_port="${STAGING_WEB_PORT:-80}"
if [[ ! "$web_port" =~ ^[0-9]{1,5}$ ]] ||
   (( 10#$web_port < 1 || 10#$web_port > 65535 )); then
  echo "STAGING_WEB_PORT must be a TCP port from 1 to 65535" >&2
  exit 1
fi

deployment_environment="${DEPLOY_ENVIRONMENT:-staging}"
case "$deployment_environment" in
  staging|production) ;;
  *) echo "Unknown deployment environment" >&2; exit 1 ;;
esac
deployment_root="${HOME}/campus-resource-${deployment_environment}"
if [[ "$deployment_environment" == staging ]]; then
  deployment_root="${STAGING_DEPLOYMENT_ROOT:-$deployment_root}"
fi
profile=${1:-standard}
case "$profile" in
  standard) ;;
  --role-sandbox)
    [[ "$deployment_environment" == staging && -n "${STAGING_DEPLOYMENT_ROOT:-}" && "${deployment_root##*/}" == role-sandbox ]] || exit 1 ;;
  *) echo "Unknown environment profile" >&2; exit 1 ;;
esac
umask 077
install -d -m 700 "$deployment_root" "$deployment_root/releases"

# Lock the deployment directory and preserve untouched lines when extending dotenv.
python3 - "$deployment_root/.env" "$web_bind_address" "$web_port" "$profile" <<'PY'
import fcntl
import os
from pathlib import Path
import re
import secrets
import sys
from tempfile import NamedTemporaryFile

path = Path(sys.argv[1])
lock = os.open(path.parent, os.O_RDONLY)
fcntl.flock(lock, fcntl.LOCK_EX)
if path.is_symlink() or (path.exists() and not path.is_file()):
    sys.exit("Expected a regular deployment .env file")

original = path.read_text() if path.exists() else ""
lines = original.splitlines()
positions = {}
values = {}
for index, line in enumerate(lines):
    if not line.strip() or line.lstrip().startswith("#"):
        continue
    match = re.fullmatch(r"\s*(?:export\s+)?([a-zA-Z_][a-zA-Z_0-9]*)\s*=\s*(.*)", line)
    if not match:
        sys.exit("Unsupported deployment .env syntax; file preserved")
    key, value = match.groups()
    if key in positions:
        sys.exit(f"Duplicate deployment .env setting: {key}")
    # Retain quoting when deriving aliases so Compose performs the same expansion.
    parsed = re.fullmatch(r"""('(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")\s*(?:#.*)?""", value)
    if parsed:
        value = parsed[1]
    elif value.startswith(('"', "'")):
        sys.exit(f"Unsupported multiline or incomplete deployment setting: {key}")
    else:
        value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
    positions[key] = index
    values[key] = "" if value in ('""', "''") else value

def set_value(key, value):
    if values.get(key) == value:
        return
    assignment = f"{key}={value}"
    if key in positions:
        lines[positions[key]] = assignment
    else:
        positions[key] = len(lines)
        lines.append(assignment)
    values[key] = value

def fill(key, value):
    if not values.get(key):
        set_value(key, value)

if path.exists() and not values.get("POSTGRES_PASSWORD"):
    sys.exit("Existing .env has no POSTGRES_PASSWORD; restore the database credential")
fill("POSTGRES_PASSWORD", secrets.token_hex(32))
fill("STAGING_WEB_BIND_ADDRESS", sys.argv[2])
fill("STAGING_WEB_PORT", sys.argv[3])

aliases = ("D_NOTIFICATION_TOKEN", "D_AUDIT_TOKEN")
reference = "${D_M1_TOKEN}"
tokens = [values[key] for key in ("D_M1_TOKEN", *aliases) if values.get(key)
          and values[key] not in (reference, f'"{reference}"')]
# A pre-existing credential can be adopted for all three names without rotation.
canonical = next(iter(tokens), None) or secrets.token_hex(32)

def comparable(value):
    # Quoting may change dollar expansion or backslash escapes in Compose.
    if value.startswith(("'", '"')) and "$" not in value and "\\" not in value:
        return value[1:-1]
    return value

if any(comparable(token) != comparable(canonical) for token in tokens):
    sys.exit("D_M1_TOKEN, D_NOTIFICATION_TOKEN and D_AUDIT_TOKEN disagree; reconcile them in the private .env")
for key in ("D_M1_TOKEN", *aliases):
    if not values.get(key) or values[key] in (reference, f'"{reference}"'):
        set_value(key, canonical)
for key in ("D_M2_TOKEN", "D_M3_TOKEN", "M1_M2_TOKEN", "M3_M1_TOKEN", "M1_CHECKIN_SECRET",
            "D_DEMO_PASSWORD", "D_BOOTSTRAP_ADMIN_PASSWORD"):
    fill(key, secrets.token_hex(32))
fill("D_BASE_URL", "http://d-api:3104")
fill("M1_BASE_URL", "http://m1-api:3101")
for service in ("d", "m1", "m2", "m3"):
    driver = "postgresql+psycopg" if service == "m2" else "postgresql"
    role, database = f"campus_{service}", "campus"
    if sys.argv[4] == "--role-sandbox" and service == "d":
        role, database = "campus_demo_d_app", "campus_demo_d"
    fill(f"{service.upper()}_DATABASE_URL", f"{driver}://{role}:{secrets.token_hex(32)}@postgres:5432/{database}")
# M2's Alembic environment issues CREATE SCHEMA IF NOT EXISTS on every run.
# Keep the required database CREATE privilege out of the API/worker login.
if re.match(r"postgresql\+psycopg://campus_m2:.+@postgres:5432/campus(?:$|\?)",
            values["M2_DATABASE_URL"].strip("'\"")):
    fill("M2_MIGRATION_DATABASE_URL",
         f"postgresql+psycopg://campus_m2_migrator:{secrets.token_hex(32)}@postgres:5432/campus")
fill("D_SMTP_HOST", "mailpit")
fill("D_SMTP_PORT", "1025")
fill("D_MAIL_FROM", "campus@example.invalid")

if lines != original.splitlines():
    with NamedTemporaryFile(mode="w", dir=path.parent, prefix=".env.", delete=False) as temp:
        try:
            temp.write("\n".join(lines) + "\n")
            temp.flush()
            os.fsync(temp.fileno())
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)
path.chmod(0o600)
print(f"Private deployment settings ready at {path}")
PY
