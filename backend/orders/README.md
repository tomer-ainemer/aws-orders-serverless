# Backend: Orders CRUD & Auth Enforcement (`backend/orders/`)

**Owner:** Member 1

## Responsibilities
- Implement Lambda handlers for the Orders CRUD endpoints defined in [`docs/api-contract.md`](../../docs/api-contract.md):
  - `POST /orders` — Create an order (`customer_name`, `product_description`, `price`, auto-generated `order_id`, `creation_date`, `last_modified_date`).
  - `GET /orders` — Query the `orders` DynamoDB GSI (`business_id` PK + `creation_date` SK) for the authenticated business.
  - `GET /orders/{order_id}` — Fetch a single order and enforce ownership.
  - `PUT /orders/{order_id}` — Update an order, enforce ownership, and refresh `last_modified_date`.
  - `DELETE /orders/{order_id}` — Enforce ownership, delete from DynamoDB, publish async deletion event for Member 2's fan-out pipeline, and return immediately.

## Security & Constraints
- **IAM Role:** Must use the existing AWS Academy `LabRole` (never create new IAM roles).
- **Auth Claims:** Always extract `business_id` (`sub`) and `business_email` (`email`) from `event["requestContext"]["authorizer"]["claims"]`. Never trust a `business_id` sent in the request body.
- **Ownership Check:** Return `403 Forbidden` if an order exists but its `business_id` does not match the authenticated user; return `404 Not Found` if the order does not exist.
- **Table:** Single DynamoDB table named `orders`.
