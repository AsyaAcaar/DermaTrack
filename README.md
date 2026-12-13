# DermaTrack — Skincare Routine & Ingredient Compatibility Management System

**Course:** CEN3007 Database Systems I (Fall 2026), Haliç University — Computer Engineering  
**Team (Squad 17):**
- **Asya Acar** — Business Owner (BO)
- **Sudenaz Karaduman** — Database Designer (DD)
- **Beste Erman** — AI Developer (AID)
- **Efe Yılmaz** — Client & Endpoint Developer (CED)

DermaTrack is a relational database system (MySQL 8, InnoDB, `utf8mb4`) paired with a live Python Streamlit web application. Users create skincare routines, receive active ingredient conflict and sensitive-skin allergen warnings, track daily skin scores (dryness, redness, acne 1–5), submit gapless KVKK data requests, and view live analytics powered by SQL views.

---

## Repository Structure

```text
DermaTrack/
├── README.md                    # Setup and run instructions (CED)
├── sql/
│   ├── 01_schema_ddl.sql        # 10 tables, constraints, trigger, and 8 views (DD)
│   ├── 02_data_seed.sql         # Realistic seed dataset (AID)
│   └── 03_business_queries.sql  # 5+ advanced queries, gap-check, FOR UPDATE transactions (AID)
├── app/
│   ├── app.py                   # Live Streamlit application connected to MySQL (CED)
│   ├── db_config.py             # Local MySQL connection config (replace BURAYA_SIFRE) (CED)
│   └── requirements.txt         # Python dependencies (CED)
└── docs/
    ├── DermaTrack_ERD.png       # Final Crow's Foot ERD with constraints (DD)
    └── Squad_17_FinalReport.pdf # Merged final report (optional in repo) (BO)
```

---

## Prerequisites

1. **MySQL 8.0+ Community Server** and **MySQL Workbench** installed and running locally.
   - **macOS:** Download and install the official macOS DMG packages from [dev.mysql.com/downloads/mysql](https://dev.mysql.com/downloads/mysql/) (MySQL 8.0+ Community Server) and [dev.mysql.com/downloads/workbench](https://dev.mysql.com/downloads/workbench/) (MySQL Workbench). Start the server from **System Settings → MySQL**.
   - **Windows:** Install **MySQL Installer for Windows** (MySQL Server 8.0+ and MySQL Workbench) from [dev.mysql.com](https://dev.mysql.com/downloads/installer/).
2. **Python 3.10+** (`python3` and `pip`).

---

## Step-by-Step Setup (From Scratch)

### 1. Clone or Download the Repository

```bash
git clone https://github.com/AsyaAcaar/DermaTrack.git
cd DermaTrack
```

### 2. Create the Database and Load Seed Data in MySQL Workbench

Run the SQL scripts **strictly in order**:

1. Open **MySQL Workbench** and connect to your local MySQL 8 server (`localhost:3306`, user `root`).
2. Open and execute `sql/01_schema_ddl.sql`.
   - This drops/creates the `dermatrack` database (`utf8mb4`), creates all **10 InnoDB tables** with named constraints, the `trg_pi_keep_last_ingredient` trigger, and all **8 SQL views**.
   - Confirm that the script finishes with **0 errors**.
3. Open and execute `sql/02_data_seed.sql`.
   - This inserts the seed records in foreign-key order (users, hashed credentials, INCI ingredients, products, formulas, conflicts, routines, steps, skin logs, and KVKK requests).
4. *(Optional — for SQL query verification)* Open and execute `sql/03_business_queries.sql` to test the analytical queries, KVKK gap-check query, and `SELECT ... FOR UPDATE` transaction examples.

### 3. Configure Your Local MySQL Password

Open `app/db_config.py` and replace `BURAYA_SIFRE` with your local MySQL password:

```python
DB_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "YOUR_LOCAL_MYSQL_PASSWORD",
    "database": "dermatrack",
    "charset": "utf8mb4",
}
```

> **Security Note:** Never push your real MySQL password to GitHub. Alternatively, you can keep `BURAYA_SIFRE` in `app/db_config.py` and pass your password through an environment variable before running Streamlit:
> - macOS/Linux: `export DERMATRACK_DB_PASSWORD="your_password"`
> - Windows (PowerShell): `$env:DERMATRACK_DB_PASSWORD="your_password"`

### 4. Install Python Dependencies

*(Recommended)* Create and activate a virtual environment, then install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r app/requirements.txt
```

Or install directly from inside `app/`:

```bash
cd app
pip install -r requirements.txt
```

### 5. Run the Streamlit Application

```bash
cd app
streamlit run app.py
```

Streamlit will open automatically in your browser at `http://localhost:8501`.

---

## Demo Login Credentials

All seeded users share the same demo password (stored only as a `SHA2(..., 256)` hash in `User_Credentials`):

- **Email:** `ayse.yilmaz@example.com`
- **Password:** `Demo1234`

---

## Application Screens & Live Database Features

1. **Login & Sign-Up:** Authenticates against `Users` + `User_Credentials` (`SHA2(..., 256)`), updates `last_login`, and creates new accounts in a single transaction (BR-11).
2. **Products & Alerts:** Lists products with Conger counts (`v_product_ingredient_stats`), displays `v_product_alerts` badges plus extra alerts for `Sensitive` skin users (BR-07), adds new products with ingredients in one transaction (BR-02), archives products (`is_active = 0`), and catches trigger error `1644` if removing a product's last ingredient.
3. **My Routines:** Full routine CRUD, adds steps using a `SELECT ... FOR UPDATE` InnoDB transaction enforcing the 10-step limit (BR-04), shows conflict warnings via `v_routine_conflicts` (BR-06), and catches error `1451` when trying to delete a routine that has skin logs (suggesting archive per BR-09).
4. **Skin Log:** Lists, adds, updates, and deletes logs joined through `Routines` (`Skin_Logs` has no `user_id` column for 3NF) and catches error `1062` for duplicate `(routine_id, log_date)` entries (BR-08) and `3819` for out-of-range scores.
5. **KVKK & Privacy:** Logged-in users submit `'Access'` or `'Delete'` requests using a range-locked `FOR UPDATE` transaction (the `request_no` range is locked first via `FORCE INDEX (uq_kvkk_request_no)`, then `MAX + 1` is read) for gapless numbering (BR-12) and view only their own requests (`WHERE user_id = %s`). Administrative actions (gap-audit check, status update without deletion, `'Access'` data inspection, `'Delete'` single-transaction erasure, and `v_users_masked`) are separated inside the **Data Officer Panel (demo)**.
6. **Dashboard:** Live KPIs and charts read directly from `v_monthly_skin_avg`, `v_product_effect`, `v_routine_step_count`, and `v_product_ingredient_stats` (BR-10).

---

## Troubleshooting

- **MySQL Error 1045 (Access Denied):** Verify `user` and `password` in `app/db_config.py`.
- **MySQL Error 1049 (Unknown Database `dermatrack`):** Execute `sql/01_schema_ddl.sql` in MySQL Workbench first.
- **MySQL Error 2003 (Cannot Connect):** Start the MySQL 8 service on your machine.
- **Empty screens or missing views:** Make sure both `sql/01_schema_ddl.sql` and `sql/02_data_seed.sql` ran without errors.
