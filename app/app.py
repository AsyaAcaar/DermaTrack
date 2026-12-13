"""
DermaTrack — Skincare Routine & Ingredient Compatibility Management System
Client & Endpoint Developer (CED): Efe Yilmaz (Squad 17)

Live Streamlit web application connected directly to MySQL 8 (dermatrack).
All data on every screen is queried directly from MySQL; no mock or in-memory data is used.
"""

from datetime import date
import pandas as pd
import streamlit as st
import mysql.connector
from mysql.connector import Error as MySQLError

from db_config import DB_CONFIG

# Allowed ENUM/CHECK domain values defined in 01_schema_ddl.sql (Section 9.1 / 9.2)
SKIN_TYPES = ["Oily", "Dry", "Combination", "Sensitive", "Normal"]
TIME_OF_DAY_OPTIONS = ["AM", "PM", "WEEKLY"]
RISK_LEVELS = ["Low", "Medium", "High"]
PRODUCT_CATEGORIES = [
    "Cleanser",
    "Toner",
    "Serum",
    "Moisturizer",
    "Sunscreen",
    "Exfoliant",
    "Treatment",
    "Mask",
]


# ---------------------------------------------------------------------------
# Database Connection & Error Handling Helpers
# ---------------------------------------------------------------------------

def get_connection(autocommit: bool = True):
    """Open a fresh MySQL connection so every screen always reads live database state."""
    conn = mysql.connector.connect(**DB_CONFIG)
    conn.autocommit = autocommit
    return conn


def run_select(query: str, params: tuple = ()):
    """Execute a read-only SELECT query and return rows as a list of dictionaries."""
    conn = None
    cursor = None
    try:
        conn = get_connection(autocommit=True)
        cursor = conn.cursor(dictionary=True)
        cursor.execute(query, params)
        return cursor.fetchall()
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None and conn.is_connected():
            conn.close()


def format_mysql_error(err: MySQLError) -> str:
    """Translate MySQL error codes into clear, user-friendly messages tied to business rules."""
    errno = getattr(err, "errno", None)
    sqlstate = getattr(err, "sqlstate", None)
    raw_msg = getattr(err, "msg", str(err)) or str(err)
    lower_msg = raw_msg.lower()

    # Connection / setup errors
    if errno == 1045:
        return (
            "MySQL Error 1045 (Access Denied): Check the username and password in app/db_config.py."
        )
    if errno == 1049:
        return (
            "MySQL Error 1049 (Unknown Database): Database 'dermatrack' was not found. "
            "Run sql/01_schema_ddl.sql in MySQL Workbench first."
        )
    if errno in (2003, 2002):
        return (
            f"MySQL Error {errno} (Cannot Connect): Make sure your local MySQL 8 server is running."
        )

    # 1062: Duplicate entry for a UNIQUE or PRIMARY KEY constraint
    if errno == 1062:
        if "email" in lower_msg:
            return "MySQL Error 1062 (Duplicate Entry): This email address is already registered (BR-01)."
        if "log_date" in lower_msg or "skin_logs" in lower_msg:
            return (
                "MySQL Error 1062 (Duplicate Entry): A skin log already exists for this routine on "
                "the selected date. Only one log per routine per day is allowed (BR-08)."
            )
        if "step_order" in lower_msg or "uq_steps_position" in lower_msg:
            return (
                "MySQL Error 1062 (Duplicate Entry): That step number is already used in this routine (BR-05)."
            )
        if "uq_steps_product" in lower_msg or "routine_steps" in lower_msg or "product_id" in lower_msg:
            return (
                "MySQL Error 1062 (Duplicate Entry): This product is already in the selected routine (BR-05)."
            )
        if "uq_pi_label_order" in lower_msg or "ingredient_order" in lower_msg or "product_ingredients" in lower_msg:
            return (
                "MySQL Error 1062 (Duplicate Entry): This ingredient or label order already exists "
                "for the product (BR-02)."
            )
        if "inci_name" in lower_msg:
            return "MySQL Error 1062 (Duplicate Entry): An ingredient with this INCI name already exists."
        if "uq_conflicts_pair" in lower_msg or "ingredient_conflicts" in lower_msg:
            return "MySQL Error 1062 (Duplicate Entry): This ingredient conflict pair is already recorded (BR-06)."
        return f"MySQL Error 1062 (Duplicate Entry): This record already exists. ({raw_msg})"

    # 1451: Cannot delete or update a parent row (ON DELETE RESTRICT)
    if errno == 1451:
        if "skin_logs" in lower_msg:
            return (
                "MySQL Error 1451 (Referenced Record): This routine has existing skin logs and cannot "
                "be deleted (ON DELETE RESTRICT). Archive it by setting it inactive instead (BR-09)."
            )
        if "routine_steps" in lower_msg or "product_ingredients" in lower_msg:
            return (
                "MySQL Error 1451 (Referenced Record): This item is still used in routines or product "
                "formulas (ON DELETE RESTRICT). Archive it with is_active = 0 instead of deleting (BR-09)."
            )
        return (
            "MySQL Error 1451 (Referenced Record): This row is referenced by another table and "
            "cannot be deleted (ON DELETE RESTRICT). Consider archiving it instead (BR-09)."
        )

    # 1452: Cannot add or update a child row (missing parent FK)
    if errno == 1452:
        return (
            "MySQL Error 1452 (Missing Parent Record): The referenced parent record does not exist "
            "in the database. Refresh the page and select an existing record."
        )

    # 3819: CHECK constraint violated
    if errno == 3819:
        if "step_order" in lower_msg or "steps_order" in lower_msg:
            return "MySQL Error 3819 (Check Constraint): Step order must be between 1 and 10 (BR-04)."
        if "ingredient_order" in lower_msg:
            return "MySQL Error 3819 (Check Constraint): Ingredient label order must be 1 or greater (BR-02)."
        if "score" in lower_msg or "dryness" in lower_msg or "redness" in lower_msg or "acne" in lower_msg:
            return "MySQL Error 3819 (Check Constraint): Skin log scores must be between 1 and 5 (BR-08)."
        if "date" in lower_msg or "end_date" in lower_msg:
            return "MySQL Error 3819 (Check Constraint): End date cannot be earlier than start date (BR-09)."
        if "conflicts_order" in lower_msg or "ing_a_id" in lower_msg or "ing_b_id" in lower_msg:
            return "MySQL Error 3819 (Check Constraint): A conflict must link two different ingredients (ing_a_id < ing_b_id)."
        return f"MySQL Error 3819 (Check Constraint Violated): Entered value failed a database rule. ({raw_msg})"

    # 1644 / SQLSTATE 45000: Custom trigger SIGNAL (e.g., trg_pi_keep_last_ingredient)
    if errno == 1644 or sqlstate == "45000":
        return f"MySQL Error 1644 (Trigger Rule — BR-02): {raw_msg}"

    return f"MySQL Error {errno}: {raw_msg}"


def check_db_status():
    """Verify live MySQL connection and return database/server metadata."""
    rows = run_select("SELECT DATABASE() AS db_name, VERSION() AS version")
    return rows[0] if rows else None


def set_flash(message: str, level: str = "success"):
    """Save a one-time notification in session state so it stays visible after st.rerun()."""
    st.session_state["flash"] = (level, message)


def show_flash():
    """Display and clear any pending flash message at the top of the current page."""
    flash = st.session_state.pop("flash", None)
    if not flash:
        return
    level, message = flash
    if level == "success":
        st.success(message)
    elif level == "info":
        st.info(message)
    elif level == "warning":
        st.warning(message)
    else:
        st.error(message)


def require_login() -> bool:
    """Return True if a user is logged in; otherwise show a prompt on the current screen."""
    if st.session_state.get("user") is None:
        st.info("Please log in on the **Login & Sign-Up** screen first (demo: `ayse.yilmaz@example.com` / `Demo1234`).")
        return False
    return True


def refresh_session_user(user_id: int):
    """Reload the logged-in user's details directly from MySQL."""
    rows = run_select(
        """
        SELECT u.user_id, u.full_name, u.email, u.skin_type, u.created_at, c.last_login
        FROM Users u
        JOIN User_Credentials c ON c.user_id = u.user_id
        WHERE u.user_id = %s
        """,
        (user_id,),
    )
    if rows:
        st.session_state["user"] = rows[0]
    else:
        st.session_state["user"] = None


# ---------------------------------------------------------------------------
# Screen 1: Login & Sign-Up (Users + User_Credentials)
# ---------------------------------------------------------------------------

