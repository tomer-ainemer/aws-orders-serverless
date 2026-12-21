# Infrastructure Setup (`infra/`)

This directory contains the idempotent bootstrap script ([`setup_aws.py`](setup_aws.py)) and configuration reference for provisioning the serverless foundation across **two separate AWS Academy Learner Lab accounts** (**Primary** and **Backup**).

---

## Critical AWS Academy Learner Lab Rule

> **Do NOT create new IAM Roles.**
> AWS Academy Learner Lab blocks IAM role creation. Every Lambda function, API Gateway integration, and service trigger **must** use the pre-existing `LabRole` (`arn:aws:iam::<ACCOUNT_ID>:role/LabRole`).

---

## Automated Bootstrap (Primary & Backup Accounts)

With your AWS Academy Learner Lab credentials configured in `~/.aws/credentials` (never inside this repo), run:

```bash
python3 infra/setup_aws.py
```

The script is **idempotent** (safe to re-run) and provisions:
1. **Amazon Cognito User Pool** (`aws-orders-users`) with email sign-in + **Public App Client** (`aws-orders-web-client`).
2. **Amazon DynamoDB Table** (`orders`, `PAY_PER_REQUEST`) with PK `order_id` (`S`) and GSI `business_id-creation_date-index` (PK `business_id`, SK `creation_date`).
3. **Amazon S3 Bucket** (`aws-orders-serverless-<ACCOUNT_ID>`) with public access blocked, CORS enabled for pre-signed downloads, and a **365-day lifecycle expiration rule** on `reports/`.
4. **Amazon SNS Topic** (`aws-orders-deleted-topic`) for parallel delete fan-out and email deletion alerts.
5. **Amazon API Gateway REST API** (`aws-orders-api`, stage `prod`) with `CognitoOrdersAuthorizer`, all 6 contract routes, CORS `OPTIONS` preflight methods, and `DEFAULT_4XX` / `DEFAULT_5XX` CORS headers.

Run the exact same script against your **Backup** AWS account and paste its output into the `backup` block of [`frontend/config.js`](../frontend/config.js).

---

## Primary Account Provisioned Resources (`us-east-1`)

| Resource | Value |
| --- | --- |
| **AWS Account ID** | `186903158147` |
| **IAM Role (existing)** | `arn:aws:iam::186903158147:role/LabRole` |
| **Cognito User Pool ID** | `us-east-1_fR8YE7VrS` |
| **Cognito App Client ID** | `4l4lktu5311le8uo1g7qdivt72` |
| **DynamoDB Table** | `orders` (GSI: `business_id-creation_date-index`) |
| **S3 Bucket** | `aws-orders-serverless-186903158147` |
| **SNS Topic ARN** | `arn:aws:sns:us-east-1:186903158147:aws-orders-deleted-topic` |
| **API Gateway ID** | `dzv7c0qa49` (Authorizer ID: `u6zngy`) |
| **API Base URL** | `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod` |

---

## Verified Learner Lab Service Permissions

Tested directly against this AWS Academy Learner Lab account:

- **Allowed:** DynamoDB, S3, SNS, Cognito, API Gateway, Lambda, **Amazon Rekognition**, **Amazon SQS**, **Amazon EventBridge**, **AWS Step Functions**, **AWS Secrets Manager**.
- **Denied (do not use):** **Amazon SES** (use **SNS** for deletion email alerts), **Amazon Translate**, **Amazon Polly**, **Amazon Comprehend**, **Amazon Bedrock**.

---

## Wiring Outputs to the Frontend

[`frontend/config.js`](../frontend/config.js) is already populated for `primary`. Once `infra/setup_aws.py` is run on the backup account, fill in the `backup` block and toggle `ACTIVE_ENV` between `"primary"` and `"backup"` to switch environments instantly.
