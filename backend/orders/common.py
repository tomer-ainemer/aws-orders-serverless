"""Shared utilities for Orders CRUD Lambda handlers (Member 1)."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import math
import os
import boto3

ORDERS_TABLE_NAME = os.environ.get("ORDERS_TABLE", "orders")
ORDERS_GSI_NAME = os.environ.get("ORDERS_GSI", "business_id-creation_date-index")
SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")

CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
}

_dynamodb = None
_orders_table = None
_sns_client = None


def get_orders_table():
    global _dynamodb, _orders_table
    if _orders_table is None:
        _dynamodb = boto3.resource("dynamodb")
        _orders_table = _dynamodb.Table(ORDERS_TABLE_NAME)
    return _orders_table


def get_sns_client():
    global _sns_client
    if _sns_client is None:
        _sns_client = boto3.client("sns")
    return _sns_client


def utc_now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _json_default(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def serialize_order(item):
    """Return a JSON-safe dict representation of a DynamoDB order item."""
    return {
        "order_id": item["order_id"],
        "business_id": item["business_id"],
        "business_email": item.get("business_email", ""),
        "customer_name": item["customer_name"],
        "product_description": item["product_description"],
        "price": float(item["price"]) if isinstance(item["price"], Decimal) else item["price"],
        "creation_date": item["creation_date"],
        "last_modified_date": item["last_modified_date"],
    }


def make_response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": CORS_HEADERS,
        "body": json.dumps(body, default=_json_default),
    }


def error_response(status_code, error_code, message):
    return make_response(status_code, {"error": error_code, "message": message})


def extract_auth_claims(event):
    """Extract verified business_id (sub) and business_email (email) from Cognito JWT claims."""
    claims = (
        (event or {})
        .get("requestContext", {})
        .get("authorizer", {})
        .get("claims", {})
    )
    if not isinstance(claims, dict):
        return None, None
    business_id = claims.get("sub")
    business_email = claims.get("email")
    return business_id, business_email


def parse_json_body(event):
    """Parse API Gateway JSON body into a dict, or return None if invalid."""
    raw_body = (event or {}).get("body")
    if raw_body is None or raw_body == "":
        return None
    if isinstance(raw_body, dict):
        return raw_body
    try:
        parsed = json.loads(raw_body)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def parse_non_empty_string(value):
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def parse_non_negative_price(value):
    """Validate numeric price >= 0 (rejecting booleans, NaN, Inf) and convert to Decimal."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    try:
        return Decimal(str(round(float(value), 2)))
    except InvalidOperation:
        return None