def render_login_screen():
    st.header("1. Login & Sign-Up")
    st.caption("Uses `Users` and `User_Credentials` (1:1 relationship, SHA-256 password hash — BR-01, BR-11).")

    user = st.session_state.get("user")
    if user:
        st.success(f"Logged in as **{user['full_name']}** (`{user['email']}`)")
        col1, col2, col3 = st.columns([1, 1, 2])
        col1.metric("User ID", user["user_id"])
        col2.metric("Skin Type", user["skin_type"])
        last_login_val = user.get("last_login")
        last_login_str = (
            last_login_val.strftime("%Y-%m-%d %H:%M")
            if hasattr(last_login_val, "strftime")
            else (str(last_login_val) if last_login_val else "First login")
        )
        col3.metric("Last Login", last_login_str)

        st.subheader("Update My Profile")
        with st.form("edit_profile_form"):
            new_name = st.text_input("Full Name", value=user["full_name"])
            new_skin = st.selectbox(
                "Skin Type",
                SKIN_TYPES,
                index=SKIN_TYPES.index(user["skin_type"]) if user["skin_type"] in SKIN_TYPES else 0,
            )
            save_profile = st.form_submit_button("Save Profile Changes")

        if save_profile:
            if not new_name.strip():
                st.warning("Full name cannot be empty.")
            else:
                conn = None
                cursor = None
                try:
                    conn = get_connection(autocommit=False)
                    cursor = conn.cursor()
                    cursor.execute(
                        "UPDATE Users SET full_name = %s, skin_type = %s WHERE user_id = %s",
                        (new_name.strip(), new_skin, user["user_id"]),
                    )
                    conn.commit()
                    refresh_session_user(user["user_id"])
                    set_flash("Profile updated in MySQL.")
                    st.rerun()
                except MySQLError as err:
                    if conn:
                        conn.rollback()
                    st.error(format_mysql_error(err))
                finally:
                    if cursor:
                        cursor.close()
                    if conn and conn.is_connected():
                        conn.close()

        if st.button("Log Out"):
            st.session_state["user"] = None
            set_flash("Logged out.", level="info")
            st.rerun()
        return

    tab_login, tab_signup = st.tabs(["Log In", "Create New Account"])

    with tab_login:
        st.caption("Demo account from seed data: `ayse.yilmaz@example.com` / `Demo1234`")
        with st.form("login_form"):
            email = st.text_input("Email", value="ayse.yilmaz@example.com")
            password = st.text_input("Password", type="password", value="Demo1234")
            submitted = st.form_submit_button("Log In")

        if submitted:
            conn = None
            cursor = None
            try:
                conn = get_connection(autocommit=False)
                cursor = conn.cursor(dictionary=True)
                # Exact credential check from Section 9.7 (SHA2 computed by MySQL)
                cursor.execute(
                    """
                    SELECT u.user_id, u.full_name, u.email, u.skin_type, u.created_at
                    FROM Users u
                    JOIN User_Credentials c ON c.user_id = u.user_id
                    WHERE u.email = %s AND c.password_hash = SHA2(%s, 256)
                    """,
                    (email.strip(), password),
                )
                row = cursor.fetchone()
                if row:
                    cursor.execute(
                        "UPDATE User_Credentials SET last_login = NOW() WHERE user_id = %s",
                        (row["user_id"],),
                    )
                    conn.commit()
                    refresh_session_user(row["user_id"])
                    set_flash(f"Welcome back, {row['full_name']}!")
                    st.rerun()
                else:
                    conn.rollback()
                    st.error("Invalid email or password.")
            except MySQLError as err:
                if conn:
                    conn.rollback()
                st.error(format_mysql_error(err))
            finally:
                if cursor:
                    cursor.close()
                if conn and conn.is_connected():
                    conn.close()

    with tab_signup:
        st.caption("Inserts into `Users` and `User_Credentials` inside one transaction (BR-11).")
        with st.form("signup_form"):
            full_name = st.text_input("Full Name")
            new_email = st.text_input("Email Address")
            skin_type = st.selectbox("Skin Type", SKIN_TYPES)
            new_password = st.text_input("Password", type="password")
            signup_submit = st.form_submit_button("Sign Up")

        if signup_submit:
            if not full_name.strip() or not new_email.strip() or not new_password:
                st.warning("Please fill in full name, email, and password.")
            else:
                conn = None
                cursor = None
                try:
                    conn = get_connection(autocommit=False)
                    conn.start_transaction()
                    cursor = conn.cursor()
                    # Step 1: Create user profile in Users
                    cursor.execute(
                        "INSERT INTO Users (full_name, email, skin_type) VALUES (%s, %s, %s)",
                        (full_name.strip(), new_email.strip(), skin_type),
                    )
                    new_user_id = cursor.lastrowid
                    # Step 2: Create matching 1:1 login credential row with SHA-256 hash
                    cursor.execute(
                        """
                        INSERT INTO User_Credentials (user_id, password_hash, last_login)
                        VALUES (%s, SHA2(%s, 256), NOW())
                        """,
                        (new_user_id, new_password),
                    )
                    conn.commit()
                    refresh_session_user(new_user_id)
                    set_flash("Account created and logged in!")
                    st.rerun()
                except MySQLError as err:
                    if conn:
                        conn.rollback()
                    st.error(format_mysql_error(err))
                finally:
                    if cursor:
                        cursor.close()
                    if conn and conn.is_connected():
                        conn.close()


# ---------------------------------------------------------------------------
# Screen 2: Products, Alerts & Ingredients (Products, Ingredients, Product_Ingredients, Ingredient_Conflicts)
# ---------------------------------------------------------------------------

