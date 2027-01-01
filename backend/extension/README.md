# Backend: AWS Extension Service (`backend/extension/`)

**Owner:** Member 3

**AWS service:** Amazon Rekognition (`DetectLabels` + `DetectText`).

**What it adds:** In the new order form, the business owner picks a photo of a product. Rekognition returns what it
sees and any text printed on it, and the owner clicks the suggestions to fill in the product description.

| Lambda Name | File | Route |
| --- | --- | --- |
| `orders-extension-analyze-image` | [`analyze_image.py`](analyze_image.py) | `POST /extension` |

- **Auth:** Same Cognito authorizer as every other route. The endpoint never reads or writes orders.
- **Privacy:** The photo is sent to Rekognition as bytes and is not stored.
- **Why Rekognition:** Translate, Polly, Comprehend and Bedrock are denied in this Learner Lab
  (see [`infra/README.md`](../../infra/README.md)).
- **IAM Role:** Uses the existing `LabRole`.

## Deploy (Primary & Backup accounts)

After `infra/setup_aws.py`, with the account's Learner Lab credentials configured:

```bash
python3 backend/extension/deploy.py
```
