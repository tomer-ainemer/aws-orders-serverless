# Infrastructure Setup (`infra/`)

This directory holds infrastructure documentation, configuration templates, and deployment helpers for provisioning the serverless backend across **two separate AWS Academy Learner Lab accounts** (**Primary** and **Backup**).

---

## Critical AWS Academy Learner Lab Rule

> **Do NOT create new IAM Roles.**
> AWS Academy Learner Lab blocks IAM role creation. Every Lambda function, API Gateway integration, and service trigger **must** use the pre-existing `LabRole` (`arn:aws:iam::<ACCOUNT_ID>:role/LabRole`).

---

## Resources to Provision in Both Accounts (Primary & Backup)

Provision the following resources identically in both AWS accounts (default region: `us-east-1`):

1. **Amazon Cognito**
   - User Pool with email sign-in (`email` attribute required).
   - Public App Client (no client secret) with `ALLOW_USER_PASSWORD_AUTH` / `ALLOW_USER_SRP_AUTH` enabled for the Vanilla JS frontend.
2. **Amazon DynamoDB**
   - Table name: `orders`
   - Partition Key: `order_id` (`String`)
   - Global Secondary Index: `business_id-creation_date-index`
     - Partition Key: `business_id` (`String`)
     - Sort Key: `creation_date` (`String`)
3. **Amazon S3**
   - Bucket for deleted order TXT backups (`backups/<business_id>/`) and generated PDF reports (`reports/<business_id>/`).
   - Lifecycle rule on prefix `reports/` to expire objects after **365 days (1 year)**.
   - CORS configuration allowing `GET` for pre-signed PDF downloads if fetched directly from the browser.
4. **Amazon SNS**
   - Topic for order deletion fan-out (e.g., `orders-deleted-topic`).
   - Subscribers:
     - `backend/async/` S3 TXT backup Lambda.
     - Per-business email subscriptions created dynamically via `POST /notifications/subscribe` with filter policy `{"business_id": ["<BUSINESS_ID>"]}`.
5. **AWS Lambda Functions** (all attached to `LabRole`)
   - Orders CRUD functions (`backend/orders/`)
   - Notification subscribe/unsubscribe, S3 TXT backup, and PDF report functions (`backend/async/`)
   - AWS Extension function (`backend/extension/`)
6. **Amazon API Gateway (REST API)**
   - Stage name: `prod`
   - Cognito User Pool Authorizer attached to all routes.
   - CORS enabled for the frontend origin (GitHub Pages / AWS Amplify Gen 1 and `http://localhost:8080`).

---

## Wiring Outputs to the Frontend

After deploying to each AWS account, copy the outputs into `frontend/config.js`:
- `apiBaseUrl` → API Gateway `prod` invoke URL
- `cognitoRegion` → `us-east-1`
- `cognitoUserPoolId` → Cognito User Pool ID
- `cognitoClientId` → Cognito App Client ID

Set `ACTIVE_ENV` to `"primary"` or `"backup"` in `frontend/config.js` to switch environments instantly.