def render_products_screen():
    st.header("2. Products & Ingredient Alerts")
    st.caption(
        "Reads `Products`, `v_product_ingredient_stats`, and `v_product_alerts`. "
        "Adding a product inserts `Products` + `Product_Ingredients` in one transaction (BR-02)."
    )

    user = st.session_state.get("user")
    is_sensitive = bool(user and user.get("skin_type") == "Sensitive")
    if is_sensitive:
        st.warning(
            "Your skin type is **Sensitive**: products containing allergens or High-risk ingredients "
            "will display an extra warning (BR-07)."
        )

    tab_browse, tab_add, tab_ingredients = st.tabs(
        ["Browse & Manage Products", "Add New Product", "Ingredients & Conflicts"]
    )

    # --- Tab A: Browse, Inspect Alerts, Edit Formula, Archive/Delete ---
    with tab_browse:
        col_f1, col_f2, col_f3 = st.columns([2, 1.2, 1.3])
        search_text = col_f1.text_input("Search by brand or product name", "")
        category_filter = col_f2.selectbox("Category", ["All"] + PRODUCT_CATEGORIES)
        show_archived = col_f3.checkbox("Show archived", value=True)

        where_clauses = []
        params = []
        if not show_archived:
            where_clauses.append("p.is_active = 1")
        if category_filter != "All":
            where_clauses.append("p.category = %s")
            params.append(category_filter)
        if search_text.strip():
            where_clauses.append("(p.brand_name LIKE %s OR p.product_name LIKE %s)")
            like_val = f"%{search_text.strip()}%"
            params.extend([like_val, like_val])

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        try:
            products = run_select(
                f"""
                SELECT
                    p.product_id,
                    p.brand_name,
                    p.product_name,
                    p.category,
                    COALESCE(p.target_skin_type, 'All') AS target_skin_type,
                    p.is_active,
                    COALESCE(s.ingredient_count, 0) AS ingredient_count,
                    COALESCE(s.allergen_count, 0) AS allergen_count,
                    COALESCE(s.high_risk_count, 0) AS high_risk_count
                FROM Products p
                LEFT JOIN v_product_ingredient_stats s ON s.product_id = p.product_id
                {where_sql}
                ORDER BY p.is_active DESC, p.brand_name, p.product_name
                """,
                tuple(params),
            )
        except MySQLError as err:
            st.error(format_mysql_error(err))
            return

        if not products:
            st.info("No products match the current filter.")
        else:
            df_prod = pd.DataFrame(products)
            df_prod["status"] = df_prod["is_active"].map({1: "Active", 0: "Archived"})
            st.dataframe(
                df_prod[
                    [
                        "product_id",
                        "brand_name",
                        "product_name",
                        "category",
                        "target_skin_type",
                        "ingredient_count",
                        "allergen_count",
                        "high_risk_count",
                        "status",
                    ]
                ],
                width="stretch",
                hide_index=True,
            )

            product_map = {
                f"#{p['product_id']} — {p['brand_name']} {p['product_name']} "
                f"({'Active' if p['is_active'] else 'Archived'})": p
                for p in products
            }
            selected_label = st.selectbox("Select a product to inspect or edit", list(product_map.keys()))
            selected_prod = product_map[selected_label]
            pid = selected_prod["product_id"]

            # Product Alerts from v_product_alerts (BR-07)
            alerts = run_select(
                """
                SELECT product_id, product_name, inci_name, risk_level, is_allergen, warning_note
                FROM v_product_alerts
                WHERE product_id = %s
                ORDER BY FIELD(risk_level, 'High', 'Medium', 'Low'), is_allergen DESC, inci_name
                """,
                (pid,),
            )

            st.subheader(f"Alerts for {selected_prod['brand_name']} {selected_prod['product_name']}")
            if alerts:
                if is_sensitive:
                    st.error(
                        "SENSITIVE SKIN WARNING (BR-07): This product contains allergen or high-risk "
                        "ingredients listed below. Patch test carefully before adding to a routine."
                    )
                for a in alerts:
                    tags = []
                    if a["risk_level"] == "High":
                        tags.append("HIGH RISK")
                    elif a["risk_level"] == "Medium":
                        tags.append("MEDIUM RISK")
                    if a["is_allergen"]:
                        tags.append("ALLERGEN")
                    badge = " | ".join(tags) if tags else a["risk_level"]
                    note = a["warning_note"] or "Use with caution."
                    if a["risk_level"] == "High" or a["is_allergen"]:
                        st.warning(f"**[{badge}] {a['inci_name']}** — {note}")
                    else:
                        st.info(f"**[{badge}] {a['inci_name']}** — {note}")
            else:
                st.success("No allergen or high-risk alerts in `v_product_alerts` for this product.")

            # Ingredient label list (Product_Ingredients JOIN Ingredients)
            formula_rows = run_select(
                """
                SELECT pi.ingredient_order, i.ingredient_id, i.inci_name, i.func_category,
                       i.risk_level, i.is_allergen
                FROM Product_Ingredients pi
                JOIN Ingredients i ON i.ingredient_id = pi.ingredient_id
                WHERE pi.product_id = %s
                ORDER BY pi.ingredient_order
                """,
                (pid,),
            )
            st.subheader("Ingredient Label Order (`Product_Ingredients`)")
            if formula_rows:
                st.dataframe(pd.DataFrame(formula_rows), width="stretch", hide_index=True)

            # Action buttons: Archive / Reactivate / Test Delete (1451)
            col_a1, col_a2, col_a3 = st.columns(3)
            if selected_prod["is_active"]:
                if col_a1.button("Archive Product (is_active = 0)", key=f"arch_prod_{pid}"):
                    conn = None
                    cursor = None
                    try:
                        conn = get_connection(autocommit=False)
                        cursor = conn.cursor()
                        cursor.execute("UPDATE Products SET is_active = 0 WHERE product_id = %s", (pid,))
                        conn.commit()
                        set_flash("Product archived (soft-deleted per BR-09).")
                        st.rerun()
                    except MySQLError as err:
                        if conn:
                            conn.rollback()
                        st.error(format_mysql_error(err))
                    finally:
                        if cursor:
                            cursor.close()
                        if conn and conn.is_connected():
                            conn.close()
            else:
                if col_a1.button("Reactivate Product (is_active = 1)", key=f"react_prod_{pid}"):
                    conn = None
                    cursor = None
                    try:
                        conn = get_connection(autocommit=False)
                        cursor = conn.cursor()
                        cursor.execute("UPDATE Products SET is_active = 1 WHERE product_id = %s", (pid,))
                        conn.commit()
                        set_flash("Product reactivated.")
                        st.rerun()
                    except MySQLError as err:
                        if conn:
                            conn.rollback()
                        st.error(format_mysql_error(err))
                    finally:
                        if cursor:
                            cursor.close()
                        if conn and conn.is_connected():
                            conn.close()

            if col_a2.button("Try Hard Delete (1451)", key=f"del_prod_{pid}"):
                conn = None
                cursor = None
                try:
                    conn = get_connection(autocommit=False)
                    cursor = conn.cursor()
                    cursor.execute("DELETE FROM Products WHERE product_id = %s", (pid,))
                    conn.commit()
                    set_flash("Product deleted.")
                    st.rerun()
                except MySQLError as err:
                    if conn:
                        conn.rollback()
                    st.error(format_mysql_error(err))
                finally:
                    if cursor:
                        cursor.close()
                    if conn and conn.is_connected():
                        conn.close()

            # Manage formula ingredients (tests trigger trg_pi_keep_last_ingredient -> errno 1644)
            with st.expander("Edit Ingredients of Selected Product (tests BR-02 trigger on last ingredient)"):
                all_active_ing = run_select(
                    "SELECT ingredient_id, inci_name FROM Ingredients WHERE is_active = 1 ORDER BY inci_name"
                )
                ing_options = {f"{i['inci_name']} (#{i['ingredient_id']})": i["ingredient_id"] for i in all_active_ing}
                next_order = (max(r["ingredient_order"] for r in formula_rows) + 1) if formula_rows else 1

                c_add, c_rem = st.columns(2)
                with c_add:
                    st.markdown("**Add Ingredient to Product**")
                    with st.form(f"add_pi_form_{pid}"):
                        chosen_ing = st.selectbox("Ingredient", list(ing_options.keys())) if ing_options else None
                        chosen_order = st.number_input("Label Order (>= 1)", min_value=0, value=int(next_order), step=1)
                        add_pi_btn = st.form_submit_button("Add Ingredient")
                    if add_pi_btn and chosen_ing:
                        conn = None
                        cursor = None
                        try:
                            conn = get_connection(autocommit=False)
                            cursor = conn.cursor()
                            cursor.execute(
                                """
                                INSERT INTO Product_Ingredients (product_id, ingredient_id, ingredient_order)
                                VALUES (%s, %s, %s)
                                """,
                                (pid, ing_options[chosen_ing], int(chosen_order)),
                            )
                            conn.commit()
                            set_flash("Ingredient added to product.")
                            st.rerun()
                        except MySQLError as err:
                            if conn:
                                conn.rollback()
                            st.error(format_mysql_error(err))
                        finally:
                            if cursor:
                                cursor.close()
                            if conn and conn.is_connected():
                                conn.close()

                with c_rem:
                    st.markdown("**Remove Ingredient from Product**")
                    if formula_rows:
                        rem_options = {
                            f"Order {r['ingredient_order']}: {r['inci_name']}": r["ingredient_id"]
                            for r in formula_rows
                        }
                        with st.form(f"rem_pi_form_{pid}"):
                            rem_label = st.selectbox("Ingredient to Remove", list(rem_options.keys()))
                            rem_pi_btn = st.form_submit_button("Remove Ingredient")
                        if rem_pi_btn:
                            conn = None
                            cursor = None
                            try:
                                conn = get_connection(autocommit=False)
                                cursor = conn.cursor()
                                cursor.execute(
                                    """
                                    DELETE FROM Product_Ingredients
                                    WHERE product_id = %s AND ingredient_id = %s
                                    """,
                                    (pid, rem_options[rem_label]),
                                )
                                conn.commit()
                                set_flash("Ingredient removed from product.")
                                st.rerun()
                            except MySQLError as err:
                                if conn:
                                    conn.rollback()
                                # If this was the last ingredient, trg_pi_keep_last_ingredient raises 1644 / 45000
                                st.error(format_mysql_error(err))
                            finally:
                                if cursor:
                                    cursor.close()
                                if conn and conn.is_connected():
                                    conn.close()

    # --- Tab B: Add New Product + Ingredients in One Transaction (BR-02) ---
    with tab_add:
        st.subheader("Add New Product with Ingredients (Single Transaction — BR-02)")
        try:
            active_ingredients = run_select(
                "SELECT ingredient_id, inci_name, risk_level FROM Ingredients WHERE is_active = 1 ORDER BY inci_name"
            )
        except MySQLError as err:
            st.error(format_mysql_error(err))
            active_ingredients = []

        ing_label_map = {
            f"{row['inci_name']} ({row['risk_level']})": row["ingredient_id"]
            for row in active_ingredients
        }

        with st.form("add_product_form"):
            brand_name = st.text_input("Brand Name")
            product_name = st.text_input("Product Name")
            category = st.selectbox("Category", PRODUCT_CATEGORIES)
            target_skin = st.selectbox("Target Skin Type", ["All (NULL)"] + SKIN_TYPES)
            selected_ings = st.multiselect(
                "Select Ingredients in Label Order (at least 1 required — BR-02)",
                options=list(ing_label_map.keys()),
            )
            submit_prod = st.form_submit_button("Create Product")

        if submit_prod:
            if not brand_name.strip() or not product_name.strip():
                st.warning("Brand name and product name are required.")
            elif not selected_ings:
                st.error("A product must have at least one ingredient (BR-02).")
            else:
                conn = None
                cursor = None
                try:
                    conn = get_connection(autocommit=False)
                    conn.start_transaction()
                    cursor = conn.cursor()
                    target_val = None if target_skin.startswith("All") else target_skin
                    cursor.execute(
                        """
                        INSERT INTO Products (brand_name, product_name, category, target_skin_type, is_active)
                        VALUES (%s, %s, %s, %s, 1)
                        """,
                        (brand_name.strip(), product_name.strip(), category, target_val),
                    )
                    new_product_id = cursor.lastrowid
                    for order_idx, ing_label in enumerate(selected_ings, start=1):
                        cursor.execute(
                            """
                            INSERT INTO Product_Ingredients (product_id, ingredient_id, ingredient_order)
                            VALUES (%s, %s, %s)
                            """,
                            (new_product_id, ing_label_map[ing_label], order_idx),
                        )
                    conn.commit()
                    set_flash(
                        f"Created product #{new_product_id} with {len(selected_ings)} ingredient(s) in one transaction."
                    )
                    st.rerun()
                except MySQLError as err:
                    if conn:
                        conn.rollback()
                    st.error(format_mysql_error(err))
                finally:
                    if cursor:
                        cursor.close()
                    if conn and conn.is_connected():
                        conn.close()

    # --- Tab C: Ingredients & Conflicts Reference ---
    with tab_ingredients:
        st.subheader("Ingredients (`Ingredients`)")
        try:
            ing_rows = run_select(
                """
                SELECT ingredient_id, inci_name, func_category, risk_level,
                       is_allergen, warning_note, is_active
                FROM Ingredients
                ORDER BY is_active DESC, inci_name
                """
            )
            if ing_rows:
                st.dataframe(pd.DataFrame(ing_rows), width="stretch", hide_index=True)
        except MySQLError as err:
            st.error(format_mysql_error(err))
            ing_rows = []

        with st.expander("Add or Archive Ingredient"):
            c_i1, c_i2 = st.columns(2)
            with c_i1:
                with st.form("add_ingredient_form"):
                    inci = st.text_input("INCI Name")
                    func_cat = st.text_input("Functional Category", placeholder="e.g. Humectant, Retinoid")
                    risk = st.selectbox("Risk Level", RISK_LEVELS)
                    allergen = st.checkbox("Is Allergen")
                    warn_note = st.text_input("Warning Note (optional)")
                    add_ing_btn = st.form_submit_button("Add Ingredient")
                if add_ing_btn and inci.strip():
                    conn = None
                    cursor = None
                    try:
                        conn = get_connection(autocommit=False)
                        cursor = conn.cursor()
                        cursor.execute(
                            """
                            INSERT INTO Ingredients
                                (inci_name, func_category, risk_level, is_allergen, warning_note, is_active)
                            VALUES (%s, %s, %s, %s, %s, 1)
                            """,
                            (
                                inci.strip(),
                                func_cat.strip() or None,
                                risk,
                                1 if allergen else 0,
                                warn_note.strip() or None,
                            ),
                        )
                        conn.commit()
                        set_flash("Ingredient added.")
                        st.rerun()
                    except MySQLError as err:
                        if conn:
                            conn.rollback()
                        st.error(format_mysql_error(err))
                    finally:
                        if cursor:
                            cursor.close()
                        if conn and conn.is_connected():
                            conn.close()

            with c_i2:
                if ing_rows:
                    toggle_map = {
                        f"#{r['ingredient_id']} {r['inci_name']} ({'Active' if r['is_active'] else 'Archived'})": r
                        for r in ing_rows
                    }
                    chosen_ing_row = toggle_map[st.selectbox("Select Ingredient", list(toggle_map.keys()))]
                    new_flag = 0 if chosen_ing_row["is_active"] else 1
                    btn_label = "Archive Ingredient (is_active = 0)" if new_flag == 0 else "Reactivate Ingredient"
                    if st.button(btn_label, key="toggle_ing_active"):
                        conn = None
                        cursor = None
                        try:
                            conn = get_connection(autocommit=False)
                            cursor = conn.cursor()
                            cursor.execute(
                                "UPDATE Ingredients SET is_active = %s WHERE ingredient_id = %s",
                                (new_flag, chosen_ing_row["ingredient_id"]),
                            )
                            conn.commit()
                            set_flash("Ingredient status updated (BR-09).")
                            st.rerun()
                        except MySQLError as err:
                            if conn:
                                conn.rollback()
                            st.error(format_mysql_error(err))
                        finally:
                            if cursor:
                                cursor.close()
                            if conn and conn.is_connected():
                                conn.close()

        st.subheader("Known Active Ingredient Conflicts (`Ingredient_Conflicts`)")
        try:
            conflicts = run_select(
                """
                SELECT ic.conflict_id, ic.ing_a_id, ia.inci_name AS ingredient_a,
                       ic.ing_b_id, ib.inci_name AS ingredient_b,
                       ic.severity, ic.conflict_reason
                FROM Ingredient_Conflicts ic
                JOIN Ingredients ia ON ia.ingredient_id = ic.ing_a_id
                JOIN Ingredients ib ON ib.ingredient_id = ic.ing_b_id
                ORDER BY FIELD(ic.severity, 'High', 'Medium', 'Low'), ic.conflict_id
                """
            )
            if conflicts:
                st.dataframe(
                    pd.DataFrame(conflicts)[
                        ["conflict_id", "ingredient_a", "ingredient_b", "severity", "conflict_reason"]
                    ],
                    width="stretch",
                    hide_index=True,
                )
        except MySQLError as err:
            st.error(format_mysql_error(err))
            conflicts = []

        with st.expander("Add or Remove Ingredient Conflict"):
            c_cf1, c_cf2 = st.columns(2)
            with c_cf1:
                if ing_rows:
                    ing_c_map = {f"#{r['ingredient_id']} {r['inci_name']}": r["ingredient_id"] for r in ing_rows}
                    with st.form("add_conflict_form"):
                        first_ing = st.selectbox("First Ingredient", list(ing_c_map.keys()), key="cf_ing1")
                        second_ing = st.selectbox("Second Ingredient", list(ing_c_map.keys()), key="cf_ing2")
                        cf_sev = st.selectbox("Severity", RISK_LEVELS)
                        cf_reason = st.text_input("Conflict Reason", placeholder="e.g. Increases skin irritation")
                        add_cf_btn = st.form_submit_button("Add Conflict")
                    if add_cf_btn and cf_reason.strip():
                        id1 = ing_c_map[first_ing]
                        id2 = ing_c_map[second_ing]
                        # Normalize order so ing_a_id < ing_b_id when distinct; if identical, MySQL CHECK 3819 catches it
                        ing_a, ing_b = (min(id1, id2), max(id1, id2))
                        conn = None
                        cursor = None
                        try:
                            conn = get_connection(autocommit=False)
                            cursor = conn.cursor()
                            cursor.execute(
                                """
                                INSERT INTO Ingredient_Conflicts (ing_a_id, ing_b_id, severity, conflict_reason)
                                VALUES (%s, %s, %s, %s)
                                """,
                                (ing_a, ing_b, cf_sev, cf_reason.strip()),
                            )
                            conn.commit()
                            set_flash("Ingredient conflict added.")
                            st.rerun()
                        except MySQLError as err:
                            if conn:
                                conn.rollback()
                            st.error(format_mysql_error(err))
                        finally:
                            if cursor:
                                cursor.close()
                            if conn and conn.is_connected():
                                conn.close()

            with c_cf2:
                if conflicts:
                    cf_del_map = {
                        f"#{c['conflict_id']}: {c['ingredient_a']} + {c['ingredient_b']} ({c['severity']})": c["conflict_id"]
                        for c in conflicts
                    }
                    chosen_cf_id = cf_del_map[st.selectbox("Select Conflict to Delete", list(cf_del_map.keys()))]
                    if st.button("Delete Conflict", key="del_cf_btn"):
                        conn = None
                        cursor = None
                        try:
                            conn = get_connection(autocommit=False)
                            cursor = conn.cursor()
                            cursor.execute(
                                "DELETE FROM Ingredient_Conflicts WHERE conflict_id = %s",
                                (chosen_cf_id,),
                            )
                            conn.commit()
                            set_flash("Conflict removed.")
                            st.rerun()
                        except MySQLError as err:
                            if conn:
                                conn.rollback()
                            st.error(format_mysql_error(err))
                        finally:
                            if cursor:
                                cursor.close()
                            if conn and conn.is_connected():
                                conn.close()


