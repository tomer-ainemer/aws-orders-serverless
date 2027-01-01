"""SNS-triggered Lambda for async S3 TXT backup of deleted orders (PDF Section 5)."""

import json
from common import S3_BUCKET_NAME, get_s3_client, utc_now_iso


def _format_txt_backup(payload):
    order = payload.get("order") or {}
    price = order.get("price", 0)
    try:
        price_str = f"{float(price):.2f}"
    except (TypeError, ValueError):
        price_str = str(price)

    lines = [
        f"Order ID: {order.get('order_id', '')}",
        f"Business ID: {payload.get('business_id') or order.get('business_id', '')}",
        f"Business Email: {payload.get('business_email') or order.get('business_email', '')}",
        f"Customer Name: {order.get('customer_name', '')}",
        f"Product Description: {order.get('product_description', '')}",
        f"Price: {price_str}",
        f"Creation Date: {order.get('creation_date', '')}",
        f"Last Modified Date: {order.get('last_modified_date', '')}",
        f"Deleted At: {payload.get('deleted_at') or utc_now_iso()}",
    ]
    return "\n".join(lines) + "\n"


def lambda_handler(event, context):
    s3 = get_s3_client()
    backed_up = []

    for record in (event or {}).get("Records", []):
        sns_data = record.get("Sns") or {}
        raw_message = sns_data.get("Message")
        if not raw_message:
            continue

        payload = json.loads(raw_message) if isinstance(raw_message, str) else raw_message
        order = payload.get("order") or {}
        business_id = payload.get("business_id") or order.get("business_id")
        order_id = order.get("order_id")

        if not business_id or not order_id:
            continue

        key = f"backups/{business_id}/{order_id}.txt"
        content = _format_txt_backup(payload)

        s3.put_object(
            Bucket=S3_BUCKET_NAME,
            Key=key,
            Body=content.encode("utf-8"),
            ContentType="text/plain; charset=utf-8",
        )
        backed_up.append(key)

    return {"backed_up_count": len(backed_up), "keys": backed_up}
