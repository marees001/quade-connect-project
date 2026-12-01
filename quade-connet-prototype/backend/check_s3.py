import os
import sys

# Load backend .env manually
backend_dir = os.path.dirname(os.path.abspath(__file__))
env_file = os.path.join(backend_dir, ".env")
if os.path.exists(env_file):
    with open(env_file, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip().strip('"').strip("'")

bucket_name = os.getenv("S3_BUCKET", "quadeconnectbucket")
region = os.getenv("S3_REGION", "eu-north-1")
access_key = os.getenv("AWS_ACCESS_KEY_ID", "")
secret_key = os.getenv("AWS_SECRET_ACCESS_KEY", "")

print("========================================================")
print("  QUADE CONNECT — AWS S3 Cloud Verification Tool")
print("========================================================")
print(f"Target Bucket : {bucket_name}")
print(f"Target Region : {region}")
print(f"File System ID: {os.getenv('AWS_S3_FILES_ID', 'fs-0b24c7df6f835da4f')}")
print(f"IAM Access Role: {os.getenv('AWS_IAM_ROLE', 'S3FilesRole_18c03b')}")
print("--------------------------------------------------------")

if not access_key or not secret_key:
    print("\n[STATUS]: AWS IAM Access Key & Secret Key are NOT yet set in .env")
    print(f"\nTo inspect the bucket directly right now:")
    print(f"1. Open the AWS S3 Console in your browser:")
    print(f"   https://{region}.console.aws.amazon.com/s3/buckets/{bucket_name}?region={region}&tab=objects\n")
    print(f"2. To allow this script and QUADE CONNECT to upload & inspect objects programmatically:")
    print(f"   Paste your AWS IAM Access Key & Secret into: {os.path.join(backend_dir, '.env')}")
    print(f"   AWS_ACCESS_KEY_ID=your_key")
    print(f"   AWS_SECRET_ACCESS_KEY=your_secret\n")
    sys.exit(0)

try:
    import boto3
    s3 = boto3.client(
        "s3",
        region_name=region,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key
    )
    
    print("\n[CONNECTING] Querying AWS S3 API...")
    res = s3.list_objects_v2(Bucket=bucket_name)
    
    contents = res.get("Contents", [])
    if not contents:
        print(f"\nBucket '{bucket_name}' is currently empty (0 objects).")
        print("Ready to receive uploads from QUADE CONNECT Client Portal!")
    else:
        print(f"\nFound {len(contents)} object(s) in '{bucket_name}':")
        for obj in contents:
            print(f"  • {obj['Key']} ({obj['Size']} bytes, Last Modified: {obj['LastModified']})")
            
except Exception as e:
    print(f"\n[AWS API ERROR]: {e}")
print("========================================================")
