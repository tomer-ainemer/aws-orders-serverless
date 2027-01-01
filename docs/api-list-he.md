# 3. רשימת APIs — מערכת Serverless לניהול הזמנות לעסקים קטנים

מסמך זה מרכז את כל ממשקי ה-REST API שמומשו במערכת באמצעות **Amazon API Gateway**, **AWS Lambda** ו-**Amazon Cognito**, כולל כל הפרטים הדרושים להרצה ובדיקה ישירה של ה-APIs בזמן ההגנה.

---

## 3.1 פרטים כלליים והרצת ה-API בזמן ההגנה

| שדה | ערך |
| --- | --- |
| **Base URL (סביבת Primary פעילה)** | `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod` |
| **AWS Region** | `us-east-1` |
| **סוג אימות** | Amazon Cognito User Pool Authorizer (`CognitoOrdersAuthorizer`) |
| **Cognito User Pool ID** | `us-east-1_fR8YE7VrS` |
| **Cognito App Client ID** | `4l4lktu5311le8uo1g7qdivt72` (Public Client ללא Secret) |
| **כותרת חובה בכל בקשה** | `Authorization: Bearer <ID_TOKEN>` |
| **כותרת גוף בקשה (ב-POST / PUT)** | `Content-Type: application/json` |

### עקרונות אבטחה והפרדת נתונים (Backend Enforcement)
- **כל נקודות הקצה דורשות אימות:** בקשה ללא טוקן תקף נחסמת ב-API Gateway ומחזירה `401 Unauthorized`.
- **זיהוי עסק אוטומטי מהטוקן:** כל פונקציית Lambda מחלצת את `business_id` (מתוך ה-claim `sub`) ואת `business_email` (מתוך ה-claim `email`) ישירות מה-JWT המאומת (`requestContext.authorizer.claims`). הלקוח אינו מספק `business_id` בגוף הבקשה.
- **בדיקת בעלות ב-Backend:** בכל פנייה להזמנה לפי `order_id` (`GET` / `PUT` / `DELETE`), השרת מוודא ש-`order.business_id == jwt.sub`. ניסיון גישה להזמנה של עסק אחר מחזיר `403 Forbidden`, והזמנה שאינה קיימת מחזירה `404 Not Found`.

### הפקת `ID_TOKEN` לבדיקה ישירה (Postman / curl) בזמן ההגנה
ניתן להעתיק את ה-`IdToken` ישירות לאחר התחברות באפליקציית ה-Web, או לבצע התחברות ישירה מול Amazon Cognito באמצעות בקשת `POST` לכתובת `https://cognito-idp.us-east-1.amazonaws.com/`:

**דוגמת בקשה להתחברות (`InitiateAuth`):**
```bash
curl -X POST "https://cognito-idp.us-east-1.amazonaws.com/" \
  -H "Content-Type: application/x-amz-json-1.1" \
  -H "X-Amz-Target: AWSCognitoIdentityProviderService.InitiateAuth" \
  -d '{
    "AuthFlow": "USER_PASSWORD_AUTH",
    "ClientId": "4l4lktu5311le8uo1g7qdivt72",
    "AuthParameters": {
      "USERNAME": "owner@smallbiz.com",
      "PASSWORD": "YourPassword123"
    }
  }'
```

**תשובה צפויה (חלק רלוונטי):**
```json
{
  "AuthenticationResult": {
    "IdToken": "eyJraWQiOi...",
    "AccessToken": "eyJraWQiOi...",
    "RefreshToken": "eyJjdHkiOi...",
    "ExpiresIn": 3600,
    "TokenType": "Bearer"
  }
}
```
את ערך השדה `AuthenticationResult.IdToken` יש להציב במקום `<ID_TOKEN>` בכותרת `Authorization: Bearer <ID_TOKEN>` בכל הבקשות שלהלן.

---

## 3.2 טבלה מרכזת של כל ממשקי ה-API

