"""Lambda handler for POST /orders — Create a new order."""

import uuid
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


def lambda_handler(event, context):
    business_id, business_email = extract_auth_claims(event)
    if not business_id:
        return error_response(401, "Unauthorized", "Invalid or missing authentication token.")

    body = parse_json_body(event)
    if body is None:
        return error_response(
            400,
            "BadRequest",
            "Fields 'customer_name', 'product_description', and numeric 'price' (>= 0) are required.",
        )

    customer_name = parse_non_empty_string(body.get("customer_name"))
    product_description = parse_non_empty_string(body.get("product_description"))
    price = parse_non_negative_price(body.get("price"))

    if customer_name is None or product_description is None or price is None:
        return error_response(
            400,
            "BadRequest",
            "Fields 'customer_name', 'product_description', and numeric 'price' (>= 0) are required.",
        )

    now = utc_now_iso()
    order_item = {
        "order_id": f"ord_{uuid.uuid4().hex[:20]}",
        "business_id": business_id,
        "business_email": business_email or "",
        "customer_name": customer_name,
        "product_description": product_description,
        "price": price,
        "creation_date": now,
        "last_modified_date": now,
    }

    table = get_orders_table()
    table.put_item(Item=order_item)

    return make_response(201, {"order": serialize_order(order_item)})
