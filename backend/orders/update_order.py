"""Lambda handler for PUT /orders/{order_id} — Update an order with ownership enforcement."""

from botocore.exceptions import ClientError
from common import (
    error_response,
    extract_auth_claims,
    get_orders_table,
    make_response,
    parse_json_body,
    parse_non_empty_string,
    parse_non_negative_price,
    serialize_order,
    utc_now_iso,
)

INVALID_UPDATE_MSG = (
    "Invalid update payload. Provide valid 'customer_name', 'product_description', "
    "or numeric 'price' (>= 0)."
)


def lambda_handler(event, context):
    business_id, _ = extract_auth_claims(event)
    if not business_id:
        return error_response(401, "Unauthorized", "Invalid or missing authentication token.")

    order_id = ((event or {}).get("pathParameters") or {}).get("order_id")
    if not order_id:
        return error_response(400, "BadRequest", "Path parameter 'order_id' is required.")

    body = parse_json_body(event)
    if body is None:
        return error_response(400, "BadRequest", INVALID_UPDATE_MSG)

    updates = {}
    if "customer_name" in body:
        val = parse_non_empty_string(body["customer_name"])
        if val is None:
            return error_response(400, "BadRequest", INVALID_UPDATE_MSG)
        updates["customer_name"] = val

    if "product_description" in body:
        val = parse_non_empty_string(body["product_description"])
        if val is None:
            return error_response(400, "BadRequest", INVALID_UPDATE_MSG)
        updates["product_description"] = val

    if "price" in body:
        val = parse_non_negative_price(body["price"])
        if val is None:
            return error_response(400, "BadRequest", INVALID_UPDATE_MSG)
        updates["price"] = val

    if not updates:
        return error_response(400, "BadRequest", INVALID_UPDATE_MSG)

    table = get_orders_table()
    existing = table.get_item(Key={"order_id": order_id}).get("Item")
    if not existing:
        return error_response(404, "NotFound", f"Order '{order_id}' was not found.")

    if existing.get("business_id") != business_id:
        return error_response(403, "Forbidden", "You do not have permission to update this order.")

    updates["last_modified_date"] = utc_now_iso()

    expr_names = {}
    expr_values = {":bid": business_id}
    set_clauses = []
    for idx, (field, value) in enumerate(updates.items()):
        name_placeholder = f"#f{idx}"
        val_placeholder = f":v{idx}"
        expr_names[name_placeholder] = field
        expr_values[val_placeholder] = value
        set_clauses.append(f"{name_placeholder} = {val_placeholder}")

    try:
        resp = table.update_item(
            Key={"order_id": order_id},
            UpdateExpression="SET " + ", ".join(set_clauses),
            ConditionExpression="attribute_exists(order_id) AND business_id = :bid",
            ExpressionAttributeNames=expr_names,
            ExpressionAttributeValues=expr_values,
            ReturnValues="ALL_NEW",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return error_response(403, "Forbidden", "You do not have permission to update this order.")
        raise

    return make_response(200, {"order": serialize_order(resp["Attributes"])})
