#!/usr/bin/env python3
"""
Idempotent deployment script for Member 2's Async, Notifications, S3 Backup,
and Deleted Orders PDF Report Lambdas.

Deploys all 4 Lambdas using the existing AWS Academy `LabRole` (never creating
new IAM roles), wires API Gateway routes behind `CognitoOrdersAuthorizer`,
subscribes `orders-backup-txt` to SNS topic `aws-orders-deleted-topic`, and
redeploys the `prod` stage.

Works identically on both Primary and Backup AWS accounts after running
`python3 infra/setup_aws.py`.

Usage:
    python3 backend/async/deploy.py
"""

import io
from pathlib import Path
import sys
import zipfile
import boto3
from botocore.exceptions import ClientError

REGION = "us-east-1"
RUNTIME = "python3.12"
SNS_TOPIC_NAME = "aws-orders-deleted-topic"
API_NAME = "aws-orders-api"
API_STAGE = "prod"
AUTHORIZER_NAME = "CognitoOrdersAuthorizer"

BASE_DIR = Path(__file__).resolve().parent

API_LAMBDA_SPECS = [
    {
        "function_name": "orders-notify-subscribe",
        "files": ["common.py", "subscribe_notifications.py"],
        "handler": "subscribe_notifications.lambda_handler",
        "route_path": "/notifications/subscribe",
        "http_method": "POST",
        "timeout": 15,
        "description": "POST /notifications/subscribe - Subscribe business email to SNS deletion alerts",
    },
    {
        "function_name": "orders-notify-unsubscribe",
        "files": ["common.py", "unsubscribe_notifications.py"],
        "handler": "unsubscribe_notifications.lambda_handler",
        "route_path": "/notifications/unsubscribe",
        "http_method": "POST",
        "timeout": 15,
        "description": "POST /notifications/unsubscribe - Unsubscribe business email from SNS deletion alerts",
    },
    {
        "function_name": "orders-report-pdf",
        "files": [
            "common.py",
            "pdf_builder.py",
            "generate_pdf_report.py",
            "LiberationSans-Regular.ttf",
        ],
        "handler": "generate_pdf_report.lambda_handler",
        "route_path": "/reports/deleted-orders",
        "http_method": "POST",
        "timeout": 30,
        "description": "POST /reports/deleted-orders - Build PDF summary from S3 TXT backups and return pre-signed URL",
    },
]

SNS_BACKUP_SPEC = {
    "function_name": "orders-backup-txt",
    "files": ["common.py", "backup_deleted_order.py"],
    "handler": "backup_deleted_order.lambda_handler",
    "timeout": 15,
    "description": "SNS subscriber - Save deleted order snapshot as TXT backup in S3",
}


def build_zip_bytes(file_names):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fname in file_names:
            zf.write(BASE_DIR / fname, arcname=fname)
    return buf.getvalue()


def discover_infra():
    sts = boto3.client("sts", region_name=REGION)
    account_id = sts.get_caller_identity()["Account"]

    iam = boto3.client("iam", region_name=REGION)
    lab_role_arn = iam.get_role(RoleName="LabRole")["Role"]["Arn"]

    s3_bucket = f"aws-orders-serverless-{account_id}"
    s3 = boto3.client("s3", region_name=REGION)
    try:
        s3.head_bucket(Bucket=s3_bucket)
    except ClientError as exc:
        raise RuntimeError(
            f"S3 bucket '{s3_bucket}' not found. Run 'python3 infra/setup_aws.py' first."
        ) from exc

    sns = boto3.client("sns", region_name=REGION)
    sns_topic_arn = sns.create_topic(Name=SNS_TOPIC_NAME)["TopicArn"]

    apigw = boto3.client("apigateway", region_name=REGION)
    apis = apigw.get_rest_apis(limit=500).get("items", [])
    api_id = next((a["id"] for a in apis if a["name"] == API_NAME), None)
    if not api_id:
        raise RuntimeError(
            f"API Gateway '{API_NAME}' not found. Run 'python3 infra/setup_aws.py' first."
        )

    authorizers = apigw.get_authorizers(restApiId=api_id).get("items", [])
    authorizer_id = next(
        (a["id"] for a in authorizers if a["name"] == AUTHORIZER_NAME), None
    )
    if not authorizer_id:
        raise RuntimeError(
            f"Authorizer '{AUTHORIZER_NAME}' not found on API '{api_id}'. "
            "Run 'python3 infra/setup_aws.py' first."
        )

    resources = apigw.get_resources(restApiId=api_id, limit=500).get("items", [])
    resource_by_path = {r["path"]: r["id"] for r in resources}

    print(f"[OK] Account: {account_id} | Role: {lab_role_arn}")
    print(f"[OK] S3 Bucket: {s3_bucket} | SNS Topic: {sns_topic_arn}")
    print(f"[OK] API Gateway: {api_id} | Authorizer: {authorizer_id}")
    return (
        account_id,
        lab_role_arn,
        s3_bucket,
        sns_topic_arn,
        api_id,
        authorizer_id,
        resource_by_path,
    )