# ---------------------------------------------------------------------------
# Screen 3: My Routines (Routines, Routine_Steps, v_routine_step_count, v_routine_conflicts)
# ---------------------------------------------------------------------------

def render_routines_screen():
    st.header("3. My Routines & Steps")
    st.caption(
        "Manages `Routines` and `Routine_Steps`. Adding a step locks the routine with "
        "`SELECT ... FOR UPDATE` (BR-04) and checks `v_routine_conflicts` (BR-06)."
    )
    if not require_login():
        return

    user_id = st.session_state["user"]["user_id"]

    # Create a new routine
    with st.expander("Create New Routine"):
        with st.form("create_routine_form"):
            r_name = st.text_input("Routine Name", placeholder="e.g. Winter Evening Routine")
            r_tod = st.selectbox("Time of Day", TIME_OF_DAY_OPTIONS)
            c_d1, c_d2 = st.columns(2)
            r_start = c_d1.date_input("Start Date", value=date.today())
            has_end = c_d2.checkbox("Set End Date", value=False)
            r_end_input = c_d2.date_input("End Date (used only if checkbox is checked)", value=date.today())
            create_btn = st.form_submit_button("Create Routine")

        if create_btn:
            r_end = r_end_input if has_end else None
            if not r_name.strip():
                st.warning("Routine name is required.")
            else:
                conn = None
                cursor = None
                try:
                    conn = get_connection(autocommit=False)
                    cursor = conn.cursor()
                    cursor.execute(
                        """
                        INSERT INTO Routines (user_id, routine_name, time_of_day, start_date, end_date, is_active)
                        VALUES (%s, %s, %s, %s, %s, 1)
                        """,
                        (user_id, r_name.strip(), r_tod, r_start, r_end),
                    )
                    conn.commit()
                    set_flash("Routine created.")
                    st.rerun()
                except MySQLError as err:
                    if conn:
                        conn.rollback()
                    st.error(format_mysql_error(err))
                finally:
                    if cursor:
                        cursor.close()
                    if conn and conn.is_connected():
                        conn.close()

    # Load current user's routines joined with Conger view v_routine_step_count
    try:
        routines = run_select(
            """
            SELECT
                r.routine_id,
                r.routine_name,
                r.time_of_day,
                r.start_date,
                r.end_date,
                r.is_active,
                COALESCE(v.step_count, 0) AS step_count
            FROM Routines r
            LEFT JOIN v_routine_step_count v ON v.routine_id = r.routine_id
            WHERE r.user_id = %s
            ORDER BY r.is_active DESC, r.routine_id DESC
            """,
            (user_id,),
        )
    except MySQLError as err:
        st.error(format_mysql_error(err))
        return

    if not routines:
        st.info("You have no routines yet. Use **Create New Routine** above.")
        return

    df_r = pd.DataFrame(routines)
    df_r["status"] = df_r["is_active"].map({1: "Active", 0: "Archived"})
    st.dataframe(
        df_r[["routine_id", "routine_name", "time_of_day", "start_date", "end_date", "step_count", "status"]],
        width="stretch",
        hide_index=True,
    )

    routine_map = {
        f"#{r['routine_id']} — {r['routine_name']} ({r['time_of_day']}, {r['step_count']}/10 steps, "
        f"{'Active' if r['is_active'] else 'Archived'})": r
        for r in routines
    }
    selected_r = routine_map[st.selectbox("Select Routine to Manage", list(routine_map.keys()))]
    rid = selected_r["routine_id"]

    # Edit / Archive / Delete Routine
    with st.expander("Edit, Archive, or Delete Selected Routine"):
        with st.form(f"edit_routine_{rid}"):
            edit_name = st.text_input("Routine Name", value=selected_r["routine_name"])
            edit_tod = st.selectbox(
                "Time of Day",
                TIME_OF_DAY_OPTIONS,
                index=TIME_OF_DAY_OPTIONS.index(selected_r["time_of_day"]),
            )
            c_ed1, c_ed2 = st.columns(2)
            edit_start = c_ed1.date_input("Start Date", value=selected_r["start_date"])
            use_end_edit = c_ed2.checkbox("Has End Date", value=selected_r["end_date"] is not None)
            default_end = selected_r["end_date"] or selected_r["start_date"]
            edit_end_input = c_ed2.date_input("End Date (used only if checkbox is checked)", value=default_end)
            save_r_btn = st.form_submit_button("Save Changes")

        if save_r_btn:
            edit_end = edit_end_input if use_end_edit else None
            conn = None
            cursor = None
            try:
                conn = get_connection(autocommit=False)
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE Routines
                    SET routine_name = %s, time_of_day = %s, start_date = %s, end_date = %s
                    WHERE routine_id = %s AND user_id = %s
                    """,
                    (edit_name.strip(), edit_tod, edit_start, edit_end, rid, user_id),
                )
                conn.commit()
                set_flash("Routine updated.")
                st.rerun()
            except MySQLError as err:
                if conn:
                    conn.rollback()
                st.error(format_mysql_error(err))
            finally:
                if cursor:
                    cursor.close()
                if conn and conn.is_connected():
                    conn.close()

        c_btn1, c_btn2 = st.columns(2)
        next_active = 0 if selected_r["is_active"] else 1
        arch_text = "Archive Routine (is_active = 0)" if next_active == 0 else "Reactivate Routine (is_active = 1)"
        if c_btn1.button(arch_text, key=f"arch_r_{rid}"):
            conn = None
            cursor = None
            try:
                conn = get_connection(autocommit=False)
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE Routines SET is_active = %s WHERE routine_id = %s AND user_id = %s",
                    (next_active, rid, user_id),
                )
                conn.commit()
                set_flash("Routine status updated.")
                st.rerun()
            except MySQLError as err:
                if conn:
                    conn.rollback()
                st.error(format_mysql_error(err))
            finally:
                if cursor:
                    cursor.close()
                if conn and conn.is_connected():
                    conn.close()

        # Deleting a routine with Skin_Logs raises MySQL 1451 (ON DELETE RESTRICT) -> suggest archiving
        if c_btn2.button("Delete Routine", key=f"del_r_{rid}"):
            conn = None
            cursor = None
            try:
                conn = get_connection(autocommit=False)
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM Routines WHERE routine_id = %s AND user_id = %s",
                    (rid, user_id),
                )
                conn.commit()
                set_flash("Routine deleted (its steps were automatically removed via ON DELETE CASCADE).")
                st.rerun()
            except MySQLError as err:
                if conn:
                    conn.rollback()
                st.error(format_mysql_error(err))
            finally:
                if cursor:
                    cursor.close()
                if conn and conn.is_connected():
                    conn.close()

    # Show current steps in this routine
    st.subheader(f"Steps in '{selected_r['routine_name']}' ({selected_r['step_count']}/10)")
    steps = run_select(
        """
        SELECT rs.step_id, rs.step_order, p.product_id, p.brand_name, p.product_name,
               p.category, rs.usage_note
        FROM Routine_Steps rs
        JOIN Products p ON p.product_id = rs.product_id
        WHERE rs.routine_id = %s
        ORDER BY rs.step_order
        """,
        (rid,),
    )
    if steps:
        st.dataframe(pd.DataFrame(steps), width="stretch", hide_index=True)
    else:
        st.info("No steps in this routine yet.")

    # Show existing conflicts from v_routine_conflicts (BR-06)
    routine_conflicts = run_select(
        """
        SELECT product_a_name, product_b_name, ingredient_a, ingredient_b, severity, conflict_reason
        FROM v_routine_conflicts
        WHERE routine_id = %s
        ORDER BY FIELD(severity, 'High', 'Medium', 'Low')
        """,
        (rid,),
    )
    if routine_conflicts:
        st.subheader("Active Ingredient Conflicts in This Routine (`v_routine_conflicts`)")
        for c in routine_conflicts:
            msg = (
                f"**[{c['severity']} Conflict]** `{c['product_a_name']}` + `{c['product_b_name']}` — "
                f"conflicting ingredients: `{c['ingredient_a']}` & `{c['ingredient_b']}` — {c['conflict_reason']}"
            )
            if c["severity"] == "High":
                st.error(msg)
            elif c["severity"] == "Medium":
                st.warning(msg)
            else:
                st.info(msg)
    else:
        st.success("No active ingredient conflicts detected in `v_routine_conflicts` for this routine.")

    # Add a step with pre-add conflict preview + FOR UPDATE transaction
    st.subheader("Add Step to Routine")
    active_products = run_select(
        """
        SELECT product_id, brand_name, product_name, category
        FROM Products
        WHERE is_active = 1
        ORDER BY brand_name, product_name
        """
    )
    if active_products:
        prod_choices = {
            f"#{p['product_id']} — {p['brand_name']} {p['product_name']} ({p['category']})": p["product_id"]
            for p in active_products
        }
        chosen_prod_label = st.selectbox("Choose Product to Add", list(prod_choices.keys()), key=f"add_step_p_{rid}")
        chosen_pid = prod_choices[chosen_prod_label]

        # Pre-add conflict check against products already in this routine (BR-06)
        preview_conflicts = run_select(
            """
            SELECT DISTINCT
                p_ex.product_name AS existing_product,
                i_new.inci_name AS candidate_ingredient,
                i_ex.inci_name AS existing_ingredient,
                ic.severity,
                ic.conflict_reason
            FROM Routine_Steps rs
            JOIN Products p_ex ON p_ex.product_id = rs.product_id
            JOIN Product_Ingredients pi_ex ON pi_ex.product_id = rs.product_id
            JOIN Product_Ingredients pi_new ON pi_new.product_id = %s
            JOIN Ingredient_Conflicts ic
              ON ic.ing_a_id = LEAST(pi_ex.ingredient_id, pi_new.ingredient_id)
             AND ic.ing_b_id = GREATEST(pi_ex.ingredient_id, pi_new.ingredient_id)
            JOIN Ingredients i_ex ON i_ex.ingredient_id = pi_ex.ingredient_id
            JOIN Ingredients i_new ON i_new.ingredient_id = pi_new.ingredient_id
            WHERE rs.routine_id = %s
              AND rs.product_id <> %s
            ORDER BY FIELD(ic.severity, 'High', 'Medium', 'Low')
            """,
            (chosen_pid, rid, chosen_pid),
        )
        if preview_conflicts:
            st.warning("Conflict preview before adding this product (BR-06):")
            for pc in preview_conflicts:
                preview_msg = (
                    f"**[{pc['severity']}]** `{pc['candidate_ingredient']}` conflicts with "
                    f"`{pc['existing_ingredient']}` in **{pc['existing_product']}**: {pc['conflict_reason']}"
                )
                if pc["severity"] == "High":
                    st.error(preview_msg)
                else:
                    st.warning(preview_msg)

        used_orders = {s["step_order"] for s in steps}
        suggested_order = next((n for n in range(1, 11) if n not in used_orders), 10)

        with st.form(f"add_step_form_{rid}"):
            step_order = st.number_input(
                "Step Order (1–10; entering 11 tests MySQL CHECK 3819)",
                min_value=1,
                max_value=15,
                value=int(suggested_order),
                step=1,
            )
            usage_note = st.text_input("Usage Note (optional)", placeholder="e.g. Apply 2 drops on damp skin")
            add_step_btn = st.form_submit_button("Add Step (Transactional FOR UPDATE)")

        if add_step_btn:
            conn = None
            cursor = None
            try:
                conn = get_connection(autocommit=False)
                conn.start_transaction()
                cursor = conn.cursor(dictionary=True)

                # Lock the parent routine row so concurrent inserts cannot exceed 10 steps (BR-04)
                cursor.execute(
                    "SELECT routine_id FROM Routines WHERE routine_id = %s AND user_id = %s FOR UPDATE",
                    (rid, user_id),
                )
                if cursor.fetchone() is None:
                    conn.rollback()
                    st.error("Routine not found.")
                else:
                    cursor.execute(
                        "SELECT COUNT(*) AS cnt FROM Routine_Steps WHERE routine_id = %s",
                        (rid,),
                    )
                    current_count = cursor.fetchone()["cnt"]
                    if current_count >= 10:
                        conn.rollback()
                        st.error("This routine already has 10 steps (maximum allowed by BR-04).")
                    else:
                        cursor.execute(
                            """
                            INSERT INTO Routine_Steps (routine_id, product_id, step_order, usage_note)
                            VALUES (%s, %s, %s, %s)
                            """,
                            (rid, chosen_pid, int(step_order), usage_note.strip() or None),
                        )
                        conn.commit()
                        set_flash(f"Added step {int(step_order)} to routine.")
                        st.rerun()
            except MySQLError as err:
                if conn:
                    conn.rollback()
                st.error(format_mysql_error(err))
            finally:
                if cursor:
                    cursor.close()
                if conn and conn.is_connected():
                    conn.close()

    # Update or remove an existing step
    if steps:
        st.subheader("Update or Remove Existing Step")
        step_choices = {
            f"Step {s['step_order']} — {s['brand_name']} {s['product_name']} (#{s['step_id']})": s
            for s in steps
        }
        chosen_step = step_choices[st.selectbox("Select Step", list(step_choices.keys()), key=f"mod_step_{rid}")]
        c_s1, c_s2 = st.columns(2)
        with c_s1:
            with st.form(f"upd_step_{chosen_step['step_id']}"):
                upd_order = st.number_input("New Step Order (1–10)", min_value=1, max_value=15, value=int(chosen_step["step_order"]))
                upd_note = st.text_input("Usage Note", value=chosen_step["usage_note"] or "")
                upd_step_btn = st.form_submit_button("Update Step")
            if upd_step_btn:
                conn = None
                cursor = None
                try:
                    conn = get_connection(autocommit=False)
                    cursor = conn.cursor()
                    cursor.execute(
                        "UPDATE Routine_Steps SET step_order = %s, usage_note = %s WHERE step_id = %s",
                        (int(upd_order), upd_note.strip() or None, chosen_step["step_id"]),
                    )
                    conn.commit()
                    set_flash("Step updated.")
                    st.rerun()
                except MySQLError as err:
                    if conn:
                        conn.rollback()
                    st.error(format_mysql_error(err))
                finally:
                    if cursor:
                        cursor.close()
                    if conn and conn.is_connected():
                        conn.close()
        with c_s2:
            st.write("")
            st.write("")
            if st.button("Remove Selected Step", key=f"rem_step_btn_{chosen_step['step_id']}"):
                conn = None
                cursor = None
                try:
                    conn = get_connection(autocommit=False)
                    cursor = conn.cursor()
                    cursor.execute("DELETE FROM Routine_Steps WHERE step_id = %s", (chosen_step["step_id"],))
                    conn.commit()
                    set_flash("Step removed from routine.")
                    st.rerun()
                except MySQLError as err:
                    if conn:
                        conn.rollback()
                    st.error(format_mysql_error(err))
                finally:
                    if cursor:
                        cursor.close()
                    if conn and conn.is_connected():
                        conn.close()


# ---------------------------------------------------------------------------
# Screen 4: Skin Log (Skin_Logs JOIN Routines — NO Skin_Logs.user_id!)
# ---------------------------------------------------------------------------

def render_skin_log_screen():
    st.header("4. Daily Skin Log")
    st.caption(
        "`Skin_Logs` has no `user_id` column (3NF). Your logs are retrieved via "
        "`JOIN Routines r ON r.routine_id = s.routine_id WHERE r.user_id = %s` (BR-08)."
    )
    if not require_login():
        return

    user_id = st.session_state["user"]["user_id"]

    try:
        user_routines = run_select(
            """
            SELECT routine_id, routine_name, time_of_day, is_active
            FROM Routines
            WHERE user_id = %s
            ORDER BY is_active DESC, routine_id
            """,
            (user_id,),
        )
    except MySQLError as err:
        st.error(format_mysql_error(err))
        return

    if not user_routines:
        st.info("Create a routine on the **My Routines** screen before adding skin logs.")
        return

    # Add a new skin log
    st.subheader("Add Daily Skin Log")
    r_options = {
        f"#{r['routine_id']} — {r['routine_name']} ({r['time_of_day']})": r["routine_id"]
        for r in user_routines
    }
    with st.form("add_skin_log_form"):
        selected_r_label = st.selectbox("Routine", list(r_options.keys()))
        log_dt = st.date_input("Log Date", value=date.today())
        c1, c2, c3 = st.columns(3)
        # Allow 0..6 so demo can also test MySQL CHECK (BETWEEN 1 AND 5) error 3819
        dryness = c1.number_input("Dryness (1–5)", min_value=0, max_value=6, value=2, step=1)
        redness = c2.number_input("Redness (1–5)", min_value=0, max_value=6, value=2, step=1)
        acne = c3.number_input("Acne (1–5)", min_value=0, max_value=6, value=2, step=1)
        obs_note = st.text_area("Observation Note (optional)", placeholder="e.g. Skin felt calm after evening routine")
        submit_log = st.form_submit_button("Save Skin Log")

    if submit_log:
        conn = None
        cursor = None
        try:
            conn = get_connection(autocommit=False)
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO Skin_Logs (routine_id, log_date, dryness_score, redness_score, acne_score, observation_note)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    r_options[selected_r_label],
                    log_dt,
                    int(dryness),
                    int(redness),
                    int(acne),
                    obs_note.strip() or None,
                ),
            )
            conn.commit()
            set_flash("Skin log saved to MySQL.")
            st.rerun()
        except MySQLError as err:
            if conn:
                conn.rollback()
            # Duplicate (routine_id, log_date) raises 1062; score outside 1..5 raises 3819
            st.error(format_mysql_error(err))
        finally:
            if cursor:
                cursor.close()
            if conn and conn.is_connected():
                conn.close()

    # List user's skin logs (joined through Routines)
    st.subheader("My Skin Log History")
    try:
        logs = run_select(
            """
            SELECT
                s.log_id,
                s.routine_id,
                r.routine_name,
                r.time_of_day,
                s.log_date,
                s.dryness_score,
                s.redness_score,
                s.acne_score,
                s.observation_note
            FROM Skin_Logs s
            JOIN Routines r ON r.routine_id = s.routine_id
            WHERE r.user_id = %s
            ORDER BY s.log_date DESC, s.log_id DESC
            """,
            (user_id,),
        )
    except MySQLError as err:
        st.error(format_mysql_error(err))
        return

    if not logs:
        st.info("No skin logs recorded yet.")
        return

    st.dataframe(pd.DataFrame(logs), width="stretch", hide_index=True)

    # Update or Delete an existing log
    st.subheader("Edit or Delete a Skin Log")
    log_map = {
        f"#{l['log_id']} — {l['log_date']} | {l['routine_name']} "
        f"(D:{l['dryness_score']} R:{l['redness_score']} A:{l['acne_score']})": l
        for l in logs
    }
    chosen_log = log_map[st.selectbox("Select Skin Log", list(log_map.keys()))]

    with st.form(f"edit_log_{chosen_log['log_id']}"):
        c1, c2, c3 = st.columns(3)
        e_dry = c1.number_input("Dryness (1–5)", min_value=0, max_value=6, value=int(chosen_log["dryness_score"]))
        e_red = c2.number_input("Redness (1–5)", min_value=0, max_value=6, value=int(chosen_log["redness_score"]))
        e_acne = c3.number_input("Acne (1–5)", min_value=0, max_value=6, value=int(chosen_log["acne_score"]))
        e_note = st.text_area("Observation Note", value=chosen_log["observation_note"] or "")
        upd_log_btn = st.form_submit_button("Update Log")

    if upd_log_btn:
        conn = None
        cursor = None
        try:
            conn = get_connection(autocommit=False)
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE Skin_Logs
                SET dryness_score = %s, redness_score = %s, acne_score = %s, observation_note = %s
                WHERE log_id = %s
                """,
                (int(e_dry), int(e_red), int(e_acne), e_note.strip() or None, chosen_log["log_id"]),
            )
            conn.commit()
            set_flash("Skin log updated.")
            st.rerun()
        except MySQLError as err:
            if conn:
                conn.rollback()
            st.error(format_mysql_error(err))
        finally:
            if cursor:
                cursor.close()
            if conn and conn.is_connected():
                conn.close()

    if st.button("Delete Selected Skin Log", key=f"del_log_{chosen_log['log_id']}"):
        conn = None
        cursor = None
        try:
            conn = get_connection(autocommit=False)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM Skin_Logs WHERE log_id = %s", (chosen_log["log_id"],))
            conn.commit()
            set_flash("Skin log deleted.")
            st.rerun()
        except MySQLError as err:
            if conn:
                conn.rollback()
            st.error(format_mysql_error(err))
        finally:
            if cursor:
                cursor.close()
            if conn and conn.is_connected():
                conn.close()


