#!/usr/bin/env python3
"""
Idempotent AWS Academy Learner Lab bootstrap script for aws-orders-serverless.

Provisions all foundational resources in the currently configured AWS account
(Primary or Backup) WITHOUT creating any new IAM roles (uses existing LabRole):
  1. Amazon Cognito User Pool + Public Web App Client
  2. Amazon DynamoDB table `orders` with GSI `business_id-creation_date-index`
  3. Amazon S3 bucket `aws-orders-serverless-<ACCOUNT_ID>` (private, CORS, 1-year lifecycle on `reports/`)
  4. Amazon SNS topic `aws-orders-deleted-topic` (for delete fan-out & email alerts)
  5. Amazon API Gateway REST API `aws-orders-api` with Cognito Authorizer,
     all contract resource paths, CORS OPTIONS methods, 4XX/5XX CORS headers,
     and deployed `prod` stage.

Usage:
    python3 infra/setup_aws.py
"""

import json
import sys
import boto3
from botocore.exceptions import ClientError

REGION = "us-east-1"
USER_POOL_NAME = "aws-orders-users"
APP_CLIENT_NAME = "aws-orders-web-client"
DDB_TABLE_NAME = "orders"
DDB_GSI_NAME = "business_id-creation_date-index"
SNS_TOPIC_NAME = "aws-orders-deleted-topic"
API_NAME = "aws-orders-api"
API_STAGE = "prod"
AUTHORIZER_NAME = "CognitoOrdersAuthorizer"


def get_account_and_lab_role():
    sts = boto3.client("sts", region_name=REGION)
    identity = sts.get_caller_identity()
    account_id = identity["Account"]

    iam = boto3.client("iam", region_name=REGION)
    lab_role_arn = iam.get_role(RoleName="LabRole")["Role"]["Arn"]
    print(f"[OK] AWS Account: {account_id} | Region: {REGION}")
    print(f"[OK] Using existing IAM role: {lab_role_arn}")
    return account_id, lab_role_arn


def ensure_cognito():
    cognito = boto3.client("cognito-idp", region_name=REGION)

    # Check if User Pool already exists
    pool_id = None
    paginator = cognito.get_paginator("list_user_pools")
    for page in paginator.paginate(MaxResults=60):
        for pool in page.get("UserPools", []):
            if pool["Name"] == USER_POOL_NAME:
                pool_id = pool["Id"]
                break
        if pool_id:
            break

    if pool_id:
        print(f"[OK] Cognito User Pool exists: {pool_id}")
    else:
        resp = cognito.create_user_pool(
            PoolName=USER_POOL_NAME,
            UsernameAttributes=["email"],
            AutoVerifiedAttributes=["email"],
            Policies={
                "PasswordPolicy": {
                    "MinimumLength": 8,
                    "RequireUppercase": True,
                    "RequireLowercase": True,
                    "RequireNumbers": True,
                    "RequireSymbols": False,
                }
            },
            Schema=[
                {
                    "Name": "email",
                    "AttributeDataType": "String",
                    "Required": True,
                    "Mutable": True,
                }
            ],
        )
        pool_id = resp["UserPool"]["Id"]
        print(f"[CREATED] Cognito User Pool: {pool_id}")

    pool_arn = cognito.describe_user_pool(UserPoolId=pool_id)["UserPool"]["Arn"]

    # Check if App Client already exists
    client_id = None
    clients = cognito.list_user_pool_clients(UserPoolId=pool_id, MaxResults=60).get(
        "UserPoolClients", []
    )
    for c in clients:
        if c["ClientName"] == APP_CLIENT_NAME:
            client_id = c["ClientId"]
            break

    if client_id:
        print(f"[OK] Cognito App Client exists: {client_id}")
    else:
        resp = cognito.create_user_pool_client(
            UserPoolId=pool_id,
            ClientName=APP_CLIENT_NAME,
            GenerateSecret=False,
            ExplicitAuthFlows=[
                "ALLOW_USER_PASSWORD_AUTH",
                "ALLOW_USER_SRP_AUTH",
                "ALLOW_REFRESH_TOKEN_AUTH",
            ],
            PreventUserExistenceErrors="ENABLED",
        )
        client_id = resp["UserPoolClient"]["ClientId"]
        print(f"[CREATED] Cognito App Client: {client_id}")

    return pool_id, pool_arn, client_id


