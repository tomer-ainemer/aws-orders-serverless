#!/usr/bin/env python3
"""
End-to-end live verification suite for Member 1's Orders CRUD API.

Creates two temporary Cognito business users, authenticates both to obtain real
JWT ID tokens, exercises all 5 endpoints + status codes (200, 201, 400, 401,
403, 404) + cross-tenant ownership isolation, and cleans up all test data.

Usage:
    python3 backend/orders/test_orders_api.py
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


def discover_endpoints():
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


def create_temp_user_and_login(cognito, pool_id, client_id, email, password):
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
    return auth["AuthenticationResult"]["IdToken"]


def http_call(url, method="GET", token=None, body=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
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
        raise AssertionError(f"[FAIL] {label}: expected HTTP {expected}, got {actual} -> {payload}")
    print(f"[PASS] {label} -> HTTP {actual}")


def main():
    cognito, pool_id, client_id, base_url = discover_endpoints()
    run_id = uuid.uuid4().hex[:8]
    user_a = f"biz-a-{run_id}@example.com"
    user_b = f"biz-b-{run_id}@example.com"
    password = f"TestPass123{run_id}"
    created_order_ids = []

    print(f"Testing Orders API at {base_url}\n")

    try:
        token_a = create_temp_user_and_login(cognito, pool_id, client_id, user_a, password)
        token_b = create_temp_user_and_login(cognito, pool_id, client_id, user_b, password)

        # 1. Unauthenticated request -> 401
        status, data = http_call(f"{base_url}/orders", "GET")
        assert_status("GET /orders without token", status, 401, data)

        # 2. Invalid POST payload -> 400
        status, data = http_call(
            f"{base_url}/orders",
            "POST",
            token=token_a,
            body={"customer_name": "", "product_description": "Test", "price": -5},
        )
        assert_status("POST /orders invalid payload", status, 400, data)

        # 3. Create 2 orders as Business A -> 201
        status, data = http_call(
            f"{base_url}/orders",
            "POST",
            token=token_a,
            body={
                "customer_name": "Jane Doe",
                "product_description": "Espresso Machine - Model X",
                "price": 249.99,
            },
        )
        assert_status("POST /orders #1 (Business A)", status, 201, data)
        order_1 = data["order"]
        assert order_1["business_email"] == user_a
        created_order_ids.append(order_1["order_id"])

        time.sleep(1.1)  # Ensure distinct creation_date timestamps for sort test

        status, data = http_call(
            f"{base_url}/orders",
            "POST",
            token=token_a,
            body={
                "customer_name": "John Smith",
                "product_description": "Coffee Grinder",
                "price": 89.5,
            },
        )
        assert_status("POST /orders #2 (Business A)", status, 201, data)
        order_2 = data["order"]
        created_order_ids.append(order_2["order_id"])

        # 4. List orders (desc, asc, invalid sort)
        status, data = http_call(f"{base_url}/orders?sort=desc", "GET", token=token_a)
        assert_status("GET /orders?sort=desc (Business A)", status, 200, data)
        assert data["count"] == 2
        assert data["orders"][0]["order_id"] == order_2["order_id"]

        status, data = http_call(f"{base_url}/orders?sort=asc", "GET", token=token_a)
        assert_status("GET /orders?sort=asc (Business A)", status, 200, data)
        assert data["orders"][0]["order_id"] == order_1["order_id"]

        status, data = http_call(f"{base_url}/orders?sort=bad", "GET", token=token_a)
        assert_status("GET /orders?sort=bad", status, 400, data)

        # Business B should see 0 orders
        status, data = http_call(f"{base_url}/orders", "GET", token=token_b)
        assert_status("GET /orders (Business B sees 0)", status, 200, data)
        assert data["count"] == 0

        # 5. Get single order (200, 404, 403)
        status, data = http_call(
            f"{base_url}/orders/{order_1['order_id']}", "GET", token=token_a
        )
        assert_status("GET /orders/{id} (Owner)", status, 200, data)
        assert data["order"]["price"] == 249.99

        status, data = http_call(f"{base_url}/orders/ord_does_not_exist", "GET", token=token_a)
        assert_status("GET /orders/{missing}", status, 404, data)

        status, data = http_call(
            f"{base_url}/orders/{order_1['order_id']}", "GET", token=token_b
        )
        assert_status("GET /orders/{id} (Other business -> 403)", status, 403, data)

        # 6. Update order (403 other business, 400 invalid, 200 owner)
        status, data = http_call(
            f"{base_url}/orders/{order_1['order_id']}",
            "PUT",
            token=token_b,
            body={"price": 1.0},
        )
        assert_status("PUT /orders/{id} (Other business -> 403)", status, 403, data)

        status, data = http_call(
            f"{base_url}/orders/{order_1['order_id']}",
            "PUT",
            token=token_a,
            body={},
        )
        assert_status("PUT /orders/{id} (Empty body -> 400)", status, 400, data)

        time.sleep(1.1)
        status, data = http_call(
            f"{base_url}/orders/{order_1['order_id']}",
            "PUT",
            token=token_a,
            body={"product_description": "Espresso Machine - Model X Pro", "price": 279.99},
        )
        assert_status("PUT /orders/{id} (Owner -> 200)", status, 200, data)
        assert data["order"]["price"] == 279.99
        assert data["order"]["creation_date"] == order_1["creation_date"]
        assert data["order"]["last_modified_date"] > order_1["last_modified_date"]

        # 7. Delete order (403 other business, 200 owner, then 404)
        status, data = http_call(
            f"{base_url}/orders/{order_1['order_id']}", "DELETE", token=token_b
        )
        assert_status("DELETE /orders/{id} (Other business -> 403)", status, 403, data)

        status, data = http_call(
            f"{base_url}/orders/{order_1['order_id']}", "DELETE", token=token_a
        )
        assert_status("DELETE /orders/{id} (Owner -> 200)", status, 200, data)
        created_order_ids.remove(order_1["order_id"])

        status, data = http_call(
            f"{base_url}/orders/{order_1['order_id']}", "GET", token=token_a
        )
        assert_status("GET deleted order -> 404", status, 404, data)

        # Delete second test order as cleanup
        status, data = http_call(
            f"{base_url}/orders/{order_2['order_id']}", "DELETE", token=token_a
        )
        assert_status("DELETE /orders/#2 cleanup -> 200", status, 200, data)
        created_order_ids.remove(order_2["order_id"])

        print("\nALL MEMBER 1 LIVE API TESTS PASSED!")
    finally:
        # Clean up any leftover orders and temporary Cognito users
        if created_order_ids:
            table = boto3.resource("dynamodb", region_name=REGION).Table("orders")
            for oid in created_order_ids:
                table.delete_item(Key={"order_id": oid})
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