| # | שיטת HTTP | נתיב (Path) | מטרה | קוד תגובה תקין |
| --- | --- | --- | --- | --- |
| 1 | `POST` | `/orders` | יצירת הזמנה חדשה עבור העסק המחובר | `201 Created` |
| 2 | `GET` | `/orders` | שליפת כל ההזמנות של העסק המחובר, ממוינות לפי תאריך יצירה | `200 OK` |
| 3 | `GET` | `/orders/{order_id}` | שליפת הזמנה בודדת לפי `order_id` עם אימות בעלות | `200 OK` |
| 4 | `PUT` | `/orders/{order_id}` | עדכון פרטי הזמנה קיימת ועדכון `last_modified_date` | `200 OK` |
| 5 | `DELETE` | `/orders/{order_id}` | מחיקת הזמנה והפעלה אסינכרונית מקבילית של התראה בדוא"ל + גיבוי TXT ב-S3 | `200 OK` |
| 6 | `POST` | `/notifications/subscribe` | הרשמת בעל העסק לקבלת התראות דוא"ל בעת מחיקת הזמנה (SNS) | `200 OK` |
| 7 | `POST` | `/notifications/unsubscribe` | ביטול הרשמה של בעל העסק מהתראות מחיקת הזמנה (SNS) | `200 OK` |
| 8 | `POST` | `/reports/deleted-orders` | יצירת דוח PDF של ההזמנות שנמחקו מגיבויי S3 והחזרת קישור הורדה זמני | `201 Created` |
| 9 | `POST` | `/extension` | הרחבת AWS — ניתוח תמונת מוצר/קבלה באמצעות Amazon Rekognition *(לעדכון סופי לאחר מיזוג Member 3)* | `200 OK` |

---

## 3.3 פירוט מלא של ממשקי ה-API

### 1. יצירת הזמנה חדשה
- **מטרה:** יצירת הזמנה חדשה בטבלת DynamoDB (`orders`) המשויכת אוטומטית ל-`business_id` ול-`business_email` של המשתמש המחובר. השרת מייצר באופן אוטומטי `order_id` ייחודי ואת חותמות הזמן `creation_date` ו-`last_modified_date` (בפורמט ISO-8601 UTC).
- **שיטת HTTP:** `POST`
- **כתובת מלאה:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders`
- **כותרות נדרשות:**
  - `Authorization: Bearer <ID_TOKEN>`
  - `Content-Type: application/json`
- **פרמטרים בכתובת:** אין.
- **גוף הבקשה (Request Body):**
  - `customer_name` (`string`, חובה, לא ריק)
  - `product_description` (`string`, חובה, לא ריק)
  - `price` (`number`, חובה, `>= 0`)

```json
{
  "customer_name": "Jane Doe",
  "product_description": "Espresso Machine - Model X",
  "price": 249.99
}
```

- **דוגמת הרצה (`curl`):**
```bash
curl -X POST "https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders" \
  -H "Authorization: Bearer <ID_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "customer_name": "Jane Doe",
    "product_description": "Espresso Machine - Model X",
    "price": 249.99
  }'
```

- **תשובה צפויה (`201 Created`):**
```json
{
  "order": {
    "order_id": "ord_28f019827e8b4e5b9363",
    "business_id": "a1b2c3d4-5678-90ab-cdef-1234567890ab",
    "business_email": "owner@smallbiz.com",
    "customer_name": "Jane Doe",
    "product_description": "Espresso Machine - Model X",
    "price": 249.99,
    "creation_date": "2027-01-01T12:19:30Z",
    "last_modified_date": "2027-01-01T12:19:30Z"
  }
}
```

- **קודי שגיאה אפשריים:**
  - `400 Bad Request` — חסר אחד משדות החובה או `price` שלילי/לא מספרי.
  - `401 Unauthorized` — טוקן אימות חסר או לא תקף.

---

### 2. שליפת כל ההזמנות של העסק המחובר
- **מטרה:** שליפה יעילה של כל ההזמנות השייכות לעסק של המשתמש המחובר באמצעות **Global Secondary Index (GSI)** בשם `business_id-creation_date-index` (מפתח חלוקה `business_id`, מפתח מיון `creation_date`), ממוינות לפי תאריך יצירה.
- **שיטת HTTP:** `GET`
- **כתובת מלאה:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders?sort=desc`
- **כותרות נדרשות:**
  - `Authorization: Bearer <ID_TOKEN>`
- **פרמטרים בכתובת (Query Parameters):**
  - `sort` (אופציונלי, ערכים מותרים: `desc` או `asc`, ברירת מחדל: `desc` — מהחדשה לישנה).
