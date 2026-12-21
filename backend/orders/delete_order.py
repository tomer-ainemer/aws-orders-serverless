"""Lambda handler for DELETE /orders/{order_id} — Delete order and trigger async SNS fan-out."""

import json
from botocore.exceptions import ClientError
from common import (
    SNS_TOPIC_ARN,
    error_response,
    extract_auth_claims,
    get_orders_table,
    get_sns_client,
    make_response,
    serialize_order,
    utc_now_iso,
)


def _format_email_message(order, deleted_at):
    return (
        "An order was deleted from your Serverless Orders account.\n\n"
        f"Order ID: {order['order_id']}\n"
        f"Customer: {order['customer_name']}\n"
        f"Product: {order['product_description']}\n"
        f"Price: ${order['price']:.2f}\n"
        f"Created At: {order['creation_date']}\n"
        f"Deleted At: {deleted_at}\n"
    )


def lambda_handler(event, context):
    business_id, business_email = extract_auth_claims(event)
    if not business_id:
        return error_response(401, "Unauthorized", "Invalid or missing authentication token.")

    order_id = ((event or {}).get("pathParameters") or {}).get("order_id")
    if not order_id:
        return error_response(400, "BadRequest", "Path parameter 'order_id' is required.")

    table = get_orders_table()
    existing = table.get_item(Key={"order_id": order_id}).get("Item")
    if not existing:
        return error_response(404, "NotFound", f"Order '{order_id}' was not found.")

    if existing.get("business_id") != business_id:
        return error_response(403, "Forbidden", "You do not have permission to delete this order.")

    try:
        table.delete_item(
            Key={"order_id": order_id},
            ConditionExpression="attribute_exists(order_id) AND business_id = :bid",
            ExpressionAttributeValues={":bid": business_id},
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return error_response(403, "Forbidden", "You do not have permission to delete this order.")
        raise

    deleted_at = utc_now_iso()
    order_snapshot = serialize_order(existing)

    # Publish async fan-out event to SNS (Member 2 email alerts + S3 TXT backup)
    if SNS_TOPIC_ARN:
        payload = {
            "event_type": "ORDER_DELETED",
            "deleted_at": deleted_at,
            "business_id": business_id,
            "business_email": business_email or "",
            "order": order_snapshot,
        }
        sns_message = {
            "default": json.dumps(payload),
            "email": _format_email_message(order_snapshot, deleted_at),
        }
        get_sns_client().publish(
            TopicArn=SNS_TOPIC_ARN,
            Subject=f"Order Deleted: {order_id}",
            MessageStructure="json",
            Message=json.dumps(sns_message),
            MessageAttributes={
                "business_id": {"DataType": "String", "StringValue": business_id},
                "event_type": {"DataType": "String", "StringValue": "ORDER_DELETED"},
            },
        )

    return make_response(
        200,
        {
            "message": "Order deleted. Notification and backup are being processed asynchronously.",
            "order_id": order_id,
            "deleted_at": deleted_at,
        },
    )
