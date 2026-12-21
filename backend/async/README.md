# Backend: Async Fan-Out, Notifications, Backups & PDF Reports (`backend/async/`)

**Owner:** Member 2

## Responsibilities
- **Delete Fan-Out Pipeline:** Consumes deletion events published by `DELETE /orders/{order_id}` and executes two workflows in parallel:
  1. **Email Notification:** Sends a deletion alert email to the business if subscribed.
  2. **S3 TXT Backup:** Saves a `.txt` backup file of the deleted order under `backups/<business_id>/<order_id>.txt`.
- **Notification Management Endpoints** (see [`docs/api-contract.md`](../../docs/api-contract.md)):
  - `POST /notifications/subscribe` — Subscribe `business_email` (from Cognito JWT) to deletion alerts filtered by `business_id`.
  - `POST /notifications/unsubscribe` — Unsubscribe `business_email` from deletion alerts.
- **PDF Summary Report Endpoint:**
  - `POST /reports/deleted-orders` — Reads all S3 TXT backups for the authenticated `business_id`, builds a consolidated PDF summary, uploads it to S3 under `reports/<business_id>/` (configured with a **1-year lifecycle rule**), and returns a pre-signed download URL.

## Security & Constraints
- **IAM Role:** Must use the existing AWS Academy `LabRole` (never create new IAM roles).
- **Auth Claims:** Always extract `business_id` and `business_email` from the verified Cognito JWT claims; never allow one business to access another business's backups, subscriptions, or reports.
