# AWS Serverless Orders Management System

A cloud-native, serverless Orders Management System for small businesses built for an AWS Academy Learner Lab final project. Each business authenticates via Amazon Cognito and manages only its own orders, with asynchronous deletion alerts, S3 text backups, on-demand PDF reporting, and an AWS AI/service extension.

---

## Project Constraints

- **AWS Academy Learner Lab:** **Do NOT create new IAM Roles.** All Lambda functions and AWS services must use the existing `LabRole`.
- **Dual Deployment:** Designed to be deployed to **2 separate AWS accounts** (`primary` and `backup`) for redundancy and failover.
- **Database:** Single Amazon DynamoDB table named `orders` (Partition Key: `order_id`; GSI: `business_id` PK + `creation_date` SK).
- **Security:** Every backend endpoint authenticates requests via Amazon Cognito JWT (`Authorization: Bearer <ID_TOKEN>`), extracts `business_id` and `business_email` from the token claims, and strictly enforces record ownership in the backend.
- **Frontend:** Vanilla HTML, CSS, and JavaScript (static hosting via GitHub Pages or AWS Amplify Gen 1).

---

## Team Division (3 Members)

| Member | Directory | Responsibilities |
| --- | --- | --- |
| **Member 1** | `backend/orders/` | Orders CRUD Lambdas (`POST`, `GET`, `PUT`, `DELETE /orders`), DynamoDB `orders` table & GSI queries, Cognito JWT claim extraction and ownership enforcement. |
| **Member 2** | `backend/async/` | Asynchronous delete fan-out, deletion email notifications (`subscribe`/`unsubscribe`), parallel S3 TXT backup of deleted orders, and PDF summary report generation with 1-year S3 lifecycle & pre-signed URLs. |
| **Member 3** | `frontend/` & `backend/extension/` | Vanilla HTML/CSS/JS Web App (Cognito auth, orders dashboard, notifications, PDF report download, extension UI) and the AWS Extension Lambda (`POST /extension`, Amazon Rekognition photo suggestions). |

---

## Repository Structure

```text
aws-orders-serverless/
├── .gitignore
├── README.md
├── docs/
│   ├── api-contract.md      # Full REST API specification (endpoints, schemas, status codes)
│   └── architecture.md      # Serverless architecture, DynamoDB schema, and dual-account design
├── infra/
│   └── README.md            # Provisioning checklist for Primary & Backup AWS accounts (LabRole)
├── backend/
│   ├── orders/              # Member 1: CRUD Lambdas + Auth enforcement
│   ├── async/               # Member 2: Delete fan-out, Email alerts, S3 TXT backup, PDF report
│   └── extension/           # Member 3: AWS Extension (Amazon Rekognition)
└── frontend/                # Member 3: Static Web App (HTML/CSS/JS)
    ├── index.html
    ├── styles.css
    ├── app.js           # UI
    ├── api.js           # Backend calls
    ├── auth.js          # Cognito sign-up / sign-in / sign-out
    └── config.js
```

---

## Local Setup

1. **Clone the repository:**
   ```bash
   git clone <REPO_URL>
   cd aws-orders-serverless
   ```

2. **Run the frontend locally:**
   Because `frontend/app.js` uses ES modules (`import { CONFIG } from "./config.js"`), serve the `frontend/` directory over HTTP rather than opening `index.html` directly via `file://`:
   ```bash
   # Using Python 3
   python3 -m http.server 8080 --directory frontend
   ```
   Then open `http://localhost:8080` in your browser.

3. **Keep AWS credentials out of Git:**
   Never commit `.env`, `credentials`, `aws-credentials*`, `*.pem`, or `*.key` files. These are ignored by `.gitignore`.

---

## Git Workflow

We use `main` as the stable integration branch and dedicated feature branches per team member:

- **Branch naming convention:**
  - Member 1: `feat/member1-orders-crud` (or `feat/orders-*`)
  - Member 2: `feat/member2-async-reports` (or `feat/async-*`)
  - Member 3: `feat/member3-frontend-extension` (or `feat/frontend-*`, `feat/extension-*`)

- **Daily workflow:**
  ```bash
  # Sync main before starting work
  git checkout main
  git pull origin main

  # Create or switch to your feature branch
  git checkout -b feat/member1-orders-crud

  # Commit small, focused changes
  git add <files>
  git commit -m "feat(orders): implement GET /orders GSI query"

  # Push and open a Pull Request into main
  git push -u origin feat/member1-orders-crud
  ```
- Open a Pull Request into `main` when a milestone is ready and have at least one teammate review changes affecting shared files (such as `docs/api-contract.md` or `frontend/config.js`).

---

## Switching Between Primary and Backup AWS Accounts

All environment-specific frontend endpoints and Cognito IDs live in [`frontend/config.js`](frontend/config.js).

1. Fill in the deployed values for both `primary` and `backup` inside `ENVIRONMENTS`:
   - `apiBaseUrl` — API Gateway invoke URL (e.g., `https://<API_ID>.execute-api.us-east-1.amazonaws.com/prod`)
   - `cognitoRegion` — AWS region (default `us-east-1`)
   - `cognitoUserPoolId` — Amazon Cognito User Pool ID
   - `cognitoClientId` — Amazon Cognito App Client ID
2. To fail over between accounts, change a single line at the top of `frontend/config.js`:
   ```javascript
   // Switch ACTIVE_ENV between "primary" and "backup"
   const ACTIVE_ENV = "primary"; // change to "backup" for failover
   ```
3. Redeploy or refresh the static frontend to point immediately to the selected AWS account.

---

## Documentation

- [API Contract](docs/api-contract.md)
- [System Architecture](docs/architecture.md)
- [Infrastructure Setup](infra/README.md)
