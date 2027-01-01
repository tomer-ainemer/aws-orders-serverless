"""Lambda handler for POST /notifications/unsubscribe — Unsubscribe from deletion alerts."""

from common import (
    SNS_TOPIC_ARN,
    error_response,
    extract_auth_claims,
    find_email_subscriptions,
    get_sns_client,
    make_response,
)


def lambda_handler(event, context):
    business_id, business_email = extract_auth_claims(event)
    if not business_id:
        return error_response(401, "Unauthorized", "Invalid or missing authentication token.")

    if not business_email or not isinstance(business_email, str) or "@" not in business_email:
        return error_response(
            400,
            "BadRequest",
            "Authenticated token does not contain a valid business_email claim.",
        )

    sns = get_sns_client()
    matches = find_email_subscriptions(sns, SNS_TOPIC_ARN, business_email)

    if not matches:
        return error_response(
            404,
            "NotFound",
            "No active notification subscription found for this business.",
        )

    confirmed_arns = [
        s["SubscriptionArn"]
        for s in matches
        if s.get("SubscriptionArn", "").startswith("arn:aws:sns:")
    ]

    if not confirmed_arns:
        return error_response(
            400,
            "BadRequest",
            "Subscription is pending confirmation and cannot be unsubscribed yet.",
        )

    for arn in confirmed_arns:
        sns.unsubscribe(SubscriptionArn=arn)

    return make_response(
        200,
        {
            "message": "Successfully unsubscribed from order deletion alerts.",
            "business_email": business_email,
            "status": "unsubscribed",
        },
    )