- **גוף הבקשה:** אין.

- **דוגמת הרצה (`curl`):**
```bash
curl -X GET "https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders?sort=desc" \
  -H "Authorization: Bearer <ID_TOKEN>"
```

- **תשובה צפויה (`200 OK`):**
```json
{
  "orders": [
    {
      "order_id": "ord_28f019827e8b4e5b9363",
      "business_id": "a1b2c3d4-5678-90ab-cdef-1234567890ab",
      "business_email": "owner@smallbiz.com",
      "customer_name": "Jane Doe",
      "product_description": "Espresso Machine - Model X",
      "price": 249.99,
      "creation_date": "2027-01-01T12:19:30Z",
      "last_modified_date": "2027-01-01T12:19:30Z"
    }
  ],
  "count": 1
}
```

- **קודי שגיאה אפשריים:**
  - `400 Bad Request` — ערך `sort` שאינו `asc` או `desc`.
  - `401 Unauthorized` — טוקן אימות חסר או לא תקף.

---

### 3. שליפת הזמנה בודדת לפי `order_id`
- **מטרה:** שליפת הזמנה מסוימת באמצעות `order_id` בלבד (ב-O(1) לפי Partition Key בטבלת `orders`), תוך אימות ב-Backend כי ההזמנה שייכת לעסק של המשתמש המחובר.
- **שיטת HTTP:** `GET`
- **כתובת מלאה:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders/{order_id}`
- **דוגמת כתובת עם פרמטר:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders/ord_28f019827e8b4e5b9363`
- **כותרות נדרשות:**
  - `Authorization: Bearer <ID_TOKEN>`
- **פרמטרים בכתובת (Path Parameters):**
  - `order_id` (`string`, חובה) — מזהה ההזמנה.
- **גוף הבקשה:** אין.

- **דוגמת הרצה (`curl`):**
```bash
curl -X GET "https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders/ord_28f019827e8b4e5b9363" \
  -H "Authorization: Bearer <ID_TOKEN>"
```

- **תשובה צפויה (`200 OK`):**
```json
{
  "order": {
    "order_id": "ord_28f019827e8b4e5b9363",
    "business_id": "a1b2c3d4-5678-90ab-cdef-1234567890ab",
    "business_email": "owner@smallbiz.com",
    "customer_name": "Jane Doe",
    "product_description": "Espresso Machine - Model X",
    "price": 249.99,
    "creation_date": "2027-01-01T12:19:30Z",
    "last_modified_date": "2027-01-01T12:19:30Z"
  }
}
```

- **קודי שגיאה אפשריים:**
  - `401 Unauthorized` — טוקן אימות חסר או לא תקף.
  - `403 Forbidden` — ההזמנה שייכת לעסק אחר (`"You do not have permission to view this order."`).
  - `404 Not Found` — לא קיימת הזמנה עם ה-`order_id` שסופק.

---

### 4. עדכון פרטי הזמנה
- **מטרה:** עדכון שדות הניתנים לשינוי בהזמנה (`customer_name`, `product_description`, `price`) לפי `order_id`, לאחר אימות בעלות ב-Backend ושימוש ב-DynamoDB `ConditionExpression`. השרת מעדכן אוטומטית את `last_modified_date` ושומר על `order_id`, `business_id`, `business_email` ו-`creation_date` ללא שינוי.
- **שיטת HTTP:** `PUT`
- **כתובת מלאה:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders/{order_id}`
- **דוגמת כתובת עם פרמטר:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders/ord_28f019827e8b4e5b9363`
- **כותרות נדרשות:**
  - `Authorization: Bearer <ID_TOKEN>`
  - `Content-Type: application/json`
- **פרמטרים בכתובת (Path Parameters):**
  - `order_id` (`string`, חובה) — מזהה ההזמנה לעדכון.
- **גוף הבקשה (Request Body):** יש לספק לפחות שדה תקין אחד מבין `customer_name`, `product_description` או `price` (`>= 0`).

```json
{
  "customer_name": "Jane Doe",
  "product_description": "Espresso Machine - Model X Pro",
  "price": 279.99
}
```

