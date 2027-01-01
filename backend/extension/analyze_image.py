"""Lambda handler for POST /extension — Suggest a product description from a photo (Amazon Rekognition)."""

import base64
import binascii
import json
import boto3
from botocore.exceptions import ClientError

CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
}

MAX_IMAGE_BYTES = 4 * 1024 * 1024  # Lambda accepts 6 MB requests, and base64 adds a third
MAX_LABELS = 8
MIN_CONFIDENCE = 75
MAX_TEXT_LINES = 5

# Rekognition errors caused by the image itself, not by our system
IMAGE_ERRORS = {"InvalidImageFormatException", "ImageTooLargeException", "InvalidParameterException"}

_rekognition = None


def get_rekognition_client():
    global _rekognition
    if _rekognition is None:
        _rekognition = boto3.client("rekognition")
    return _rekognition


def make_response(status_code, body):
    return {"statusCode": status_code, "headers": CORS_HEADERS, "body": json.dumps(body)}


def error_response(status_code, error_code, message):
    return make_response(status_code, {"error": error_code, "message": message})


def parse_image(event):
    """Return the decoded image bytes from the JSON body, or None if the body is invalid."""
    try:
        body = json.loads((event or {}).get("body") or "")
    except (TypeError, ValueError):
        return None
    if not isinstance(body, dict) or body.get("action") != "analyze_image":
        return None
    encoded = body.get("image_base64")
    if not isinstance(encoded, str) or not encoded:
        return None
    try:
        return base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return None


def lambda_handler(event, context):
    claims = ((event or {}).get("requestContext", {}).get("authorizer") or {}).get("claims") or {}
    if not claims.get("sub"):
        return error_response(401, "Unauthorized", "Invalid or missing authentication token.")

    image = parse_image(event)
    if not image:
        return error_response(
            400, "BadRequest", "Fields 'action' (\"analyze_image\") and 'image_base64' (JPEG or PNG) are required."
        )
    if len(image) > MAX_IMAGE_BYTES:
        return error_response(400, "BadRequest", "The image is too large. The limit is 4 MB.")

    # The image goes straight to Rekognition and is never stored.
    rekognition = get_rekognition_client()
    try:
        labels = rekognition.detect_labels(
            Image={"Bytes": image}, MaxLabels=MAX_LABELS, MinConfidence=MIN_CONFIDENCE
        )["Labels"]
        detections = rekognition.detect_text(Image={"Bytes": image})["TextDetections"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] in IMAGE_ERRORS:
            return error_response(400, "BadRequest", "The image could not be read. Use a JPEG or PNG photo.")
        raise

    text_lines = [
        d["DetectedText"] for d in detections if d["Type"] == "LINE" and d["Confidence"] >= MIN_CONFIDENCE
    ]
    return make_response(
        200,
        {
            "action": "analyze_image",
            "labels": [{"name": l["Name"], "confidence": round(l["Confidence"], 1)} for l in labels],
            "text_lines": text_lines[:MAX_TEXT_LINES],
        },
    )