def deploy_lambda(lam, spec, lab_role_arn, env_vars):
    fn_name = spec["function_name"]
    zip_bytes = build_zip_bytes(spec["files"])

    try:
        lam.get_function(FunctionName=fn_name)
        exists = True
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ResourceNotFoundException":
            exists = False
        else:
            raise

    if not exists:
        resp = lam.create_function(
            FunctionName=fn_name,
            Runtime=RUNTIME,
            Role=lab_role_arn,
            Handler=spec["handler"],
            Code={"ZipFile": zip_bytes},
            Description=spec["description"],
            Timeout=spec["timeout"],
            MemorySize=256,
            Environment={"Variables": env_vars},
        )
        lam.get_waiter("function_active_v2").wait(FunctionName=fn_name)
        print(f"[CREATED] Lambda {fn_name}")
        return resp["FunctionArn"]

    lam.update_function_code(FunctionName=fn_name, ZipFile=zip_bytes)
    lam.get_waiter("function_updated_v2").wait(FunctionName=fn_name)
    resp = lam.update_function_configuration(
        FunctionName=fn_name,
        Runtime=RUNTIME,
        Role=lab_role_arn,
        Handler=spec["handler"],
        Description=spec["description"],
        Timeout=spec["timeout"],
        MemorySize=256,
        Environment={"Variables": env_vars},
    )
    lam.get_waiter("function_updated_v2").wait(FunctionName=fn_name)
    print(f"[UPDATED] Lambda {fn_name}")
    return resp["FunctionArn"]


def wire_api_method(apigw, lam, account_id, api_id, authorizer_id, resource_id, spec, fn_arn):
    http_method = spec["http_method"]
    fn_name = spec["function_name"]

    try:
        apigw.put_method(
            restApiId=api_id,
            resourceId=resource_id,
            httpMethod=http_method,
            authorizationType="COGNITO_USER_POOLS",
            authorizerId=authorizer_id,
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConflictException":
            raise
        apigw.update_method(
            restApiId=api_id,
            resourceId=resource_id,
            httpMethod=http_method,
            patchOperations=[
                {"op": "replace", "path": "/authorizationType", "value": "COGNITO_USER_POOLS"},
                {"op": "replace", "path": "/authorizerId", "value": authorizer_id},
            ],
        )

    integration_uri = (
        f"arn:aws:apigateway:{REGION}:lambda:path/2015-03-31/functions/{fn_arn}/invocations"
    )
    apigw.put_integration(
        restApiId=api_id,
        resourceId=resource_id,
        httpMethod=http_method,
        type="AWS_PROXY",
        integrationHttpMethod="POST",
        uri=integration_uri,
    )

    statement_id = f"apigw-{api_id}-{http_method.lower()}-{fn_name}"
    source_arn = f"arn:aws:execute-api:{REGION}:{account_id}:{api_id}/*/{http_method}/*"
    try:
        lam.add_permission(
            FunctionName=fn_name,
            StatementId=statement_id,
            Action="lambda:InvokeFunction",
            Principal="apigateway.amazonaws.com",
            SourceArn=source_arn,
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceConflictException":
            raise

    print(f"[WIRED] {http_method} {spec['route_path']} -> {fn_name}")


def wire_sns_lambda_subscription(sns, lam, sns_topic_arn, fn_name, fn_arn):
    statement_id = f"sns-invoke-{fn_name}"
    try:
        lam.add_permission(
            FunctionName=fn_name,
            StatementId=statement_id,
            Action="lambda:InvokeFunction",
            Principal="sns.amazonaws.com",
            SourceArn=sns_topic_arn,
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceConflictException":
            raise

    # Check if this Lambda is already subscribed to the SNS topic
    paginator = sns.get_paginator("list_subscriptions_by_topic")
    for page in paginator.paginate(TopicArn=sns_topic_arn):
        for sub in page.get("Subscriptions", []):
            if sub.get("Protocol") == "lambda" and sub.get("Endpoint") == fn_arn:
                print(f"[OK] SNS subscription exists: {sns_topic_arn} -> {fn_name}")
                return sub["SubscriptionArn"]

    resp = sns.subscribe(
        TopicArn=sns_topic_arn,
        Protocol="lambda",
        Endpoint=fn_arn,
    )
    print(f"[SUBSCRIBED] {sns_topic_arn} -> {fn_name}")
    return resp["SubscriptionArn"]


def main():
    try:
        (
            account_id,
            lab_role_arn,
            s3_bucket,
            sns_topic_arn,
            api_id,
            authorizer_id,
            resource_by_path,
        ) = discover_infra()

        lam = boto3.client("lambda", region_name=REGION)
        apigw = boto3.client("apigateway", region_name=REGION)
        sns = boto3.client("sns", region_name=REGION)

        env_vars = {
            "SNS_TOPIC_ARN": sns_topic_arn,
            "S3_BUCKET_NAME": s3_bucket,
            "PRESIGNED_URL_EXPIRY": "3600",
        }

        # 1. Deploy and wire API Gateway Lambdas (notifications + PDF report)
        for spec in API_LAMBDA_SPECS:
            resource_id = resource_by_path.get(spec["route_path"])
            if not resource_id:
                raise RuntimeError(
                    f"API Gateway path '{spec['route_path']}' not found. "
                    "Run 'python3 infra/setup_aws.py' first."
                )
            fn_arn = deploy_lambda(lam, spec, lab_role_arn, env_vars)
            wire_api_method(
                apigw, lam, account_id, api_id, authorizer_id, resource_id, spec, fn_arn
            )

        # 2. Deploy and subscribe SNS S3 TXT Backup Lambda (parallel fan-out)
        backup_arn = deploy_lambda(lam, SNS_BACKUP_SPEC, lab_role_arn, env_vars)
        wire_sns_lambda_subscription(
            sns, lam, sns_topic_arn, SNS_BACKUP_SPEC["function_name"], backup_arn
        )

        # 3. Redeploy API Gateway stage
        apigw.create_deployment(restApiId=api_id, stageName=API_STAGE)
        api_base_url = f"https://{api_id}.execute-api.{REGION}.amazonaws.com/{API_STAGE}"
        print(f"\n[DONE] Deployed Async, Notifications & PDF Report APIs to {api_base_url}")
    except (ClientError, RuntimeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