- **דוגמת הרצה (`curl`):**
```bash
curl -X PUT "https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders/ord_28f019827e8b4e5b9363" \
  -H "Authorization: Bearer <ID_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "customer_name": "Jane Doe",
    "product_description": "Espresso Machine - Model X Pro",
    "price": 279.99
  }'
```

- **תשובה צפויה (`200 OK`):**
```json
{
  "order": {
    "order_id": "ord_28f019827e8b4e5b9363",
    "business_id": "a1b2c3d4-5678-90ab-cdef-1234567890ab",
    "business_email": "owner@smallbiz.com",
    "customer_name": "Jane Doe",
    "product_description": "Espresso Machine - Model X Pro",
    "price": 279.99,
    "creation_date": "2027-01-01T12:19:30Z",
    "last_modified_date": "2027-01-01T12:25:10Z"
  }
}
```

- **קודי שגיאה אפשריים:**
  - `400 Bad Request` — גוף בקשה ריק או שדה לא תקין.
  - `401 Unauthorized` — טוקן אימות חסר או לא תקף.
  - `403 Forbidden` — ההזמנה שייכת לעסק אחר (`"You do not have permission to update this order."`).
  - `404 Not Found` — ההזמנה לא נמצאה.

---

### 5. מחיקת הזמנה (והפעלת Fan-Out אסינכרוני)
- **מטרה:** אימות בעלות, מחיקת ההזמנה מטבלת `orders` ב-DynamoDB, ופרסום אירוע `ORDER_DELETED` ל-**Amazon SNS** (`aws-orders-deleted-topic`). ה-API מחזיר תשובה מיידית למשתמש מבלי להמתין לשני התהליכים האסינכרוניים המקביליים:
  1. שליחת התראת דוא"ל לבעל העסק (רק אם רשום ומאושר להתראות, מסונן לפי `business_id`).
  2. הפעלת פונקציית ה-Lambda `orders-backup-txt` לשמירת קובץ גיבוי TXT ב-S3 בנתיב `backups/<business_id>/<order_id>.txt` (עם מדיניות Lifecycle למחיקה אוטומטית לאחר **30 יום**), המתבצע תמיד גם אם המשתמש אינו רשום להתראות.
- **שיטת HTTP:** `DELETE`
- **כתובת מלאה:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders/{order_id}`
- **דוגמת כתובת עם פרמטר:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders/ord_28f019827e8b4e5b9363`
- **כותרות נדרשות:**
  - `Authorization: Bearer <ID_TOKEN>`
- **פרמטרים בכתובת (Path Parameters):**
  - `order_id` (`string`, חובה) — מזהה ההזמנה למחיקה.
- **גוף הבקשה:** אין.

- **דוגמת הרצה (`curl`):**
```bash
curl -X DELETE "https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/orders/ord_28f019827e8b4e5b9363" \
  -H "Authorization: Bearer <ID_TOKEN>"
```

- **תשובה צפויה (`200 OK`):**
```json
{
  "message": "Order deleted. Notification and backup are being processed asynchronously.",
  "order_id": "ord_28f019827e8b4e5b9363",
  "deleted_at": "2027-01-01T12:30:00Z"
}
```

- **קודי שגיאה אפשריים:**
  - `401 Unauthorized` — טוקן אימות חסר או לא תקף.
  - `403 Forbidden` — ההזמנה שייכת לעסק אחר (`"You do not have permission to delete this order."`).
  - `404 Not Found` — ההזמנה לא נמצאה.

---

### 6. הרשמה לקבלת התראות דוא"ל על מחיקת הזמנה
- **מטרה:** רושם את כתובת הדוא"ל המאומתת של בעל העסק (מתוך טוקן Cognito) ל-Topic של **Amazon SNS** (`aws-orders-deleted-topic`) עם מדיניות סינון `FilterPolicy = {"business_id": ["<business_id>"]}`, כך שבעל העסק יקבל התראות אך ורק על מחיקות של העסק שלו. בפעם הראשונה Amazon SNS שולח מייל אישור (Confirm Subscription) שעל המשתמש לאשר.
- **שיטת HTTP:** `POST`
- **כתובת מלאה:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/notifications/subscribe`
- **כותרות נדרשות:**
  - `Authorization: Bearer <ID_TOKEN>`
  - `Content-Type: application/json`
- **פרמטרים בכתובת:** אין.
- **גוף הבקשה:** אופציונלי / אובייקט ריק `{}` (כתובת הדוא"ל נלקחת תמיד מהטוקן המאומת).

- **דוגמת הרצה (`curl`):**
```bash
curl -X POST "https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/notifications/subscribe" \
  -H "Authorization: Bearer <ID_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{}'
