"""Shared utilities for Async Notification, S3 Backup, and PDF Report Lambdas (Member 2)."""

from datetime import datetime, timezone
import json
import os
import boto3

SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME", "")
PRESIGNED_URL_EXPIRY = int(os.environ.get("PRESIGNED_URL_EXPIRY", "3600"))

CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
}

_sns_client = None
_s3_client = None


def get_sns_client():
    global _sns_client
    if _sns_client is None:
        _sns_client = boto3.client("sns")
    return _sns_client


def get_s3_client():
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client("s3")
    return _s3_client


def utc_now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_response(status_code, body):
    return {
        "statusCode": status_code,
        "headers": CORS_HEADERS,
        "body": json.dumps(body),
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


def find_email_subscriptions(sns_client, topic_arn, email):
    """Return all SNS email subscriptions on topic_arn matching email (case-insensitive)."""
    matches = []
    target = email.strip().lower()
    paginator = sns_client.get_paginator("list_subscriptions_by_topic")
    for page in paginator.paginate(TopicArn=topic_arn):
        for sub in page.get("Subscriptions", []):
            if (
                sub.get("Protocol") == "email"
                and (sub.get("Endpoint") or "").strip().lower() == target
            ):
                matches.append(sub)
    return matches
