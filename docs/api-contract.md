# API Contract — AWS Serverless Orders Management System

This document defines the REST API contract between the static Vanilla JS frontend (`frontend/`) and the AWS API Gateway + Lambda backend (`backend/`).

---

## 1. General Conventions

### Base URL
Configured in `frontend/config.js` via `CONFIG.apiBaseUrl`:
```text
https://<API_ID>.execute-api.us-east-1.amazonaws.com/prod
```

### Authentication & Ownership
- **All endpoints require authentication** via an Amazon Cognito User Pool JWT ID Token passed in the `Authorization` header:
  ```http
  Authorization: Bearer <ID_TOKEN>
  Content-Type: application/json
  ```
- Every backend Lambda extracts `business_id` (e.g., Cognito `sub` claim) and `business_email` (Cognito `email` claim) directly from the verified JWT claims (`requestContext.authorizer.claims`).
- **Ownership Enforcement:** The client **never** supplies `business_id` as a trusted field. For single-order operations (`GET`, `PUT`, `DELETE /orders/{order_id}`), the backend verifies `order.business_id === jwt.business_id` and returns `403 Forbidden` if another business owns the order.

### Standard Data Model (`Order`)
```json
{
  "order_id": "ord_01J9X4K8M2P5Q7R9S1T3V5W7",
  "business_id": "a1b2c3d4-5678-90ab-cdef-1234567890ab",
  "business_email": "owner@smallbiz.com",
  "customer_name": "Jane Doe",
  "product_description": "Espresso Machine - Model X",
  "price": 249.99,
  "creation_date": "2026-05-01T14:30:00Z",
  "last_modified_date": "2026-05-01T14:30:00Z"
}
```

### Standard Error Response
All `4xx` and `5xx` responses follow a consistent JSON shape:
```json
{
  "error": "Forbidden",
  "message": "You do not have permission to access this order."
}
```

### Status Codes Used
| Code | Meaning |
| --- | --- |
| `200` | OK — Request succeeded |
| `201` | Created — New resource created |
| `400` | Bad Request — Missing/invalid input payload or parameters |
| `401` | Unauthorized — Missing, expired, or invalid Cognito ID token |
| `403` | Forbidden — Authenticated business does not own the requested resource |
| `404` | Not Found — Resource does not exist |

---

## 2. Endpoints

### 1. Create a New Order
- **Method & Path:** `POST /orders`
- **Owner:** Member 1 (`backend/orders/`)
- **Description:** Creates a new order scoped to the authenticated `business_id`. Generates `order_id`, `creation_date`, and `last_modified_date` (ISO-8601 UTC) on the backend.
- **Headers:**
  ```http
  Authorization: Bearer <ID_TOKEN>
  Content-Type: application/json
  ```
- **Request Body:**
  ```json
  {
    "customer_name": "Jane Doe",
    "product_description": "Espresso Machine - Model X",
    "price": 249.99
  }
  ```
  - `customer_name` (`string`, required, non-empty)
  - `product_description` (`string`, required, non-empty)
  - `price` (`number`, required, `>= 0`)
- **Responses:**
  - `201 Created`:
    ```json
    {
      "order": {
        "order_id": "ord_01J9X4K8M2P5Q7R9S1T3V5W7",
        "business_id": "a1b2c3d4-5678-90ab-cdef-1234567890ab",
        "business_email": "owner@smallbiz.com",
        "customer_name": "Jane Doe",
        "product_description": "Espresso Machine - Model X",
        "price": 249.99,
        "creation_date": "2026-05-01T14:30:00Z",
        "last_modified_date": "2026-05-01T14:30:00Z"
      }
    }
    ```
  - `400 Bad Request`:
    ```json
    {
      "error": "BadRequest",
      "message": "Fields 'customer_name', 'product_description', and numeric 'price' (>= 0) are required."
    }
    ```
  - `401 Unauthorized`:
    ```json
    {
      "error": "Unauthorized",
      "message": "Invalid or missing authentication token."
    }
    ```

---