```

- **תשובה צפויה (`200 OK` — הרשמה חדשה הממתינה לאישור במייל):**
```json
{
  "message": "Subscription initiated. Please confirm the verification email sent to your inbox.",
  "business_email": "owner@smallbiz.com",
  "status": "pending_confirmation"
}
```
*(אם המשתמש כבר אישר בעבר את ההרשמה, מוחזר `200 OK` עם `"status": "subscribed"` ו-`"message": "Already subscribed to order deletion alerts."`.)*

- **קודי שגיאה אפשריים:**
  - `400 Bad Request` — הטוקן אינו מכיל כתובת `email` תקינה.
  - `401 Unauthorized` — טוקן אימות חסר או לא תקף.

---

### 7. ביטול הרשמה מהתראות דוא"ל על מחיקת הזמנה
- **מטרה:** מסיר את המנוי הפעיל של כתובת הדוא"ל של בעל העסק מ-**Amazon SNS** (`aws-orders-deleted-topic`), כך שלא יישלחו עוד התראות דוא"ל בעת מחיקת הזמנות (גיבויי ה-TXT ב-S3 ממשיכים לפעול כרגיל).
- **שיטת HTTP:** `POST`
- **כתובת מלאה:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/notifications/unsubscribe`
- **כותרות נדרשות:**
  - `Authorization: Bearer <ID_TOKEN>`
  - `Content-Type: application/json`
- **פרמטרים בכתובת:** אין.
- **גוף הבקשה:** אופציונלי / אובייקט ריק `{}`.

- **דוגמת הרצה (`curl`):**
```bash
curl -X POST "https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/notifications/unsubscribe" \
  -H "Authorization: Bearer <ID_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{}'
```

- **תשובה צפויה (`200 OK`):**
```json
{
  "message": "Successfully unsubscribed from order deletion alerts.",
  "business_email": "owner@smallbiz.com",
  "status": "unsubscribed"
}
```

- **קודי שגיאה אפשריים:**
  - `400 Bad Request` — ההרשמה עדיין ממתינה לאישור במייל (`PendingConfirmation`) ולכן לא ניתן לבטלה עדיין.
  - `401 Unauthorized` — טוקן אימות חסר או לא תקף.
  - `404 Not Found` — לא קיימת הרשמה פעילה עבור עסק זה.

---

### 8. הפקת דוח PDF של הזמנות שנמחקו
- **מטרה:** קורא את כל קובצי הגיבוי (`.txt`) השמורים ב-S3 תחת התיקייה של העסק המחובר בלבד (`backups/<business_id>/`), מפיק דוח **PDF** מסכם של כל ההזמנות שנמחקו, שומר את ה-PDF ב-S3 בנתיב `reports/<business_id>/deleted-orders-<timestamp>.pdf` (עם מדיניות Lifecycle למחיקה אוטומטית לאחר **שנה — 365 ימים**), ומחזיר בגוף התשובה **קישור הורדה זמני חתום (Pre-signed URL)** התקף לשעה אחת (`3600` שניות) ואינו מאפשר גישה למידע של עסק אחר.
- **שיטת HTTP:** `POST`
- **כתובת מלאה:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/reports/deleted-orders`
- **כותרות נדרשות:**
  - `Authorization: Bearer <ID_TOKEN>`
  - `Content-Type: application/json`
- **פרמטרים בכתובת:** אין.
- **גוף הבקשה:** אופציונלי / אובייקט ריק `{}`.

- **דוגמת הרצה (`curl`):**
```bash
curl -X POST "https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/reports/deleted-orders" \
  -H "Authorization: Bearer <ID_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{}'
