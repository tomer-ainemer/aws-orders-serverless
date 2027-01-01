#!/usr/bin/env python3
"""
Idempotent deployment script for Member 3's extension Lambda (Amazon Rekognition).

Reuses the deploy helpers from backend/async/deploy.py, so both parts are wired the same way:
existing `LabRole`, Cognito authorizer, and a redeploy of the `prod` stage.

Run after infra/setup_aws.py, on both the Primary and Backup accounts:
    python3 backend/extension/deploy.py
"""

import importlib.util
from pathlib import Path
import sys
import boto3
from botocore.exceptions import ClientError

BASE_DIR = Path(__file__).resolve().parent

_spec = importlib.util.spec_from_file_location("async_deploy", BASE_DIR.parent / "async" / "deploy.py")
shared = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shared)
shared.BASE_DIR = BASE_DIR  # build the zip from this folder

SPEC = {
    "function_name": "orders-extension-analyze-image",
    "files": ["analyze_image.py"],
    "handler": "analyze_image.lambda_handler",
    "route_path": "/extension",
    "http_method": "POST",
    "timeout": 20,
    "description": "POST /extension - Suggest a product description from a photo (Amazon Rekognition)",
}


def main():
    try:
        account_id, role_arn, _, _, api_id, authorizer_id, resources = shared.discover_infra()
        resource_id = resources.get(SPEC["route_path"])
        if not resource_id:
            raise RuntimeError("API path '/extension' not found. Run 'python3 infra/setup_aws.py' first.")

        lam = boto3.client("lambda", region_name=shared.REGION)
        apigw = boto3.client("apigateway", region_name=shared.REGION)
        fn_arn = shared.deploy_lambda(lam, SPEC, role_arn, {})
        shared.wire_api_method(apigw, lam, account_id, api_id, authorizer_id, resource_id, SPEC, fn_arn)
        apigw.create_deployment(restApiId=api_id, stageName=shared.API_STAGE)
        print(
            f"\n[DONE] POST https://{api_id}.execute-api.{shared.REGION}.amazonaws.com/"
            f"{shared.API_STAGE}/extension"
        )
    except (ClientError, RuntimeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
