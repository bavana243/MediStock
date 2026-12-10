# MediStock

MediStock is a complete Flask-based pharmacy inventory and sales application. It includes medicine and batch management, FEFO sales, expiry monitoring, stock alerts, CSV reports, Chart.js dashboards, and local machine-learning demand predictions.

The project is beginner-friendly and uses SQLAlchemy for database access. SQLite is the default for immediate local demonstration. MySQL is supported and is required for the full submitted database design.

## Features

- Administrator login with password hashing and CSRF protection
- Medicine CRUD and inventory search/filtering
- Batch receipts and FEFO stock allocation
- Sales transactions with atomic stock updates
- Low-stock, expiry, and predicted-shortage alerts
- 7-day and 30-day demand predictions
- Local Random Forest with a moving-average fallback
- Inventory, sales, and stock-movement CSV exports
- Chart.js stock and demand visualizations

## Project structure

```text
MediStock/
  app.py
  config.py
  routes/
  models/
  services/
  ml/
  templates/
  static/
  database/
  tests/
  README.md
```

## Installation

Open a terminal in the MediStock folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Local SQLite demonstration

SQLite is enabled by default through `USE_SQLITE=1` in `.env`. Run:

```powershell
python app.py
```

Open `http://127.0.0.1:5000`.

Create an administrator in a separate PowerShell terminal:

```powershell
flask --app app create-admin
```

The command requests a username, full name, and password without placing the password in source code.

## MySQL setup

1. Start MySQL 8.
2. Open MySQL Workbench or the MySQL shell.
3. Run `database/schema.sql`.
4. Optionally run `database/sample_data.sql` as clearly labeled demonstration data.
5. Copy `.env.example` to `.env` and set the MySQL credentials.
6. Set `USE_SQLITE=0`.

Example `.env` values:

```text
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_NAME=pharmacy_management
USE_SQLITE=0
SECRET_KEY=replace_with_a_long_random_secret
SESSION_COOKIE_SECURE=1
```

Then run:

```powershell
python app.py
flask --app app create-admin
```

`SECRET_KEY` must be a private, persistent random value of at least 32 characters
for deployment. If it is unset or still has the example placeholder, MediStock
generates a process-local random key; sessions will be invalidated when the
process restarts. Set `SESSION_COOKIE_SECURE=1` when serving over HTTPS. Debug
mode is disabled by default; enable it only for local development.

## Database setup commands

MySQL shell:

```sql
SOURCE C:/Users/bhava/OneDrive/Desktop/MediStock/database/schema.sql;
SOURCE C:/Users/bhava/OneDrive/Desktop/MediStock/database/sample_data.sql;
```

Do not commit real `.env` credentials. This project ignores `.env`.

## Demand prediction

Historical sales are grouped by medicine and date, with days that have no sales filled as zero. With at least 60 calendar days of history and sales on at least 7 days, the system trains a Random Forest using lag, rolling-average, day-of-week, month, and trend features. It evaluates a chronological 80/20 holdout, reports MAE/RMSE, then refits on the available history and recursively predicts the next 30 days. The prediction page labels the method used for each medicine.

When history is insufficient or absent, the system uses the trailing 7-day moving average. Medicines with no sales history receive zero demand forecasts.

Reorder quantity is:

```text
max(30-day predicted demand + (daily demand x 3 safety-stock days) - available stock, 0)
```

When sales are insufficient, the UI clearly shows the moving-average fallback. Demonstration predictions are not clinical or guaranteed forecasts.

## Expiry risk

Expiry monitoring uses real calendar dates and batch quantities. It marks expired, High-risk, Medium-risk, or Low-risk batches. Estimated unsold quantity is calculated as remaining quantity minus expected sales through expiry. This is a rule-based calculation, not machine learning.

## Testing

Run the isolated tests:

```powershell
pytest -q
```

The tests use in-memory SQLite and do not modify the normal database.

## Presentation explanation

MediStock is organized into routes, models, services, templates, and machine-learning modules. Flask blueprints keep web endpoints separate. SQLAlchemy models represent users, medicines, batches, sales, and stock movements. The service layer calculates inventory and expiry information. Sales use database transactions and FEFO to allocate the earliest-expiring batches first. The prediction module reads only historical sales and uses chronological testing to avoid future-data leakage.