```

- **תשובה צפויה (`201 Created`):**
```json
{
  "message": "Deleted orders PDF report generated successfully.",
  "report_key": "reports/a1b2c3d4-5678-90ab-cdef-1234567890ab/deleted-orders-2027-01-01T12-35-00Z.pdf",
  "deleted_orders_count": 2,
  "download_url": "https://aws-orders-serverless-186903158147.s3.amazonaws.com/reports/a1b2c3d4-5678-90ab-cdef-1234567890ab/deleted-orders-2027-01-01T12-35-00Z.pdf?AWSAccessKeyId=...&Signature=...&Expires=...",
  "expires_in_seconds": 3600
}
```

- **קודי שגיאה אפשריים:**
  - `401 Unauthorized` — טוקן אימות חסר או לא תקף.
  - `404 Not Found` — לא נמצאו קובצי גיבוי של הזמנות שנמחקו עבור עסק זה (`"No deleted order TXT backups found for this business."`).

---

### 9. הרחבת AWS — ניתוח תמונת מוצר/קבלה (`Amazon Rekognition`)
> **הערה לפני הגשה סופית:** נקודת קצה זו נמצאת בפיתוח על-ידי חבר הצוות האחראי על Member 3 (`backend/extension/`). יש לאמת את גוף הבקשה והתשובה המדויקים מול הקוד הסופי לאחר מיזוג Member 3 ל-`main` לפני הגשת מסמך ה-Word.

- **מטרה:** מאפשר לבעל העסק להעלות תמונה של מוצר או קבלה (מקודדת ב-Base64) ולקבל באמצעות **Amazon Rekognition** (`DetectLabels` ו-`DetectText`) זיהוי תוויות, חילוץ טקסט והצעה מוכנה ל-`product_description` למילוי מהיר בטופס יצירת ההזמנה. אם נשלח גם `order_id` אופציונלי, השרת מאמת בעלות מול DynamoDB.
- **שיטת HTTP:** `POST`
- **כתובת מלאה:** `https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/extension`
- **כותרות נדרשות:**
  - `Authorization: Bearer <ID_TOKEN>`
  - `Content-Type: application/json`
- **פרמטרים בכתובת:** אין.
- **גוף הבקשה (Request Body):**
  - `action` (`string`, חובה: `"analyze_image"`)
  - `image_base64` (`string`, חובה — תמונת JPEG/PNG מקודדת ב-Base64)
  - `order_id` (`string`, אופציונלי — לשיוך/אימות בעלות מול הזמנה קיימת)

```json
{
  "action": "analyze_image",
  "image_base64": "/9j/4AAQSkZJRgABAQAAAQABAAD..."
}
```

- **דוגמת הרצה (`curl`):**
```bash
curl -X POST "https://dzv7c0qa49.execute-api.us-east-1.amazonaws.com/prod/extension" \
  -H "Authorization: Bearer <ID_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "action": "analyze_image",
    "image_base64": "/9j/4AAQSkZJRgABAQAAAQABAAD..."
  }'
```

- **תשובה צפויה (`200 OK`):**
```json
{
  "action": "analyze_image",
  "service": "Amazon Rekognition",
  "result": {
    "labels": [
      { "name": "Coffee", "confidence": 98.4 },
      { "name": "Espresso", "confidence": 95.1 }
    ],
    "detected_text": ["Model X Espresso", "$249.99"],
    "suggested_description": "Model X Espresso (Coffee, Espresso)"
  }
}
```

- **קודי שגיאה אפשריים:**
  - `400 Bad Request` — `action` לא נתמך או תמונת Base64 לא תקינה / גדולה מדי.
  - `401 Unauthorized` — טוקן אימות חסר או לא תקף.
  - `403 Forbidden` — אם סופק `order_id` השייך לעסק אחר.
  - `404 Not Found` — אם סופק `order_id` שאינו קיים.

---

## 3.4 הערה על תהליך רקע אסינכרוני (ללא API ישיר)
בנוסף ל-9 ממשקי ה-REST API שלעיל, המערכת מפעילה פונקציית Lambda פנימית בשם **`orders-backup-txt`** המנויה אוטומטית ל-SNS Topic (`aws-orders-deleted-topic`). בכל קריאה ל-`DELETE /orders/{order_id}`, SNS מפעיל במקביל ובאופן אסינכרוני את שליחת ההתראה במייל (למנויים מאושרים) ואת `orders-backup-txt` (לשמירת קובץ ה-TXT ב-S3 ל-30 יום), ללא תלות ביניהם וללא עיכוב בתגובת המחיקה.