# ---------------------------------------------------------------------------
# Screen 5: KVKK Requests & Masked Users (KVKK_Requests, v_kvkk_requests, v_users_masked)
# ---------------------------------------------------------------------------

def render_kvkk_screen():
    st.header("5. KVKK Requests & Data Privacy")
    st.caption(
        "Uses `KVKK_Requests`, `v_kvkk_requests`, and `v_users_masked`. "
        "For gapless numbering (BR-12), the request_no range is locked first, then MAX + 1 is read "
        "inside a transaction (`FOR UPDATE`). Requests are never deleted; only their status changes."
    )
    st.info(
        "Data Minimization (KVKK): DermaTrack does **not** store national ID numbers (TC Kimlik No) "
        "or payment card details. Stored personal fields (name and email) are shown masked through `v_users_masked`."
    )

    user = st.session_state.get("user")

    # --- User Section: Submit and View Only Own KVKK Requests ---
    st.subheader("Submit a KVKK Request")
    if user is None:
        st.info("Log in on **Login & Sign-Up** to submit and view your own KVKK requests.")
    else:
        with st.form("kvkk_request_form"):
            req_type = st.selectbox(
                "Request Type",
                ["Access", "Delete"],
                help="'Access' = view my personal data; 'Delete' = request account and data erasure.",
            )
            submit_kvkk = st.form_submit_button("Submit KVKK Request (Gapless FOR UPDATE)")

        if submit_kvkk:
            conn = None
            cursor = None
            try:
                conn = get_connection(autocommit=False)
                conn.start_transaction()
                cursor = conn.cursor(dictionary=True)

                # Team standard gapless transaction (BR-12): the request_no range is locked first
                # so concurrent sessions wait in order instead of deadlocking (MySQL 1213), then MAX + 1 is read.
                cursor.execute(
                    "SELECT request_no FROM KVKK_Requests FORCE INDEX (uq_kvkk_request_no) "
                    "WHERE request_no >= 1 ORDER BY request_no FOR UPDATE"
                )
                cursor.fetchall()
                cursor.execute(
                    "SELECT COALESCE(MAX(request_no), 0) + 1 AS next_no FROM KVKK_Requests FOR UPDATE"
                )
                next_no = cursor.fetchone()["next_no"]
                cursor.execute(
                    """
                    INSERT INTO KVKK_Requests (request_no, user_id, request_type)
                    VALUES (%s, %s, %s)
                    """,
                    (next_no, user["user_id"], req_type),
                )
                new_req_id = cursor.lastrowid
                conn.commit()

                created = run_select(
                    "SELECT request_display_no FROM v_kvkk_requests WHERE request_id = %s",
                    (new_req_id,),
                )
                disp = created[0]["request_display_no"] if created else f"#{next_no}"
                set_flash(f"KVKK request created with gapless document number **{disp}**.")
                st.rerun()
            except MySQLError as err:
                if conn:
                    conn.rollback()
                st.error(format_mysql_error(err))
            finally:
                if cursor:
                    cursor.close()
                if conn and conn.is_connected():
                    conn.close()

        # User-scoped request list: each user can only see their own KVKK requests
        st.subheader("My KVKK Requests (`v_kvkk_requests`)")
        st.caption(
            f"Filtered by your account (`WHERE user_id = {user['user_id']}`). "
            "Regular users cannot view or erase other users' requests."
        )
        try:
            my_kvkk_rows = run_select(
                """
                SELECT request_id, request_display_no, request_type, request_date, status
                FROM v_kvkk_requests
                WHERE user_id = %s
                ORDER BY request_id DESC
                """,
                (user["user_id"],),
            )
            if my_kvkk_rows:
                st.dataframe(pd.DataFrame(my_kvkk_rows), width="stretch", hide_index=True)
            else:
                st.info("You have not submitted any KVKK requests yet.")
        except MySQLError as err:
            st.error(format_mysql_error(err))

    # --- Separate Administrative Section for Presentation / Compliance Demo ---
    st.divider()
    with st.expander("Data Officer Panel (demo)", expanded=False):
        st.caption(
            "Administrative view shown for lab demonstration. In production, only an authorized KVKK Data "
            "Officer can inspect all requests, verify sequence gaps, update status, or execute erasure."
        )

        # Gapless verification metrics (exact gap audit query from Part 2.3)
        try:
            gap_stats = run_select(
                """
                SELECT
                    COUNT(*) AS total_requests,
                    COALESCE(MAX(request_no), 0) AS max_no
                FROM KVKK_Requests
                """
            )[0]
            gap_rows = run_select(
                """
                SELECT k.request_no + 1 AS missing_no
                FROM KVKK_Requests k
                WHERE k.request_no < (SELECT MAX(request_no) FROM KVKK_Requests)
                  AND NOT EXISTS (
                      SELECT 1 FROM KVKK_Requests k2 WHERE k2.request_no = k.request_no + 1
                  )
                ORDER BY missing_no
                """
            )
            m1, m2, m3 = st.columns(3)
            m1.metric("Total KVKK Requests", gap_stats["total_requests"])
            m2.metric("Highest Sequence No.", gap_stats["max_no"])
            m3.metric("Sequence Gaps", len(gap_rows))
        except MySQLError as err:
            st.error(format_mysql_error(err))
            return

        # All KVKK requests (admin audit view — rows are never deleted)
        st.markdown("#### All KVKK Requests (`v_kvkk_requests`)")
        try:
            all_kvkk_rows = run_select(
                """
                SELECT request_id, request_display_no, user_id, request_type, request_date, status
                FROM v_kvkk_requests
                ORDER BY request_id DESC
                """
            )
        except MySQLError as err:
            st.error(format_mysql_error(err))
            all_kvkk_rows = []

        if all_kvkk_rows:
            st.dataframe(pd.DataFrame(all_kvkk_rows), width="stretch", hide_index=True)

            open_rows = [r for r in all_kvkk_rows if r["status"] == "Open"]
            if open_rows:
                st.markdown("#### Process Open Request (No Deletion Allowed)")
                req_map = {
                    f"{r['request_display_no']} — {r['request_type']} (User #{r['user_id'] if r['user_id'] is not None else 'Erased'})": r
                    for r in open_rows
                }
                chosen_req = req_map[st.selectbox("Select Open Request", list(req_map.keys()))]
                c_k1, c_k2 = st.columns(2)

                if c_k1.button("Mark as Completed", key=f"comp_kvkk_{chosen_req['request_id']}"):
                    conn = None
                    cursor = None
                    try:
                        conn = get_connection(autocommit=False)
                        cursor = conn.cursor()
                        cursor.execute(
                            "UPDATE KVKK_Requests SET status = 'Completed' WHERE request_id = %s",
                            (chosen_req["request_id"],),
                        )
                        conn.commit()
                        set_flash(f"{chosen_req['request_display_no']} marked as Completed.")
                        st.rerun()
                    except MySQLError as err:
                        if conn:
                            conn.rollback()
                        st.error(format_mysql_error(err))
                    finally:
                        if cursor:
                            cursor.close()
                        if conn and conn.is_connected():
                            conn.close()

                # For 'Access' requests, display the user's stored data from Users, Routines, and Skin_Logs (Part 2.2)
                if chosen_req["request_type"] == "Access" and chosen_req["user_id"] is not None:
                    if st.checkbox(
                        f"Inspect Stored Data for {chosen_req['request_display_no']} (Users, Routines, Skin_Logs)",
                        key=f"inspect_kvkk_{chosen_req['request_id']}",
                    ):
                        acc_uid = chosen_req["user_id"]
                        u_data = run_select(
                            "SELECT user_id, full_name, email, skin_type, created_at FROM Users WHERE user_id = %s",
                            (acc_uid,),
                        )
                        r_data = run_select(
                            "SELECT routine_id, routine_name, time_of_day, start_date, end_date, is_active FROM Routines WHERE user_id = %s",
                            (acc_uid,),
                        )
                        l_data = run_select(
                            """
                            SELECT s.log_id, s.routine_id, s.log_date, s.dryness_score,
                                   s.redness_score, s.acne_score, s.observation_note
                            FROM Skin_Logs s
                            JOIN Routines r ON r.routine_id = s.routine_id
                            WHERE r.user_id = %s
                            ORDER BY s.log_date DESC
                            """,
                            (acc_uid,),
                        )
                        st.markdown("**Users**")
                        st.dataframe(pd.DataFrame(u_data), width="stretch", hide_index=True)
                        st.markdown("**Routines**")
                        st.dataframe(pd.DataFrame(r_data), width="stretch", hide_index=True)
                        st.markdown("**Skin_Logs (via Routines)**")
                        st.dataframe(pd.DataFrame(l_data), width="stretch", hide_index=True)

                # For 'Delete' requests, support full KVKK erasure in one transaction (Section 6 / Part 2.2)
                if chosen_req["request_type"] == "Delete" and chosen_req["user_id"] is not None:
                    if c_k2.button(
                        "Complete & Erase User Data (Single Transaction)",
                        key=f"erase_kvkk_{chosen_req['request_id']}",
                    ):
                        target_uid = chosen_req["user_id"]
                        conn = None
                        cursor = None
                        try:
                            conn = get_connection(autocommit=False)
                            conn.start_transaction()
                            cursor = conn.cursor()
                            # 1. Remove user's skin logs (via Routines)
                            cursor.execute(
                                """
                                DELETE s FROM Skin_Logs s
                                JOIN Routines r ON r.routine_id = s.routine_id
                                WHERE r.user_id = %s
                                """,
                                (target_uid,),
                            )
                            # 2. Remove user's routines (Routine_Steps removed by ON DELETE CASCADE)
                            cursor.execute("DELETE FROM Routines WHERE user_id = %s", (target_uid,))
                            # 3. Mark KVKK request Completed
                            cursor.execute(
                                "UPDATE KVKK_Requests SET status = 'Completed' WHERE request_id = %s",
                                (chosen_req["request_id"],),
                            )
                            # 4. Delete user (User_Credentials CASCADE; KVKK_Requests.user_id becomes NULL)
                            cursor.execute("DELETE FROM Users WHERE user_id = %s", (target_uid,))
                            conn.commit()

                            if user and user["user_id"] == target_uid:
                                st.session_state["user"] = None
                            set_flash(
                                f"Completed {chosen_req['request_display_no']}: user data erased while keeping "
                                f"the KVKK audit record (user_id set to NULL)."
                            )
                            st.rerun()
                        except MySQLError as err:
                            if conn:
                                conn.rollback()
                            st.error(format_mysql_error(err))
                        finally:
                            if cursor:
                                cursor.close()
                            if conn and conn.is_connected():
                                conn.close()
        else:
            st.info("No KVKK requests yet.")

        # Masked user directory (v_users_masked)
        st.markdown("#### Masked User List (`v_users_masked`)")
        try:
            masked_users = run_select(
                "SELECT user_id, masked_name, masked_email, skin_type FROM v_users_masked ORDER BY user_id"
            )
            if masked_users:
                st.dataframe(pd.DataFrame(masked_users), width="stretch", hide_index=True)
        except MySQLError as err:
            st.error(format_mysql_error(err))


