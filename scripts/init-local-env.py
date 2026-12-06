"""Create a private standalone development environment file without overwriting one."""
import argparse
from base64 import urlsafe_b64encode
from pathlib import Path
from secrets import token_hex, token_urlsafe

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--file", default=".env", type=Path)
parser.add_argument("--port", default=3000, type=int)
parser.add_argument("--admin-email", required=True, help="Email for the initial administrator")
args = parser.parse_args()
if not 1 <= args.port <= 65535:
    parser.error("Choose a port from 1 to 65535")
if not args.admin_email or any(char.isspace() or char in "'\"$#" for char in args.admin_email):
    parser.error("Supply an email without shell metacharacters")

values = {
    "APP_ENV": "development",
    "APP_BASE_URL": f"http://localhost:{args.port}",
    "LOCAL_PORT": args.port,
    "APP_SECRET_KEY": token_urlsafe(48),
    "ENCRYPTION_KEY": urlsafe_b64encode(bytes.fromhex(token_hex(32))).decode(),
    "INITIAL_ADMIN_EMAIL": args.admin_email,
    "INITIAL_ADMIN_PASSWORD": token_urlsafe(22),
    "POSTGRES_PASSWORD": token_hex(24),
    "REDIS_PASSWORD": token_hex(24),
}
try:
    args.file.touch(mode=0o600, exist_ok=False)
except FileExistsError:
    parser.error(f"{args.file} already exists")
with args.file.open("w") as output:
    for key, value in values.items():
        output.write(f"{key}={value}\n")
print(f"Created {args.file}. Read the temporary password from that file before signing in.")
