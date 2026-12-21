"""Lambda handler for GET /orders — List all orders for the authenticated business."""

from boto3.dynamodb.conditions import Key
from common import (
    ORDERS_GSI_NAME,
    error_response,
    extract_auth_claims,
    get_orders_table,
    make_response,
    serialize_order,
)


def lambda_handler(event, context):
    business_id, _ = extract_auth_claims(event)
    if not business_id:
        return error_response(401, "Unauthorized", "Invalid or missing authentication token.")

    query_params = (event or {}).get("queryStringParameters") or {}
    sort_dir = query_params.get("sort", "desc")
    if sort_dir not in ("asc", "desc"):
        return error_response(
            400,
            "BadRequest",
            "Query parameter 'sort' must be 'asc' or 'desc'.",
        )

    table = get_orders_table()
    query_kwargs = {
        "IndexName": ORDERS_GSI_NAME,
        "KeyConditionExpression": Key("business_id").eq(business_id),
        "ScanIndexForward": sort_dir == "asc",
    }

    items = []
    while True:
        resp = table.query(**query_kwargs)
        items.extend(resp.get("Items", []))
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break
        query_kwargs["ExclusiveStartKey"] = last_key

    orders = [serialize_order(item) for item in items]
    return make_response(200, {"orders": orders, "count": len(orders)})
