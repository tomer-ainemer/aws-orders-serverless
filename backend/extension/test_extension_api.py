#!/usr/bin/env python3
"""
End-to-end live verification suite for Member 3's Amazon Rekognition extension
endpoint (`POST /extension`).

Tests:
  1. POST /extension without token -> 401 Unauthorized
  2. POST /extension with invalid action -> 400 BadRequest
  3. POST /extension with non-image bytes -> 400 BadRequest
  4. POST /extension with a valid PNG image -> 200 OK from Amazon Rekognition
     returning `action == "analyze_image"`, `labels` list, and `text_lines` list
  5. Cleans up the temporary Cognito test user in `finally`.

Usage:
    python3 backend/extension/test_extension_api.py
"""

import base64
import json
import struct
import sys
import urllib.error
import urllib.request
import uuid
import zlib
import boto3

REGION = "us-east-1"
USER_POOL_NAME = "aws-orders-users"
APP_CLIENT_NAME = "aws-orders-web-client"
API_NAME = "aws-orders-api"
API_STAGE = "prod"


def make_tiny_png(width=64, height=64):
    """Build a valid 64x64 RGB PNG in pure Python (no external dependencies)."""
    def chunk(chunk_type, data):
        crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + chunk_type + data + struct.pack("!I", crc)

    raw_rows = b"".join(b"\x00" + b"\x40\x80\xc0" * width for _ in range(height))
    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw_rows))
        + chunk(b"IEND", b"")
    )


def discover_infra():
    cognito = boto3.client("cognito-idp", region_name=REGION)
    pools = cognito.list_user_pools(MaxResults=60).get("UserPools", [])
    pool_id = next(p["Id"] for p in pools if p["Name"] == USER_POOL_NAME)

    clients = cognito.list_user_pool_clients(UserPoolId=pool_id, MaxResults=60).get(
        "UserPoolClients", []
    )
    client_id = next(c["ClientId"] for c in clients if c["ClientName"] == APP_CLIENT_NAME)

    apigw = boto3.client("apigateway", region_name=REGION)
    apis = apigw.get_rest_apis(limit=500).get("items", [])
    api_id = next(a["id"] for a in apis if a["name"] == API_NAME)
    base_url = f"https://{api_id}.execute-api.{REGION}.amazonaws.com/{API_STAGE}"
    return cognito, pool_id, client_id, base_url


def create_temp_user_and_token(cognito, pool_id, client_id):
    email = f"exttest-{uuid.uuid4().hex[:10]}@example.com"
    password = "TestPassword123"
    cognito.admin_create_user(
        UserPoolId=pool_id,
        Username=email,
        UserAttributes=[
            {"Name": "email", "Value": email},
            {"Name": "email_verified", "Value": "true"},
        ],
        MessageAction="SUPPRESS",
    )
    cognito.admin_set_user_password(
        UserPoolId=pool_id,
        Username=email,
        Password=password,
        Permanent=True,
    )
    auth = cognito.initiate_auth(
        ClientId=client_id,
        AuthFlow="USER_PASSWORD_AUTH",
        AuthParameters={"USERNAME": email, "PASSWORD": password},
    )
    return email, auth["AuthenticationResult"]["IdToken"]


def http_post(url, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else b""
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = {"raw": raw}
        return exc.code, parsed


def assert_status(label, actual, expected, payload):
    if actual != expected:
        raise AssertionError(f"{label}: expected HTTP {expected}, got {actual} -> {payload}")
    print(f"[PASS] {label} -> HTTP {actual}")


def main():
    cognito, pool_id, client_id, base_url = discover_infra()
    url = f"{base_url}/extension"
    print(f"Testing Member 3 Rekognition Extension API at {url}\n")

    temp_email = None
    try:
        # 1. Unauthenticated request must be rejected by Cognito Authorizer
        status, data = http_post(url, {"action": "analyze_image", "image_base64": "AAAA"})
        assert_status("POST /extension without token", status, 401, data)

        # Create authenticated Cognito user
        temp_email, id_token = create_temp_user_and_token(cognito, pool_id, client_id)

        # 2. Invalid action -> 400
        status, data = http_post(url, {"action": "wrong_action", "image_base64": "AAAA"}, token=id_token)
        assert_status("POST /extension invalid action", status, 400, data)

        # 3. Non-image bytes -> 400
        fake_b64 = base64.b64encode(b"not a real jpeg or png").decode("ascii")
        status, data = http_post(url, {"action": "analyze_image", "image_base64": fake_b64}, token=id_token)
        assert_status("POST /extension non-image payload", status, 400, data)

        # 4. Valid PNG image -> 200 OK from live Amazon Rekognition
        png_b64 = base64.b64encode(make_tiny_png()).decode("ascii")
        status, data = http_post(url, {"action": "analyze_image", "image_base64": png_b64}, token=id_token)
        assert_status("POST /extension valid PNG via Amazon Rekognition", status, 200, data)

        if data.get("action") != "analyze_image":
            raise AssertionError(f"Expected action='analyze_image', got {data}")
        if not isinstance(data.get("labels"), list) or not isinstance(data.get("text_lines"), list):
            raise AssertionError(f"Expected list fields 'labels' and 'text_lines', got {data}")
        print(f"[PASS] Rekognition response shape verified (labels={len(data['labels'])}, text_lines={len(data['text_lines'])})")

        print("\nALL MEMBER 3 LIVE REKOGNITION EXTENSION TESTS PASSED!")
    except Exception as exc:
        print(f"\n[FAIL] {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        if temp_email:
            try:
                cognito.admin_delete_user(UserPoolId=pool_id, Username=temp_email)
            except Exception:
                pass


if __name__ == "__main__":
    main()