### 2. List All Orders for Authenticated Business
- **Method & Path:** `GET /orders`
- **Owner:** Member 1 (`backend/orders/`)
- **Description:** Queries the DynamoDB GSI (`business_id` PK + `creation_date` SK) to return all orders belonging to the authenticated business, sorted by `creation_date`.
- **Headers:**
  ```http
  Authorization: Bearer <ID_TOKEN>
  ```
- **Optional Query Parameters:**
  - `sort` (`asc` | `desc`, default: `desc`) — Sort direction by `creation_date`.
- **Responses:**
  - `200 OK`:
    ```json
    {
      "orders": [
        {
          "order_id": "ord_01J9X4K8M2P5Q7R9S1T3V5W7",
          "business_id": "a1b2c3d4-5678-90ab-cdef-1234567890ab",
          "business_email": "owner@smallbiz.com",
          "customer_name": "Jane Doe",
          "product_description": "Espresso Machine - Model X",
          "price": 249.99,
          "creation_date": "2026-05-01T14:30:00Z",
          "last_modified_date": "2026-05-01T14:30:00Z"
        }
      ],
      "count": 1
    }
    ```
  - `400 Bad Request` (invalid `sort` query param):
    ```json
    {
      "error": "BadRequest",
      "message": "Query parameter 'sort' must be 'asc' or 'desc'."
    }
    ```
  - `401 Unauthorized`:
    ```json
    {
      "error": "Unauthorized",
      "message": "Invalid or missing authentication token."
    }
    ```

---

### 3. Get a Single Order
- **Method & Path:** `GET /orders/{order_id}`
- **Owner:** Member 1 (`backend/orders/`)
- **Description:** Retrieves a single order by `order_id` after verifying that `order.business_id` matches the authenticated business.
- **Headers:**
  ```http
  Authorization: Bearer <ID_TOKEN>
  ```
- **Path Parameters:**
  - `order_id` (`string`, required)
- **Responses:**
  - `200 OK`:
    ```json
    {
      "order": {
        "order_id": "ord_01J9X4K8M2P5Q7R9S1T3V5W7",
        "business_id": "a1b2c3d4-5678-90ab-cdef-1234567890ab",
        "business_email": "owner@smallbiz.com",
        "customer_name": "Jane Doe",
        "product_description": "Espresso Machine - Model X",
        "price": 249.99,
        "creation_date": "2026-05-01T14:30:00Z",
        "last_modified_date": "2026-05-01T14:30:00Z"
      }
    }
    ```
  - `401 Unauthorized`:
    ```json
    {
      "error": "Unauthorized",
      "message": "Invalid or missing authentication token."
    }
    ```
  - `403 Forbidden`:
    ```json
    {
      "error": "Forbidden",
      "message": "You do not have permission to view this order."
    }
    ```
  - `404 Not Found`:
    ```json
    {
      "error": "NotFound",
      "message": "Order 'ord_01J9X4K8M2P5Q7R9S1T3V5W7' was not found."
    }
    ```

---

### 4. Update an Order
- **Method & Path:** `PUT /orders/{order_id}`
- **Owner:** Member 1 (`backend/orders/`)
- **Description:** Updates mutable order fields (`customer_name`, `product_description`, `price`) after verifying ownership, and refreshes `last_modified_date` to the current UTC timestamp. `order_id`, `business_id`, and `creation_date` are immutable.
- **Headers:**
  ```http
  Authorization: Bearer <ID_TOKEN>
  Content-Type: application/json
  ```
- **Path Parameters:**
  - `order_id` (`string`, required)
- **Request Body:**
  ```json
  {
    "customer_name": "Jane Doe",
    "product_description": "Espresso Machine - Model X Pro",
    "price": 279.99
  }
  ```
  - At least one of `customer_name`, `product_description`, or `price` must be provided and valid.
