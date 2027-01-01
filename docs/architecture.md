# System Architecture — AWS Serverless Orders Management System

## 1. High-Level Architecture

```mermaid
flowchart LR
    User["Business Owner (Browser)"] --> Frontend["Static Web App (HTML/CSS/JS)\nGitHub Pages / Amplify Gen 1"]
    Frontend -->|Sign-in / JWT ID Token| Cognito["Amazon Cognito\nUser Pool"]
    Frontend -->|HTTPS + Bearer ID Token| APIGW["Amazon API Gateway\n(Cognito Authorizer)"]

    APIGW -->|/orders CRUD| OrdersLambda["Orders Lambdas\n(Member 1)"]
    APIGW -->|/notifications/*| NotifyLambda["Notification Lambda\n(Member 2)"]
    APIGW -->|/reports/deleted-orders| ReportLambda["PDF Report Lambda\n(Member 2)"]
    APIGW -->|/extension| ExtLambda["Extension Lambda\n(Member 3)"]

    OrdersLambda --> DDB[("Amazon DynamoDB\nTable: orders")]
    OrdersLambda -->|Async Delete Event| FanOut["Amazon SNS\n(OrderDeleted Topic)"]

    FanOut -->|Parallel Branch 1| EmailSub["Email Notification\n(SNS Email Filter by business_id)"]
    FanOut -->|Parallel Branch 2| BackupLambda["S3 TXT Backup Lambda\n(Member 2)"]

    NotifyLambda --> FanOut
    BackupLambda --> S3[("Amazon S3\nTXT Backups (30-Day Lifecycle)\n& PDF Reports (1-Year Lifecycle)")]
    ReportLambda -->|Read TXT / Write PDF +\nPre-signed URL| S3
    ExtLambda --> ExtAWS["Amazon Rekognition\n(Photo labels and text)"]
```

---

## 2. Core Constraints & Design Decisions

### AWS Academy Learner Lab (`LabRole`)
- Learner Lab accounts restrict IAM role creation.
- **Rule:** Every Lambda function and AWS integration **must** attach the existing `LabRole` ARN rather than creating custom IAM roles.

### Single-Table DynamoDB Design (`orders`)
- **Table Name:** `orders`
- **Primary Key:** `order_id` (String, Partition Key) — supports `O(1)` lookup for `GET`, `PUT`, and `DELETE /orders/{order_id}`.
- **Global Secondary Index (GSI):** `business_id-creation_date-index`
  - Partition Key: `business_id` (String)
  - Sort Key: `creation_date` (String, ISO-8601 UTC timestamp)
  - Enables efficient `GET /orders` queries scoped to a single business and natively sorted by `creation_date`.

### Authentication & Backend Ownership Enforcement
- Amazon Cognito issues an `ID_TOKEN` containing `sub` (used as `business_id`) and `email` (used as `business_email`).
- API Gateway validates the JWT via a Cognito Authorizer before invoking any Lambda.
- Every Lambda reads `business_id` and `business_email` from the validated JWT claims and verifies `item.business_id === business_id` on every single-order operation.

### Asynchronous Delete Fan-Out
- `DELETE /orders/{order_id}` deletes the item from DynamoDB, publishes an `OrderDeleted` event (carrying `business_id`, `business_email`, and the deleted order snapshot) to Amazon SNS, and returns `200 OK` immediately.
- Two subscribers process the event in parallel:
  1. **Email Notification:** SNS delivers a deletion alert email to the subscribed `business_email` (using subscription filter policies on `business_id`).
  2. **S3 TXT Backup Lambda:** Writes a structured `.txt` archive of the deleted order to `s3://<BUCKET>/backups/<business_id>/<order_id>.txt`.

### Deleted Orders PDF Report
- `POST /reports/deleted-orders` lists all `.txt` files under `backups/<business_id>/`, compiles them into a PDF summary, stores the PDF under `reports/<business_id>/deleted-orders-<timestamp>.pdf`, and returns a time-limited pre-signed URL.
- An S3 Lifecycle Rule expires objects under `reports/` after **365 days (1 year)**.

### Dual-Account Deployment (Primary + Backup)
- Identical stacks are provisioned in two separate AWS Academy Learner Lab accounts (`primary` and `backup`).
- `frontend/config.js` stores both environment configurations and switches active traffic via `ACTIVE_ENV`.
