# Backend: AWS Extension Service (`backend/extension/`)

**Owner:** Member 3

## Responsibilities
- Implement the `POST /extension` Lambda endpoint defined in [`docs/api-contract.md`](../../docs/api-contract.md).
- Integrate an additional managed AWS service (for example, **Amazon Translate** for translating order descriptions or **Amazon Polly** for text-to-speech order summaries).
- Validate the request payload and verify order ownership against the DynamoDB `orders` table whenever an `order_id` is referenced.

## Security & Constraints
- **IAM Role:** Must use the existing AWS Academy `LabRole` (never create new IAM roles). Verify that the chosen AWS service is permitted under `LabRole` in AWS Academy Learner Lab before finalizing the design.
- **Auth Claims:** Extract `business_id` and `business_email` from the authenticated Cognito JWT token and enforce ownership in the backend.