- **Responses:**
  - `200 OK`:
    ```json
    {
      "order": {
        "order_id": "ord_01J9X4K8M2P5Q7R9S1T3V5W7",
        "business_id": "a1b2c3d4-5678-90ab-cdef-1234567890ab",
        "business_email": "owner@smallbiz.com",
        "customer_name": "Jane Doe",
        "product_description": "Espresso Machine - Model X Pro",
        "price": 279.99,
        "creation_date": "2026-05-01T14:30:00Z",
        "last_modified_date": "2026-05-02T09:15:00Z"
      }
    }
    ```
  - `400 Bad Request`:
    ```json
    {
      "error": "BadRequest",
      "message": "Invalid update payload. Provide valid 'customer_name', 'product_description', or numeric 'price' (>= 0)."
    }
    ```
  - `401 Unauthorized`:
    ```json
    {
      "error": "Unauthorized",
      "message": "Invalid or missing authentication token."
    }
    ```
  - `403 Forbidden`:
    ```json
    {
      "error": "Forbidden",
      "message": "You do not have permission to update this order."
    }
    ```
  - `404 Not Found`:
    ```json
    {
      "error": "NotFound",
      "message": "Order 'ord_01J9X4K8M2P5Q7R9S1T3V5W7' was not found."
    }
    ```

---

### 5. Delete an Order (Async Fan-Out)
- **Method & Path:** `DELETE /orders/{order_id}`
- **Owner:** Member 1 (`backend/orders/`) + Member 2 (`backend/async/`)
- **Description:** Verifies ownership, deletes the order from DynamoDB, triggers an asynchronous parallel fan-out (email deletion notification + S3 TXT backup), and returns immediately without waiting for downstream tasks to complete.
- **Headers:**
  ```http
  Authorization: Bearer <ID_TOKEN>
  ```
- **Path Parameters:**
  - `order_id` (`string`, required)
- **Responses:**
  - `200 OK`:
    ```json
    {
      "message": "Order deleted. Notification and backup are being processed asynchronously.",
      "order_id": "ord_01J9X4K8M2P5Q7R9S1T3V5W7",
      "deleted_at": "2026-05-03T11:00:00Z"
    }
    ```
  - `401 Unauthorized`:
    ```json
    {
      "error": "Unauthorized",
      "message": "Invalid or missing authentication token."
    }
    ```
  - `403 Forbidden`:
    ```json
    {
      "error": "Forbidden",
      "message": "You do not have permission to delete this order."
    }
    ```
  - `404 Not Found`:
    ```json
    {
      "error": "NotFound",
      "message": "Order 'ord_01J9X4K8M2P5Q7R9S1T3V5W7' was not found."
    }
    ```

---

### 6. Subscribe to Deletion Email Alerts
- **Method & Path:** `POST /notifications/subscribe`
- **Owner:** Member 2 (`backend/async/`)
- **Description:** Subscribes the authenticated business's `business_email` (extracted from the Cognito JWT) to order deletion email alerts (e.g., via Amazon SNS topic subscription filtered by `business_id`).
- **Headers:**
  ```http
  Authorization: Bearer <ID_TOKEN>
  Content-Type: application/json
  ```
- **Request Body:** Optional / empty `{}` (email is always taken from the verified JWT token).
  ```json
  {}
  ```
- **Responses:**
  - `200 OK`:
    ```json
    {
      "message": "Subscription initiated. Please confirm the verification email sent to your inbox.",
      "business_email": "owner@smallbiz.com",
      "status": "pending_confirmation"
    }
    ```
  - `400 Bad Request`:
    ```json
    {
      "error": "BadRequest",
      "message": "Authenticated token does not contain a valid business_email claim."
    }
    ```
  - `401 Unauthorized`:
    ```json
    {
      "error": "Unauthorized",
      "message": "Invalid or missing authentication token."
    }
    ```

---

### 7. Unsubscribe from Deletion Email Alerts
- **Method & Path:** `POST /notifications/unsubscribe`
- **Owner:** Member 2 (`backend/async/`)
- **Description:** Unsubscribes the authenticated business's `business_email` from order deletion email alerts.
- **Headers:**
  ```http
  Authorization: Bearer <ID_TOKEN>
  Content-Type: application/json
  ```
