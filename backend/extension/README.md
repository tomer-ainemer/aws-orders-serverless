# Backend: AWS Extension Service (`backend/extension/`)

**Owner:** Member 3

## Responsibilities
- Implement the `POST /extension` Lambda endpoint defined in [`docs/api-contract.md`](../../docs/api-contract.md).
- Integrate an additional managed AWS service permitted in this AWS Academy Learner Lab account:
  - **Verified Allowed:** **Amazon Rekognition** (e.g., analyze an uploaded product/receipt image with `DetectLabels` or `DetectText` to auto-fill order descriptions), **AWS Step Functions**, **Amazon EventBridge**, **Amazon SQS**.
  - **Verified Denied in this Learner Lab:** Amazon Translate, Amazon Polly, Amazon Comprehend, Amazon Bedrock.
- Validate the request payload and verify order ownership against the DynamoDB `orders` table whenever an `order_id` is referenced.

## Security & Constraints
- **IAM Role:** Must use the existing AWS Academy `LabRole` (never create new IAM roles).
- **Auth Claims:** Extract `business_id` and `business_email` from the authenticated Cognito JWT token and enforce ownership in the backend.
