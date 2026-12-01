import os
import json
import urllib.request
import urllib.error

# Load .env file manually if exists
env_path = os.path.join(os.path.dirname(__file__), ".env")
if os.path.exists(env_path):
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip().strip('"').strip("'")

BOX_CLIENT_ID = os.getenv("BOX_CLIENT_ID", "")
BOX_CLIENT_SECRET = os.getenv("BOX_CLIENT_SECRET", "")
BOX_DEVELOPER_TOKEN = os.getenv("BOX_DEVELOPER_TOKEN", "")

def test_box_connection():
    print("=" * 60)
    print("QUADE CONNECT — BOX CLOUD CONNECTION TEST")
    print("=" * 60)
    print(f"Target API: https://api.box.com/2.0/users/me")
    print(f"Using Client ID: {BOX_CLIENT_ID[:8]}..." if BOX_CLIENT_ID else "Client ID: Not set")
    print(f"Token length: {len(BOX_DEVELOPER_TOKEN)} chars\n")

    # 1. Test User Identity
    headers = {
        "Authorization": f"Bearer {BOX_DEVELOPER_TOKEN}",
        "Content-Type": "application/json"
    }

    try:
        req = urllib.request.Request("https://api.box.com/2.0/users/me", headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            print("✓ BOX API CONNECTION SUCCESSFUL!")
            print(f"  User Name  : {data.get('name')}")
            print(f"  User Login : {data.get('login')}")
            print(f"  Space Total: {round(data.get('space_amount', 0) / (1024**3), 2)} GB")
            print(f"  Space Used : {round(data.get('space_used', 0) / (1024**3), 2)} GB\n")
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8")
        print(f"✗ BOX API ERROR (HTTP {e.code}):")
        print(f"  {err_body}")
        if e.code == 401:
            print("\n-> Note: Developer Tokens expire after 60 minutes.")
            print("   Please generate a fresh token from https://app.box.com/developers/console -> Your App -> Configuration.")
        return False
    except Exception as e:
        print(f"✗ CONNECTION FAILED: {e}")
        return False

    # 2. Test Listing Root Folder
    try:
        req_folder = urllib.request.Request("https://api.box.com/2.0/folders/0/items?limit=10", headers=headers)
        with urllib.request.urlopen(req_folder, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            items = data.get("entries", [])
            print(f"✓ Root Folder (0) Items ({len(items)} found):")
            for item in items:
                print(f"   [{item.get('type').upper()}] {item.get('name')} (ID: {item.get('id')})")
    except Exception as e:
        print(f"  Warning when listing items: {e}")

    # 3. Test Folder Creation in Box
    try:
        folder_payload = json.dumps({
            "name": "QuadeConnect_Projects",
            "parent": {"id": "0"}
        }).encode("utf-8")
        req_create = urllib.request.Request("https://api.box.com/2.0/folders", headers=headers, data=folder_payload)
        with urllib.request.urlopen(req_create, timeout=10) as resp:
            folder_data = json.loads(resp.read().decode("utf-8"))
            print(f"\n✓ Successfully Created 'QuadeConnect_Projects' folder in your Box Cloud! (ID: {folder_data.get('id')})")
    except urllib.error.HTTPError as e:
        if e.code == 409: # Already exists
            print(f"\n✓ Folder 'QuadeConnect_Projects' already exists in your Box Cloud.")
        else:
            print(f"\n  Notice on folder creation: {e}")
    except Exception as e:
        print(f"  Folder creation test: {e}")

    print("=" * 60)
    return True

if __name__ == "__main__":
    test_box_connection()