# ---------------------------------------------------------------------------
# Screen 6: Live Analytics Dashboard (Conger & Product Effect Views)
# ---------------------------------------------------------------------------

def render_dashboard_screen():
    st.header("6. Live Analytics Dashboard")
    st.caption(
        "All numbers and charts are computed live from MySQL views "
        "(`v_monthly_skin_avg`, `v_product_effect`, `v_routine_step_count`, `v_product_ingredient_stats`) — BR-10."
    )

    try:
        kpi_row = run_select(
            """
            SELECT
                (SELECT COUNT(*) FROM Users) AS users_cnt,
                (SELECT COUNT(*) FROM Products WHERE is_active = 1) AS active_products_cnt,
                (SELECT COUNT(*) FROM Routines WHERE is_active = 1) AS active_routines_cnt,
                (SELECT COUNT(*) FROM Skin_Logs) AS logs_cnt,
                (SELECT COUNT(*) FROM v_routine_conflicts) AS conflicts_cnt
            """
        )[0]
    except MySQLError as err:
        st.error(format_mysql_error(err))
        return

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Users", kpi_row["users_cnt"])
    k2.metric("Active Products", kpi_row["active_products_cnt"])
    k3.metric("Active Routines", kpi_row["active_routines_cnt"])
    k4.metric("Skin Logs", kpi_row["logs_cnt"])
    k5.metric("Routine Conflicts", kpi_row["conflicts_cnt"])

    # Chart 1: Monthly Skin Score Averages (v_monthly_skin_avg)
    st.subheader("Monthly Skin Score Averages (`v_monthly_skin_avg`)")
    user = st.session_state.get("user")
    only_mine = st.checkbox(
        "Filter monthly chart to my routines only",
        value=bool(user),
        disabled=(user is None),
    )

    try:
        if only_mine and user:
            monthly_rows = run_select(
                """
                SELECT user_id, routine_id, log_month, log_count,
                       avg_dryness, avg_redness, avg_acne
                FROM v_monthly_skin_avg
                WHERE user_id = %s
                ORDER BY log_month, routine_id
                """,
                (user["user_id"],),
            )
        else:
            monthly_rows = run_select(
                """
                SELECT user_id, routine_id, log_month, log_count,
                       avg_dryness, avg_redness, avg_acne
                FROM v_monthly_skin_avg
                ORDER BY log_month, user_id, routine_id
                """
            )

        if monthly_rows:
            df_m = pd.DataFrame(monthly_rows)
            for col in ("avg_dryness", "avg_redness", "avg_acne"):
                df_m[col] = pd.to_numeric(df_m[col], errors="coerce")
            chart_m = df_m.groupby("log_month", as_index=True)[["avg_dryness", "avg_redness", "avg_acne"]].mean()
            st.line_chart(chart_m)
            st.dataframe(df_m, width="stretch", hide_index=True)
        else:
            st.info("No monthly skin log averages available for this filter.")
    except MySQLError as err:
        st.error(format_mysql_error(err))

    # Chart 2: Product Effect on Skin (v_product_effect)
    st.subheader("Product Effect Overview (`v_product_effect`)")
    st.caption(
        "Average skin scores for routines containing each product (shows association across logs, not medical causation)."
    )
    try:
        effect_rows = run_select(
            """
            SELECT product_id, product_name, log_count, avg_dryness, avg_redness, avg_acne
            FROM v_product_effect
            ORDER BY log_count DESC, product_name
            """
        )
        if effect_rows:
            df_eff = pd.DataFrame(effect_rows)
            for col in ("avg_dryness", "avg_redness", "avg_acne"):
                df_eff[col] = pd.to_numeric(df_eff[col], errors="coerce")
            df_eff["label"] = df_eff.apply(lambda r: f"#{r['product_id']} {r['product_name']}", axis=1)
            df_eff_chart = df_eff[df_eff["log_count"] > 0]
            if not df_eff_chart.empty:
                st.bar_chart(df_eff_chart.set_index("label")[["avg_dryness", "avg_redness", "avg_acne"]])
            st.dataframe(
                df_eff[["product_id", "product_name", "log_count", "avg_dryness", "avg_redness", "avg_acne"]],
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No product effect rows yet (add routine steps and skin logs).")
    except MySQLError as err:
        st.error(format_mysql_error(err))

    # Chart 3: Steps per Routine (v_routine_step_count)
    st.subheader("Steps per Routine (`v_routine_step_count`)")
    try:
        step_rows = run_select(
            """
            SELECT routine_id, routine_name, user_id, step_count
            FROM v_routine_step_count
            ORDER BY step_count DESC, routine_id
            """
        )
        if step_rows:
            df_steps = pd.DataFrame(step_rows)
            df_steps["step_count"] = pd.to_numeric(df_steps["step_count"], errors="coerce")
            df_steps["label"] = df_steps.apply(
                lambda r: f"#{r['routine_id']} {r['routine_name']}", axis=1
            )
            st.bar_chart(df_steps.set_index("label")[["step_count"]])
            st.dataframe(df_steps[["routine_id", "routine_name", "user_id", "step_count"]], width="stretch", hide_index=True)
        else:
            st.info("No routines found.")
    except MySQLError as err:
        st.error(format_mysql_error(err))

    # Table 4: Product Ingredient Stats (v_product_ingredient_stats)
    st.subheader("Product Ingredient & Allergen Counts (`v_product_ingredient_stats`)")
    try:
        prod_stats = run_select(
            """
            SELECT product_id, brand_name, product_name, ingredient_count, allergen_count, high_risk_count
            FROM v_product_ingredient_stats
            ORDER BY high_risk_count DESC, allergen_count DESC, ingredient_count DESC
            """
        )
        if prod_stats:
            st.dataframe(pd.DataFrame(prod_stats), width="stretch", hide_index=True)
    except MySQLError as err:
        st.error(format_mysql_error(err))


# ---------------------------------------------------------------------------
# Main Navigation Shell
# ---------------------------------------------------------------------------

def main():
    st.set_page_config(page_title="DermaTrack — Skincare DB App", layout="wide")

    if "user" not in st.session_state:
        st.session_state["user"] = None

    st.sidebar.title("DermaTrack")
    st.sidebar.caption("CEN3007 Database Systems I — Squad 17")

    # Live MySQL connection badge
    try:
        info = check_db_status()
        if info:
            st.sidebar.success(f"MySQL Connected: `{info['db_name']}` ({info['version']})")
    except MySQLError as err:
        st.sidebar.error("MySQL Connection Failed")
        st.error(format_mysql_error(err))
        st.stop()

    user = st.session_state.get("user")
    if user:
        st.sidebar.markdown(
            f"**Logged in:** {user['full_name']}  \n"
            f"`{user['email']}`  \n"
            f"Skin type: **{user['skin_type']}**"
        )
        if st.sidebar.button("Log Out", key="sidebar_logout"):
            st.session_state["user"] = None
            set_flash("Logged out.", level="info")
            st.rerun()
    else:
        st.sidebar.info("Not logged in")

    page = st.sidebar.radio(
        "Navigation",
        [
            "1. Login & Sign-Up",
            "2. Products & Alerts",
            "3. My Routines",
            "4. Skin Log",
            "5. KVKK & Privacy",
            "6. Dashboard",
        ],
    )

    # Display and clear any flash message saved before st.rerun()
    show_flash()

    if page == "1. Login & Sign-Up":
        render_login_screen()
    elif page == "2. Products & Alerts":
        render_products_screen()
    elif page == "3. My Routines":
        render_routines_screen()
    elif page == "4. Skin Log":
        render_skin_log_screen()
    elif page == "5. KVKK & Privacy":
        render_kvkk_screen()
    elif page == "6. Dashboard":
        render_dashboard_screen()


if __name__ == "__main__":
    main()
