"""Lambda handler for GET /orders/{order_id} — Fetch a single order with ownership check."""

from common import (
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

    order_id = ((event or {}).get("pathParameters") or {}).get("order_id")
    if not order_id:
        return error_response(400, "BadRequest", "Path parameter 'order_id' is required.")

    table = get_orders_table()
    item = table.get_item(Key={"order_id": order_id}).get("Item")
    if not item:
        return error_response(404, "NotFound", f"Order '{order_id}' was not found.")

    if item.get("business_id") != business_id:
        return error_response(403, "Forbidden", "You do not have permission to view this order.")

    return make_response(200, {"order": serialize_order(item)})
