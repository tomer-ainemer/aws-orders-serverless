#!/usr/bin/env python3
"""
End-to-end live verification suite for Member 2's Async, Notifications,
S3 TXT Backup, and Deleted Orders PDF Report pipeline.

Tests:
  1. 401 Unauthorized on unauthenticated calls to all 3 endpoints
  2. POST /notifications/unsubscribe -> 404 when not subscribed
  3. POST /notifications/subscribe -> 200 pending_confirmation
  4. POST /notifications/unsubscribe -> 400 when pending confirmation
  5. POST /reports/deleted-orders -> 404 when no deleted backups exist
  6. Full async fan-out: Business A creates & deletes 2 orders -> SNS triggers
     `orders-backup-txt` -> verifies both TXT backup files appear in S3
  7. Cross-tenant isolation: Business B calls POST /reports/deleted-orders -> 404
  8. Business A calls POST /reports/deleted-orders -> 201 + downloads real PDF
     from the pre-signed URL and validates `%PDF-1.4` / `%%EOF` & order data
  9. Cleans up all temporary Cognito users, S3 backups, and S3 PDF reports.

Usage:
    python3 backend/async/test_async_api.py
"""

import json
import sys
import time
import urllib.error
import urllib.request
import uuid
import boto3

REGION = "us-east-1"
USER_POOL_NAME = "aws-orders-users"
APP_CLIENT_NAME = "aws-orders-web-client"
API_NAME = "aws-orders-api"
API_STAGE = "prod"
SNS_TOPIC_NAME = "aws-orders-deleted-topic"


def discover_infra():
    sts = boto3.client("sts", region_name=REGION)
    account_id = sts.get_caller_identity()["Account"]
    s3_bucket = f"aws-orders-serverless-{account_id}"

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

    sns = boto3.client("sns", region_name=REGION)
    sns_topic_arn = sns.create_topic(Name=SNS_TOPIC_NAME)["TopicArn"]

    return cognito, pool_id, client_id, base_url, s3_bucket, sns, sns_topic_arn


def create_temp_user_and_login(cognito, pool_id, client_id, email, password):
    resp = cognito.admin_create_user(
        UserPoolId=pool_id,
        Username=email,
        UserAttributes=[
            {"Name": "email", "Value": email},
            {"Name": "email_verified", "Value": "true"},
        ],
        MessageAction="SUPPRESS",
    )
    sub = next(a["Value"] for a in resp["User"]["Attributes"] if a["Name"] == "sub")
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
    return auth["AuthenticationResult"]["IdToken"], sub


