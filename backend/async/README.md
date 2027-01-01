# Backend: Async Fan-Out, Notifications, Backups & PDF Reports (`backend/async/`)

**Owner:** Member 2

## Implemented Lambda Functions
All 4 Lambdas share [`common.py`](common.py), attach the existing AWS Academy `LabRole` (never creating new IAM roles), enforce Cognito JWT isolation (`sub` → `business_id`, `email` → `business_email`), and follow [`docs/api-contract.md`](../../docs/api-contract.md) and Assignment PDF Sections 3–6:

| Lambda Name | File(s) | Trigger / Route | Description |
| --- | --- | --- | --- |
| `orders-notify-subscribe` | [`subscribe_notifications.py`](subscribe_notifications.py) | `POST /notifications/subscribe` | Subscribes the business's verified Cognito email to SNS topic `aws-orders-deleted-topic` with `FilterPolicy={"business_id": [<sub_id>]}`. |
| `orders-notify-unsubscribe` | [`unsubscribe_notifications.py`](unsubscribe_notifications.py) | `POST /notifications/unsubscribe` | Unsubscribes the business's email from SNS deletion alerts (`404` if none, `400` if pending confirmation). |
| `orders-backup-txt` | [`backup_deleted_order.py`](backup_deleted_order.py) | SNS topic `aws-orders-deleted-topic` | Runs asynchronously in parallel with email delivery on every `DELETE /orders/{order_id}`; writes `backups/<business_id>/<order_id>.txt` to S3 (30-day lifecycle). |
| `orders-report-pdf` | [`generate_pdf_report.py`](generate_pdf_report.py), [`pdf_builder.py`](pdf_builder.py) | `POST /reports/deleted-orders` | Reads all `.txt` backups under `backups/<business_id>/`, builds a multi-page PDF summary (zero external binaries), uploads to `reports/<business_id>/` (1-year lifecycle), and returns a pre-signed download URL. |

---

## Architecture Highlights
- **Parallel Delete Fan-Out:** `DELETE /orders/{order_id}` publishes once to SNS and returns `200 OK` immediately. SNS delivers the event in parallel to:
  1. Subscribed business owner email (only if subscribed and confirmed, strictly filtered by `business_id`).
  2. `orders-backup-txt` Lambda (always runs even if the business is not subscribed to email alerts).
- **Retention Policies (configured in `infra/setup_aws.py`):**
  - `backups/` → **30 days** (`expire-txt-backups-30-days`)
  - `reports/` → **365 days** (`expire-pdf-reports-1-year`)

---

## Deploy & Test (Works on Both Primary & Backup Accounts)

Prerequisites: `python3 infra/setup_aws.py` and `python3 backend/orders/deploy.py` have been run on the target AWS account.

```bash
# Deploy all 4 Lambdas, wire API Gateway routes, and subscribe orders-backup-txt to SNS
python3 backend/async/deploy.py

# Run live end-to-end tests (auth, subscribe/unsubscribe, async SNS->S3 TXT backup, PDF generation + download)
python3 backend/async/test_async_api.py
```
