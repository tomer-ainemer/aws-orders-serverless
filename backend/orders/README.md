# Backend: Orders CRUD & Auth Enforcement (`backend/orders/`)

**Owner:** Member 1

## Implemented Lambda Functions
All 5 Lambdas share [`common.py`](common.py), attach the existing AWS Academy `LabRole`, enforce Cognito JWT claims (`sub` → `business_id`, `email` → `business_email`), and follow [`docs/api-contract.md`](../../docs/api-contract.md):

| Lambda Name | File | Route | Description |
| --- | --- | --- | --- |
| `orders-create` | [`create_order.py`](create_order.py) | `POST /orders` | Validates payload, creates order scoped to `business_id`, returns `201`. |
| `orders-list` | [`list_orders.py`](list_orders.py) | `GET /orders` | Queries GSI `business_id-creation_date-index` (`?sort=asc\|desc`), handles pagination, returns `200`. |
| `orders-get` | [`get_order.py`](get_order.py) | `GET /orders/{order_id}` | Fetches single order; returns `404` if missing, `403` if owned by another business. |
| `orders-update` | [`update_order.py`](update_order.py) | `PUT /orders/{order_id}` | Validates mutable fields, enforces ownership atomically, refreshes `last_modified_date`. |
| `orders-delete` | [`delete_order.py`](delete_order.py) | `DELETE /orders/{order_id}` | Enforces ownership, deletes from DynamoDB, publishes async event to SNS, returns `200` immediately. |

---

## SNS Delete Event Contract (For Member 2)
When `DELETE /orders/{order_id}` succeeds, `orders-delete` publishes to SNS topic `aws-orders-deleted-topic` with `MessageStructure="json"`:
- **`MessageAttributes`:**
  - `business_id` (`String`): authenticated business's `sub` (used by SNS email subscription filter policies).
  - `event_type` (`String`): `"ORDER_DELETED"`.
- **`email` protocol body:** Human-readable deletion alert text.
- **`default` protocol body (received by Member 2's S3 TXT Backup Lambda):**
  ```json
  {
    "event_type": "ORDER_DELETED",
    "deleted_at": "2026-05-03T11:00:00Z",
    "business_id": "a1b2c3d4-...",
    "business_email": "owner@smallbiz.com",
    "order": {
      "order_id": "ord_...",
      "business_id": "a1b2c3d4-...",
      "customer_name": "Jane Doe",
      "product_description": "Espresso Machine - Model X",
      "price": 249.99,
      "creation_date": "2026-05-01T14:30:00Z",
      "last_modified_date": "2026-05-01T14:30:00Z"
    }
  }
  ```

---

## Deploy & Test (Works on Both Primary & Backup Accounts)

Prerequisite: `python3 infra/setup_aws.py` has been run on the target AWS account.

```bash
# Deploy all 5 Lambdas and wire them to API Gateway
python3 backend/orders/deploy.py

# Run live end-to-end API + multi-tenant ownership tests (cleans up after itself)
python3 backend/orders/test_orders_api.py
```