def http_call(url, method="POST", token=None, body=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        try:
            parsed = json.loads(raw) if raw else {}
        except ValueError:
            parsed = {"raw": raw}
        return err.code, parsed


def assert_status(label, actual, expected, payload):
    if actual != expected:
        raise AssertionError(
            f"[FAIL] {label}: expected HTTP {expected}, got {actual} -> {payload}"
        )
    print(f"[PASS] {label} -> HTTP {actual}")


def wait_for_s3_keys(s3, bucket, keys, timeout_sec=20):
    deadline = time.time() + timeout_sec
    remaining = set(keys)
    while remaining and time.time() < deadline:
        for key in list(remaining):
            try:
                s3.head_object(Bucket=bucket, Key=key)
                remaining.remove(key)
            except Exception:
                pass
        if remaining:
            time.sleep(1.0)
    if remaining:
        raise AssertionError(f"[FAIL] Timed out waiting for S3 backup keys: {sorted(remaining)}")


def main():
    cognito, pool_id, client_id, base_url, s3_bucket, sns, sns_topic_arn = discover_infra()
    s3 = boto3.client("s3", region_name=REGION)

    run_id = uuid.uuid4().hex[:8]
    user_a = f"async-a-{run_id}@example.com"
    user_b = f"async-b-{run_id}@example.com"
    password = f"TestPass123{run_id}"
    s3_keys_to_clean = []

    print(f"Testing Member 2 Async/Report APIs at {base_url}\n")

    try:
        # 1. Unauthenticated requests -> 401
        for path in (
            "/notifications/subscribe",
            "/notifications/unsubscribe",
            "/reports/deleted-orders",
        ):
            status, data = http_call(f"{base_url}{path}", "POST", body={})
            assert_status(f"POST {path} without token", status, 401, data)

        token_a, sub_a = create_temp_user_and_login(cognito, pool_id, client_id, user_a, password)
        token_b, _ = create_temp_user_and_login(cognito, pool_id, client_id, user_b, password)

        # 2. Unsubscribe when not subscribed -> 404
        status, data = http_call(
            f"{base_url}/notifications/unsubscribe", "POST", token=token_a, body={}
        )
        assert_status("POST /notifications/unsubscribe (not subscribed)", status, 404, data)

        # 3. Subscribe -> 200 pending_confirmation
        status, data = http_call(
            f"{base_url}/notifications/subscribe", "POST", token=token_a, body={}
        )
        assert_status("POST /notifications/subscribe", status, 200, data)
        assert data.get("status") == "pending_confirmation", data
        assert data.get("business_email") == user_a, data

        # 4. Unsubscribe while still pending confirmation -> 400
        status, data = http_call(
            f"{base_url}/notifications/unsubscribe", "POST", token=token_a, body={}
        )
        assert_status("POST /notifications/unsubscribe (pending)", status, 400, data)

        # 5. Report before any deleted orders -> 404
        status, data = http_call(
            f"{base_url}/reports/deleted-orders", "POST", token=token_a, body={}
        )
        assert_status("POST /reports/deleted-orders (empty)", status, 404, data)

        # 6. Create & delete 2 orders as Business A (English + Hebrew) to trigger async SNS -> S3 TXT backup
        deleted_ids = []
        for idx, (cust, prod, price) in enumerate(
            [
                ("Alice Cohen", "Industrial Blender 9000", 349.50),
                ("תומר כהן", "מכונת אספרסו Model X", 249.99),
            ],
            start=1,
        ):
            status, created = http_call(
                f"{base_url}/orders",
                "POST",
                token=token_a,
                body={"customer_name": cust, "product_description": prod, "price": price},
            )
            assert_status(f"POST /orders #{idx} (setup)", status, 201, created)
            oid = created["order"]["order_id"]

            status, deleted = http_call(
                f"{base_url}/orders/{oid}", "DELETE", token=token_a
            )
            assert_status(f"DELETE /orders/{oid} (triggers SNS fan-out)", status, 200, deleted)
            deleted_ids.append(oid)

        expected_txt_keys = [f"backups/{sub_a}/{oid}.txt" for oid in deleted_ids]
        s3_keys_to_clean.extend(expected_txt_keys)
        wait_for_s3_keys(s3, s3_bucket, expected_txt_keys, timeout_sec=20)
        print(f"[PASS] Async S3 TXT backups created for both deleted orders")

        # Verify TXT backup content includes business & order metadata
        sample_txt = (
            s3.get_object(Bucket=s3_bucket, Key=expected_txt_keys[0])["Body"]
            .read()
            .decode("utf-8")
        )
        assert f"Business ID: {sub_a}" in sample_txt, sample_txt
        assert "Alice Cohen" in sample_txt, sample_txt
        assert "Industrial Blender 9000" in sample_txt, sample_txt
        print("[PASS] S3 TXT backup content verified")

        # 7. Cross-tenant check: Business B must NOT see Business A's deleted orders
        status, data = http_call(
            f"{base_url}/reports/deleted-orders", "POST", token=token_b, body={}
        )
        assert_status("POST /reports/deleted-orders (Business B isolated)", status, 404, data)

        # 8. Generate PDF report as Business A -> 201 + verify real downloadable PDF
        status, report = http_call(
            f"{base_url}/reports/deleted-orders", "POST", token=token_a, body={}
        )
        assert_status("POST /reports/deleted-orders (Business A)", status, 201, report)
        assert report["deleted_orders_count"] == 2, report
        assert report["report_key"].startswith(f"reports/{sub_a}/"), report
        assert report["report_key"].endswith(".pdf"), report
        s3_keys_to_clean.append(report["report_key"])

        with urllib.request.urlopen(report["download_url"], timeout=20) as pdf_resp:
            assert pdf_resp.status == 200
            content_type = pdf_resp.headers.get("Content-Type", "")
            assert "application/pdf" in content_type, content_type
            pdf_bytes = pdf_resp.read()

        assert pdf_bytes.startswith(b"%PDF-1.4"), "Invalid PDF header"
        assert b"%%EOF" in pdf_bytes[-32:], "Missing PDF EOF marker"
        assert b"Industrial Blender 9000" in pdf_bytes, "Order #1 missing from PDF"
        assert b"/LiberationSans" in pdf_bytes, "Embedded Hebrew TrueType font missing from PDF"
        assert b"????" not in pdf_bytes, "Hebrew text fell back to question marks"
        print(f"[PASS] Downloaded and validated real PDF with Hebrew support ({len(pdf_bytes)} bytes) via pre-signed URL")

        print("\nALL MEMBER 2 LIVE ASYNC & PDF REPORT TESTS PASSED!")
    finally:
        # Clean up test S3 objects
        for key in s3_keys_to_clean:
            try:
                s3.delete_object(Bucket=s3_bucket, Key=key)
            except Exception:
                pass
        # Clean up temporary Cognito users
        for username in (user_a, user_b):
            try:
                cognito.admin_delete_user(UserPoolId=pool_id, Username=username)
            except Exception:
                pass


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\n{exc}", file=sys.stderr)
        sys.exit(1)
