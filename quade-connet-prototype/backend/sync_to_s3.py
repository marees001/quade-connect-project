import os
import boto3

backend_dir = os.path.dirname(os.path.abspath(__file__))
env_file = os.path.join(backend_dir, ".env")
if os.path.exists(env_file):
    with open(env_file, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip().strip('"').strip("'")

from app.api.v1.endpoints.client_intake import (
    load_client_projects,
    provision_s3_cloud,
    IntakeDocumentItem
)

print("========================================================")
print("  QUADE CONNECT — Syncing Project Folders to Live AWS S3")
print("========================================================")

projects = load_client_projects()
for p in projects:
    docs = [IntakeDocumentItem(**d) for d in p["documents"]]
    res = provision_s3_cloud(p["client_company"], p["name"], docs)
    print(f"\n[PROJECT]: {p['project_number']} - {p['name']}")
    print(f"  Client Company : {p['client_company']}")
    print(f"  Live Status    : {res['status']}")
    print(f"  S3 Cloud URI   : {res['s3_path']}")
    print(f"  Uploaded Keys  : {len(res['uploaded_keys'])} file(s)")
    for key in res['uploaded_keys']:
        print(f"    ✓ {key}")

print("\n========================================================")
print("  All project folders and files synced to AWS S3!")
print("========================================================")