def ensure_dynamodb():
    ddb = boto3.client("dynamodb", region_name=REGION)
    try:
        desc = ddb.describe_table(TableName=DDB_TABLE_NAME)["Table"]
        print(f"[OK] DynamoDB table '{DDB_TABLE_NAME}' exists (status: {desc['TableStatus']})")
        return desc["TableArn"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise

    resp = ddb.create_table(
        TableName=DDB_TABLE_NAME,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[
            {"AttributeName": "order_id", "AttributeType": "S"},
            {"AttributeName": "business_id", "AttributeType": "S"},
            {"AttributeName": "creation_date", "AttributeType": "S"},
        ],
        KeySchema=[
            {"AttributeName": "order_id", "KeyType": "HASH"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": DDB_GSI_NAME,
                "KeySchema": [
                    {"AttributeName": "business_id", "KeyType": "HASH"},
                    {"AttributeName": "creation_date", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )
    print(f"[CREATED] DynamoDB table '{DDB_TABLE_NAME}' — waiting until ACTIVE...")
    waiter = ddb.get_waiter("table_exists")
    waiter.wait(TableName=DDB_TABLE_NAME)
    print(f"[OK] DynamoDB table '{DDB_TABLE_NAME}' is ACTIVE (GSI: {DDB_GSI_NAME})")
    return resp["TableDescription"]["TableArn"]


def ensure_s3(account_id):
    s3 = boto3.client("s3", region_name=REGION)
    bucket_name = f"aws-orders-serverless-{account_id}"

    try:
        s3.head_bucket(Bucket=bucket_name)
        print(f"[OK] S3 bucket exists: {bucket_name}")
    except ClientError:
        create_kwargs = {"Bucket": bucket_name}
        if REGION != "us-east-1":
            create_kwargs["CreateBucketConfiguration"] = {"LocationConstraint": REGION}
        s3.create_bucket(**create_kwargs)
        print(f"[CREATED] S3 bucket: {bucket_name}")

    # Enforce private bucket (downloads use pre-signed URLs)
    s3.put_public_access_block(
        Bucket=bucket_name,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True,
        },
    )

    # Lifecycle rules: 30-day retention on TXT backups, 1-year retention on PDF reports
    s3.put_bucket_lifecycle_configuration(
        Bucket=bucket_name,
        LifecycleConfiguration={
            "Rules": [
                {
                    "ID": "expire-txt-backups-30-days",
                    "Filter": {"Prefix": "backups/"},
                    "Status": "Enabled",
                    "Expiration": {"Days": 30},
                },
                {
                    "ID": "expire-pdf-reports-1-year",
                    "Filter": {"Prefix": "reports/"},
                    "Status": "Enabled",
                    "Expiration": {"Days": 365},
                },
            ]
        },
    )

    # CORS for pre-signed URL downloads from static frontend
    s3.put_bucket_cors(
        Bucket=bucket_name,
        CORSConfiguration={
            "CORSRules": [
                {
                    "AllowedHeaders": ["*"],
                    "AllowedMethods": ["GET", "HEAD"],
                    "AllowedOrigins": ["*"],
                    "ExposeHeaders": ["ETag", "Content-Disposition"],
                    "MaxAgeSeconds": 3600,
                }
            ]
        },
    )
    print(
        "[OK] S3 bucket configured (private, CORS, 30-day lifecycle on 'backups/', "
        "365-day lifecycle on 'reports/')"
    )
    return bucket_name


def ensure_sns():
    sns = boto3.client("sns", region_name=REGION)
    # create_topic is idempotent by name
    topic_arn = sns.create_topic(Name=SNS_TOPIC_NAME)["TopicArn"]
    print(f"[OK] SNS topic ready: {topic_arn}")
    return topic_arn


def _ensure_api_resource(apigw, api_id, parent_id, path_part, existing_by_parent_part):
    key = (parent_id, path_part)
    if key in existing_by_parent_part:
        return existing_by_parent_part[key]
    res = apigw.create_resource(restApiId=api_id, parentId=parent_id, pathPart=path_part)
    existing_by_parent_part[key] = res["id"]
    return res["id"]


def _ensure_cors_options(apigw, api_id, resource_id, allow_methods):
    try:
        apigw.get_method(restApiId=api_id, resourceId=resource_id, httpMethod="OPTIONS")
        return
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "NotFoundException":
            raise

    apigw.put_method(
        restApiId=api_id,
        resourceId=resource_id,
        httpMethod="OPTIONS",
        authorizationType="NONE",
    )
    apigw.put_integration(
        restApiId=api_id,
        resourceId=resource_id,
        httpMethod="OPTIONS",
        type="MOCK",
        requestTemplates={"application/json": '{"statusCode": 200}'},
    )
    apigw.put_method_response(
        restApiId=api_id,
        resourceId=resource_id,
        httpMethod="OPTIONS",
        statusCode="200",
        responseParameters={
            "method.response.header.Access-Control-Allow-Headers": False,
            "method.response.header.Access-Control-Allow-Methods": False,
            "method.response.header.Access-Control-Allow-Origin": False,
        },
    )
    apigw.put_integration_response(
        restApiId=api_id,
        resourceId=resource_id,
        httpMethod="OPTIONS",
        statusCode="200",
        responseParameters={
            "method.response.header.Access-Control-Allow-Headers": "'Content-Type,Authorization'",
            "method.response.header.Access-Control-Allow-Methods": f"'{allow_methods}'",
            "method.response.header.Access-Control-Allow-Origin": "'*'",
        },
    )


def ensure_api_gateway(pool_arn):
    apigw = boto3.client("apigateway", region_name=REGION)

    api_id = None
    for item in apigw.get_rest_apis(limit=500).get("items", []):
        if item["name"] == API_NAME:
            api_id = item["id"]
            break

    if api_id:
        print(f"[OK] API Gateway REST API exists: {api_id}")
    else:
        resp = apigw.create_rest_api(
            name=API_NAME,
            description="Serverless Orders Management REST API",
            endpointConfiguration={"types": ["REGIONAL"]},
        )
        api_id = resp["id"]
        print(f"[CREATED] API Gateway REST API: {api_id}")

    # Cognito Authorizer
    authorizer_id = None
    for auth in apigw.get_authorizers(restApiId=api_id).get("items", []):
        if auth["name"] == AUTHORIZER_NAME:
            authorizer_id = auth["id"]
            break

    if authorizer_id:
        print(f"[OK] Cognito Authorizer exists: {authorizer_id}")
    else:
        resp = apigw.create_authorizer(
            restApiId=api_id,
            name=AUTHORIZER_NAME,
            type="COGNITO_USER_POOLS",
            providerARNs=[pool_arn],
            identitySource="method.request.header.Authorization",
        )
        authorizer_id = resp["id"]
        print(f"[CREATED] Cognito Authorizer: {authorizer_id}")

    # Build resource tree matching docs/api-contract.md
    resources = apigw.get_resources(restApiId=api_id, limit=500)["items"]
    root_id = next(r["id"] for r in resources if r["path"] == "/")
    existing = {
        (r.get("parentId"), r.get("pathPart")): r["id"]
        for r in resources
        if r.get("parentId")
    }

    orders_id = _ensure_api_resource(apigw, api_id, root_id, "orders", existing)
    order_item_id = _ensure_api_resource(apigw, api_id, orders_id, "{order_id}", existing)

    notifications_id = _ensure_api_resource(apigw, api_id, root_id, "notifications", existing)
    subscribe_id = _ensure_api_resource(apigw, api_id, notifications_id, "subscribe", existing)
    unsubscribe_id = _ensure_api_resource(apigw, api_id, notifications_id, "unsubscribe", existing)

    reports_id = _ensure_api_resource(apigw, api_id, root_id, "reports", existing)
    deleted_reports_id = _ensure_api_resource(apigw, api_id, reports_id, "deleted-orders", existing)

    extension_id = _ensure_api_resource(apigw, api_id, root_id, "extension", existing)

    # Enable CORS preflight on all endpoint resources
    _ensure_cors_options(apigw, api_id, orders_id, "GET,POST,OPTIONS")
    _ensure_cors_options(apigw, api_id, order_item_id, "GET,PUT,DELETE,OPTIONS")
    _ensure_cors_options(apigw, api_id, subscribe_id, "POST,OPTIONS")
    _ensure_cors_options(apigw, api_id, unsubscribe_id, "POST,OPTIONS")
    _ensure_cors_options(apigw, api_id, deleted_reports_id, "POST,OPTIONS")
    _ensure_cors_options(apigw, api_id, extension_id, "POST,OPTIONS")

    # Add CORS headers on 4XX/5XX gateway responses (so Cognito 401 errors are readable in browser)
    for response_type in ("DEFAULT_4XX", "DEFAULT_5XX"):
        apigw.put_gateway_response(
            restApiId=api_id,
            responseType=response_type,
            responseParameters={
                "gatewayresponse.header.Access-Control-Allow-Origin": "'*'",
                "gatewayresponse.header.Access-Control-Allow-Headers": "'Content-Type,Authorization'",
            },
        )

    apigw.create_deployment(restApiId=api_id, stageName=API_STAGE)
    api_base_url = f"https://{api_id}.execute-api.{REGION}.amazonaws.com/{API_STAGE}"
    print(f"[OK] API Gateway deployed: {api_base_url}")

    return {
        "api_id": api_id,
        "api_base_url": api_base_url,
        "authorizer_id": authorizer_id,
        "resources": {
            "/orders": orders_id,
            "/orders/{order_id}": order_item_id,
            "/notifications/subscribe": subscribe_id,
            "/notifications/unsubscribe": unsubscribe_id,
            "/reports/deleted-orders": deleted_reports_id,
            "/extension": extension_id,
        },
    }


def main():
    try:
        account_id, lab_role_arn = get_account_and_lab_role()
        pool_id, pool_arn, client_id = ensure_cognito()
        table_arn = ensure_dynamodb()
        bucket_name = ensure_s3(account_id)
        topic_arn = ensure_sns()
        api_info = ensure_api_gateway(pool_arn)
    except ClientError as exc:
        print(f"[ERROR] AWS call failed: {exc}", file=sys.stderr)
        sys.exit(1)

    summary = {
        "account_id": account_id,
        "region": REGION,
        "lab_role_arn": lab_role_arn,
        "cognito_user_pool_id": pool_id,
        "cognito_client_id": client_id,
        "dynamodb_table": DDB_TABLE_NAME,
        "dynamodb_gsi": DDB_GSI_NAME,
        "dynamodb_table_arn": table_arn,
        "s3_bucket": bucket_name,
        "sns_topic_arn": topic_arn,
        "api_gateway": api_info,
    }

    print("\n================ PROVISIONING SUMMARY ================")
    print(json.dumps(summary, indent=2))
    print("======================================================")


if __name__ == "__main__":
    main()