- **Request Body:** Optional / empty `{}`
  ```json
  {}
  ```
- **Responses:**
  - `200 OK`:
    ```json
    {
      "message": "Successfully unsubscribed from order deletion alerts.",
      "business_email": "owner@smallbiz.com",
      "status": "unsubscribed"
    }
    ```
  - `400 Bad Request`:
    ```json
    {
      "error": "BadRequest",
      "message": "Subscription is pending confirmation and cannot be unsubscribed yet."
    }
    ```
  - `401 Unauthorized`:
    ```json
    {
      "error": "Unauthorized",
      "message": "Invalid or missing authentication token."
    }
    ```
  - `404 Not Found`:
    ```json
    {
      "error": "NotFound",
      "message": "No active notification subscription found for this business."
    }
    ```

---

### 8. Generate Deleted Orders PDF Report
- **Method & Path:** `POST /reports/deleted-orders`
- **Owner:** Member 2 (`backend/async/`)
- **Description:** Reads all S3 TXT backups stored under the authenticated business's prefix, generates a consolidated PDF summary report, saves the PDF to S3 (with a **1-year S3 lifecycle expiration rule**), and returns a short-lived pre-signed download URL.
- **Headers:**
  ```http
  Authorization: Bearer <ID_TOKEN>
  Content-Type: application/json
  ```
- **Request Body:** Optional / empty `{}`
  ```json
  {}
  ```
- **Responses:**
  - `201 Created`:
    ```json
    {
      "message": "Deleted orders PDF report generated successfully.",
      "report_key": "reports/a1b2c3d4-5678-90ab-cdef-1234567890ab/deleted-orders-2026-05-03T11-05-00Z.pdf",
      "deleted_orders_count": 4,
      "download_url": "https://<REPORTS_BUCKET>.s3.amazonaws.com/reports/...?...X-Amz-Signature=...",
      "expires_in_seconds": 3600
    }
    ```
  - `401 Unauthorized`:
    ```json
    {
      "error": "Unauthorized",
      "message": "Invalid or missing authentication token."
    }
    ```
  - `404 Not Found` (no deleted order backups exist for this business):
    ```json
    {
      "error": "NotFound",
      "message": "No deleted order TXT backups found for this business."
    }
    ```

---

### 9. AWS Extension Service (Placeholder)
- **Method & Path:** `POST /extension`
- **Owner:** Member 3 (`backend/extension/`)
- **Description:** Placeholder endpoint for the team's chosen AWS value-add extension (for example, translating order descriptions with **Amazon Translate** or generating spoken order summaries with **Amazon Polly**). Requires Cognito authentication and enforces ownership if an `order_id` is supplied.
- **Headers:**
  ```http
  Authorization: Bearer <ID_TOKEN>
  Content-Type: application/json
  ```
- **Request Body (Example — Amazon Translate):**
  ```json
  {
    "order_id": "ord_01J9X4K8M2P5Q7R9S1T3V5W7",
    "action": "translate",
    "target_language": "es"
  }
  ```
- **Responses:**
  - `200 OK`:
    ```json
    {
      "order_id": "ord_01J9X4K8M2P5Q7R9S1T3V5W7",
      "action": "translate",
      "result": {
        "source_language": "en",
        "target_language": "es",
        "translated_description": "Máquina de espresso - Modelo X"
      }
    }
    ```
  - `400 Bad Request`:
    ```json
    {
      "error": "BadRequest",
      "message": "Fields 'order_id' and 'action' are required."
    }
    ```
  - `401 Unauthorized`:
    ```json
    {
      "error": "Unauthorized",
      "message": "Invalid or missing authentication token."
    }
    ```
  - `403 Forbidden`:
    ```json
    {
      "error": "Forbidden",
      "message": "You do not have permission to access this order."
    }
    ```
  - `404 Not Found`:
    ```json
    {
      "error": "NotFound",
      "message": "Order 'ord_01J9X4K8M2P5Q7R9S1T3V5W7' was not found."
    }
    ```
