import os
import json
import urllib.request
import urllib.error

# Load .env
env_path = os.path.join(os.path.dirname(__file__), ".env")
if os.path.exists(env_path):
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip().strip('"').strip("'")

token = os.getenv("BOX_DEVELOPER_TOKEN", "akiMCTH2KekgQYGHPHz1Bgw5Rk2skaMT")
folder_id = "437982635732"
docs_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend", "public", "documents"))

print(f"Scanning documents in: {docs_dir}")
for fname in os.listdir(docs_dir):
    if not fname.endswith(".pdf"):
        continue
    pdf_path = os.path.join(docs_dir, fname)
    boundary = "----WebKitFormBoundary7MA4YWxkTrZu0gW"
    with open(pdf_path, "rb") as f:
        file_bytes = f.read()

    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="attributes"\r\n\r\n'
        f'{json.dumps({"name": fname, "parent": {"id": folder_id}})}\r\n'
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{fname}"\r\n'
        f"Content-Type: application/pdf\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    req = urllib.request.Request(
        "https://upload.box.com/api/2.0/files/content",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            entry = data["entries"][0]
            print(f"✓ Uploaded {fname} -> Box File ID: {entry['id']} ({entry['size']} bytes)")
    except urllib.error.HTTPError as e:
        err = e.read().decode("utf-8")
        if "item_name_in_use" in err:
            print(f"✓ {fname} already synced to Box Cloud.")
        else:
            print(f"✗ Error uploading {fname}: {err[:120]}")
    except Exception as e:
        print(f"✗ Exception on {fname}: {e}")
