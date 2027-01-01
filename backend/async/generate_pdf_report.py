"""Lambda handler for POST /reports/deleted-orders — Generate PDF summary from S3 TXT backups."""

from datetime import datetime, timezone
from common import (
    PRESIGNED_URL_EXPIRY,
    S3_BUCKET_NAME,
    error_response,
    extract_auth_claims,
    get_s3_client,
    make_response,
    utc_now_iso,
)
from pdf_builder import build_deleted_orders_pdf

FIELD_MAP = {
    "Order ID": "order_id",
    "Business ID": "business_id",
    "Business Email": "business_email",
    "Customer Name": "customer_name",
    "Product Description": "product_description",
    "Price": "price",
    "Creation Date": "creation_date",
    "Last Modified Date": "last_modified_date",
    "Deleted At": "deleted_at",
}


def _parse_txt_backup(text):
    parsed = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        mapped = FIELD_MAP.get(key.strip())
        if mapped:
            parsed[mapped] = value.strip()
    return parsed


def lambda_handler(event, context):
    business_id, business_email = extract_auth_claims(event)
    if not business_id:
        return error_response(401, "Unauthorized", "Invalid or missing authentication token.")

    s3 = get_s3_client()
    prefix = f"backups/{business_id}/"

    txt_keys = []
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=S3_BUCKET_NAME, Prefix=prefix):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            if key.endswith(".txt"):
                txt_keys.append(key)

    if not txt_keys:
        return error_response(
            404,
            "NotFound",
            "No deleted order TXT backups found for this business.",
        )

    deleted_orders = []
    for key in txt_keys:
        raw_text = s3.get_object(Bucket=S3_BUCKET_NAME, Key=key)["Body"].read().decode(
            "utf-8", errors="replace"
        )
        order_data = _parse_txt_backup(raw_text)
        # Double-check business isolation on parsed content
        if order_data.get("business_id") and order_data["business_id"] != business_id:
            continue
        deleted_orders.append(order_data)

    if not deleted_orders:
        return error_response(
            404,
            "NotFound",
            "No deleted order TXT backups found for this business.",
        )

    # Sort newest deletions first
    deleted_orders.sort(key=lambda o: o.get("deleted_at", ""), reverse=True)

    generated_at = utc_now_iso()
    file_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    report_key = f"reports/{business_id}/deleted-orders-{file_ts}.pdf"

    pdf_bytes = build_deleted_orders_pdf(
        business_id=business_id,
        business_email=business_email,
        generated_at=generated_at,
        deleted_orders=deleted_orders,
    )

    s3.put_object(
        Bucket=S3_BUCKET_NAME,
        Key=report_key,
        Body=pdf_bytes,
        ContentType="application/pdf",
        ContentDisposition='inline; filename="deleted-orders-report.pdf"',
    )

    download_url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": S3_BUCKET_NAME, "Key": report_key},
        ExpiresIn=PRESIGNED_URL_EXPIRY,
    )

    return make_response(
        201,
        {
            "message": "Deleted orders PDF report generated successfully.",
            "report_key": report_key,
            "deleted_orders_count": len(deleted_orders),
            "download_url": download_url,
            "expires_in_seconds": PRESIGNED_URL_EXPIRY,
        },
    )
