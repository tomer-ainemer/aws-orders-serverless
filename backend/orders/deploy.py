#!/usr/bin/env python3
"""
Idempotent deployment script for Member 1's Orders CRUD Lambdas.

Deploys all 5 Orders Lambda functions using the existing AWS Academy `LabRole`
(never creating new IAM roles), wires them to `aws-orders-api` with the
Cognito User Pool Authorizer, and redeploys the `prod` stage.

Works identically on both Primary and Backup AWS accounts after running
`python3 infra/setup_aws.py`.

Usage:
    python3 backend/orders/deploy.py
"""

import io
from pathlib import Path
import sys
import zipfile
import boto3
from botocore.exceptions import ClientError

REGION = "us-east-1"
RUNTIME = "python3.12"
ORDERS_TABLE = "orders"
ORDERS_GSI = "business_id-creation_date-index"
SNS_TOPIC_NAME = "aws-orders-deleted-topic"
API_NAME = "aws-orders-api"
API_STAGE = "prod"
AUTHORIZER_NAME = "CognitoOrdersAuthorizer"

BASE_DIR = Path(__file__).resolve().parent

LAMBDA_SPECS = [
    {
        "function_name": "orders-create",
        "module": "create_order",
        "handler": "create_order.lambda_handler",
        "route_path": "/orders",
        "http_method": "POST",
        "description": "POST /orders - Create a new order",
    },
    {
        "function_name": "orders-list",
        "module": "list_orders",
        "handler": "list_orders.lambda_handler",
        "route_path": "/orders",
        "http_method": "GET",
        "description": "GET /orders - List orders for authenticated business",
    },
    {
        "function_name": "orders-get",
        "module": "get_order",
        "handler": "get_order.lambda_handler",
        "route_path": "/orders/{order_id}",
        "http_method": "GET",
        "description": "GET /orders/{order_id} - Get single order with ownership check",
    },
    {
        "function_name": "orders-update",
        "module": "update_order",
        "handler": "update_order.lambda_handler",
        "route_path": "/orders/{order_id}",
        "http_method": "PUT",
        "description": "PUT /orders/{order_id} - Update order with ownership check",
    },
    {
        "function_name": "orders-delete",
        "module": "delete_order",
        "handler": "delete_order.lambda_handler",
        "route_path": "/orders/{order_id}",
        "http_method": "DELETE",
        "description": "DELETE /orders/{order_id} - Delete order and trigger SNS fan-out",
    },
]


def build_zip_bytes(module_name):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(BASE_DIR / "common.py", arcname="common.py")
        zf.write(BASE_DIR / f"{module_name}.py", arcname=f"{module_name}.py")
    return buf.getvalue()


def discover_infra():
    sts = boto3.client("sts", region_name=REGION)
    account_id = sts.get_caller_identity()["Account"]

    iam = boto3.client("iam", region_name=REGION)
    lab_role_arn = iam.get_role(RoleName="LabRole")["Role"]["Arn"]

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
    print(f"[OK] API Gateway: {api_id} | Authorizer: {authorizer_id}")
    print(f"[OK] SNS Topic: {sns_topic_arn}")
    return account_id, lab_role_arn, sns_topic_arn, api_id, authorizer_id, resource_by_path


def deploy_lambda(lam, spec, lab_role_arn, env_vars):
    fn_name = spec["function_name"]
    zip_bytes = build_zip_bytes(spec["module"])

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
            Timeout=15,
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
        Timeout=15,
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
            requestParameters=(
                {"method.request.path.order_id": True}
                if "{order_id}" in spec["route_path"]
                else {}
            ),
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

    # Grant API Gateway permission to invoke this Lambda (idempotent)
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


def main():
    try:
        (
            account_id,
            lab_role_arn,
            sns_topic_arn,
            api_id,
            authorizer_id,
            resource_by_path,
        ) = discover_infra()

        lam = boto3.client("lambda", region_name=REGION)
        apigw = boto3.client("apigateway", region_name=REGION)

        env_vars = {
            "ORDERS_TABLE": ORDERS_TABLE,
            "ORDERS_GSI": ORDERS_GSI,
            "SNS_TOPIC_ARN": sns_topic_arn,
        }

        for spec in LAMBDA_SPECS:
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

        apigw.create_deployment(restApiId=api_id, stageName=API_STAGE)
        api_base_url = f"https://{api_id}.execute-api.{REGION}.amazonaws.com/{API_STAGE}"
        print(f"\n[DONE] Deployed Orders CRUD API to {api_base_url}")
    except (ClientError, RuntimeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
