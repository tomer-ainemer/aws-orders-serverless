"""Lambda handler for POST /notifications/subscribe — Subscribe business email to deletion alerts."""

import json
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
    filter_policy = json.dumps({"business_id": [business_id]})

    existing = find_email_subscriptions(sns, SNS_TOPIC_ARN, business_email)
    confirmed_arns = [
        s["SubscriptionArn"]
        for s in existing
        if s.get("SubscriptionArn", "").startswith("arn:aws:sns:")
    ]

    if confirmed_arns:
        # Ensure the filter policy is scoped strictly to this business_id
        sns.set_subscription_attributes(
            SubscriptionArn=confirmed_arns[0],
            AttributeName="FilterPolicy",
            AttributeValue=filter_policy,
        )
        return make_response(
            200,
            {
                "message": "Already subscribed to order deletion alerts.",
                "business_email": business_email,
                "status": "subscribed",
            },
        )

    # Create (or re-trigger confirmation for) email subscription filtered by business_id
    sns.subscribe(
        TopicArn=SNS_TOPIC_ARN,
        Protocol="email",
        Endpoint=business_email,
        Attributes={"FilterPolicy": filter_policy},
    )

    return make_response(
        200,
        {
            "message": "Subscription initiated. Please confirm the verification email sent to your inbox.",
            "business_email": business_email,
            "status": "pending_confirmation",
        },
    )
