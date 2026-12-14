"""Gera uma API key por tenant: imprime a key (entregar 1x) e o hash para o banco."""
import hashlib
import secrets
import sys

key = secrets.token_urlsafe(32)
h = hashlib.sha256(key.encode("utf-8")).hexdigest()
tenant = sys.argv[1] if len(sys.argv) > 1 else "default"
admin = "--admin" in sys.argv

print(f"X-API-Key (entregar ao cliente, única vez): {key}")
print(f"Hash SHA-256 armazenado no banco: {h}")
print(f"INSERT INTO api_keys (key_hash, tenant, is_admin, label) "
      f"VALUES ('{h}', '{tenant}', {'true' if admin else 'false'}, '{tenant}-key');")
