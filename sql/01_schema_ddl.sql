-- DermaTrack | CEN3007 Database Systems I | Lab 3
-- Master DDL: 10 tables, 1 trigger, 8 views (MySQL 8 / InnoDB)
-- Sudenaz Karaduman, Database Designer (23091390070)
-- Run this script FIRST. It recreates the database and removes existing data.

DROP DATABASE IF EXISTS dermatrack;
CREATE DATABASE dermatrack
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;
USE dermatrack;

-- BR-01: registered users, unique email and valid skin type.
CREATE TABLE Users (
    user_id INT AUTO_INCREMENT,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL,
    skin_type VARCHAR(20) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id),
    CONSTRAINT uq_users_email UNIQUE (email),
    CONSTRAINT chk_users_skin_type
        CHECK (skin_type IN ('Oily', 'Dry', 'Combination', 'Sensitive', 'Normal'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- BR-11: one credential row at most per user (PK = FK); registration
-- creates both rows in one transaction to ensure one credential per user.
CREATE TABLE User_Credentials (
    user_id INT NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    last_login DATETIME NULL,
    PRIMARY KEY (user_id),
    CONSTRAINT fk_credentials_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- BR-02 / BR-09: product catalog, with archiving instead of physical deletion.
CREATE TABLE Products (
    product_id INT AUTO_INCREMENT,
    brand_name VARCHAR(100) NOT NULL,
    product_name VARCHAR(150) NOT NULL,
    category VARCHAR(50) NOT NULL,
    target_skin_type VARCHAR(20) NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    PRIMARY KEY (product_id),
    CONSTRAINT chk_products_skin_type
        CHECK (target_skin_type IS NULL OR
               target_skin_type IN ('Oily', 'Dry', 'Combination', 'Sensitive', 'Normal'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- BR-03 / BR-07: normalized ingredient catalog and allergen flags.
CREATE TABLE Ingredients (
    ingredient_id INT AUTO_INCREMENT,
    inci_name VARCHAR(150) NOT NULL,
    func_category VARCHAR(60) NULL,
    risk_level VARCHAR(10) NOT NULL,
    is_allergen TINYINT(1) NOT NULL DEFAULT 0,
    warning_note VARCHAR(255) NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    PRIMARY KEY (ingredient_id),
    CONSTRAINT uq_ingredients_inci_name UNIQUE (inci_name),
    CONSTRAINT chk_ingredients_risk_level
        CHECK (risk_level IN ('Low', 'Medium', 'High'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- BR-02: Products M:N Ingredients, with a unique label position per product.
CREATE TABLE Product_Ingredients (
    product_id INT NOT NULL,
    ingredient_id INT NOT NULL,
    ingredient_order SMALLINT NOT NULL,
    PRIMARY KEY (product_id, ingredient_id),
    CONSTRAINT uq_pi_label_order UNIQUE (product_id, ingredient_order),
    CONSTRAINT chk_pi_ingredient_order CHECK (ingredient_order >= 1),
    CONSTRAINT fk_pi_product FOREIGN KEY (product_id)
        REFERENCES Products (product_id) ON DELETE RESTRICT,
    CONSTRAINT fk_pi_ingredient FOREIGN KEY (ingredient_id)
        REFERENCES Ingredients (ingredient_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- BR-06: symmetric conflict pairs are stored once, smaller ID first.
CREATE TABLE Ingredient_Conflicts (
    conflict_id INT AUTO_INCREMENT,
    ing_a_id INT NOT NULL,
    ing_b_id INT NOT NULL,
    severity VARCHAR(10) NOT NULL,
    conflict_reason VARCHAR(255) NOT NULL,
    PRIMARY KEY (conflict_id),
    CONSTRAINT uq_conflicts_pair UNIQUE (ing_a_id, ing_b_id),
    CONSTRAINT chk_conflicts_order CHECK (ing_a_id < ing_b_id),
    CONSTRAINT chk_conflicts_severity
        CHECK (severity IN ('Low', 'Medium', 'High')),
    CONSTRAINT fk_conflicts_ing_a FOREIGN KEY (ing_a_id)
        REFERENCES Ingredients (ingredient_id) ON DELETE RESTRICT,
    CONSTRAINT fk_conflicts_ing_b FOREIGN KEY (ing_b_id)
        REFERENCES Ingredients (ingredient_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- BR-01 / BR-04 / BR-09: scheduled routines belong to registered users.
CREATE TABLE Routines (
    routine_id INT AUTO_INCREMENT,
    user_id INT NOT NULL,
    routine_name VARCHAR(100) NOT NULL,
    time_of_day VARCHAR(10) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    PRIMARY KEY (routine_id),
    CONSTRAINT chk_routines_time_of_day
        CHECK (time_of_day IN ('AM', 'PM', 'WEEKLY')),
    CONSTRAINT chk_routines_dates
        CHECK (end_date IS NULL OR end_date >= start_date),
    CONSTRAINT fk_routines_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- BR-04 / BR-05: Routines M:N Products, with at most 10 ordered slots.
CREATE TABLE Routine_Steps (
    step_id INT AUTO_INCREMENT,
    routine_id INT NOT NULL,
    product_id INT NOT NULL,
    step_order SMALLINT NOT NULL,
    usage_note VARCHAR(200) NULL,
    PRIMARY KEY (step_id),
    CONSTRAINT uq_steps_position UNIQUE (routine_id, step_order),
    CONSTRAINT uq_steps_product UNIQUE (routine_id, product_id),
    CONSTRAINT chk_steps_order CHECK (step_order BETWEEN 1 AND 10),
    CONSTRAINT fk_steps_routine FOREIGN KEY (routine_id)
        REFERENCES Routines (routine_id) ON DELETE CASCADE,
    CONSTRAINT fk_steps_product FOREIGN KEY (product_id)
        REFERENCES Products (product_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- BR-08: one log per routine and date; user is reached through Routines.
CREATE TABLE Skin_Logs (
    log_id INT AUTO_INCREMENT,
    routine_id INT NOT NULL,
    log_date DATE NOT NULL,
    dryness_score SMALLINT NOT NULL,
    redness_score SMALLINT NOT NULL,
    acne_score SMALLINT NOT NULL,
    observation_note TEXT NULL,
    PRIMARY KEY (log_id),
    CONSTRAINT uq_skin_logs_routine_date UNIQUE (routine_id, log_date),
    CONSTRAINT chk_skin_logs_dryness CHECK (dryness_score BETWEEN 1 AND 5),
    CONSTRAINT chk_skin_logs_redness CHECK (redness_score BETWEEN 1 AND 5),
    CONSTRAINT chk_skin_logs_acne CHECK (acne_score BETWEEN 1 AND 5),
    CONSTRAINT fk_skin_logs_routine FOREIGN KEY (routine_id)
        REFERENCES Routines (routine_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- BR-12: numbered KVKK requests stay after a user is deleted (SET NULL).
-- request_no is assigned through the application transaction, never AUTO_INCREMENT.
CREATE TABLE KVKK_Requests (
    request_id INT AUTO_INCREMENT,
    request_no INT NOT NULL,
    user_id INT NULL,
    request_type VARCHAR(10) NOT NULL,
    request_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(10) NOT NULL DEFAULT 'Open',
    PRIMARY KEY (request_id),
    CONSTRAINT uq_kvkk_request_no UNIQUE (request_no),
    CONSTRAINT chk_kvkk_request_type
        CHECK (request_type IN ('Access', 'Delete')),
    CONSTRAINT chk_kvkk_status
        CHECK (status IN ('Open', 'Completed')),
    CONSTRAINT fk_kvkk_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- BR-02: block deletion of the final ingredient linked to a product.
-- The app must also insert each new product together with its ingredients
-- in a single transaction: the trigger alone does not prevent empty new products.
DELIMITER $$
CREATE TRIGGER trg_pi_keep_last_ingredient
BEFORE DELETE ON Product_Ingredients
FOR EACH ROW
BEGIN
    DECLARE ingredient_total INT;

    SELECT COUNT(*) INTO ingredient_total
    FROM Product_Ingredients
    WHERE product_id = OLD.product_id;

    IF ingredient_total <= 1 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'A product must keep at least one ingredient';
    END IF;
END$$
DELIMITER ;

-- BR-10: live step counts, no Routines.total_steps column.
CREATE VIEW v_routine_step_count AS
SELECT r.routine_id,
       r.routine_name,
       r.user_id,
       COUNT(rs.step_id) AS step_count
FROM Routines r
LEFT JOIN Routine_Steps rs ON rs.routine_id = r.routine_id
GROUP BY r.routine_id, r.routine_name, r.user_id;

-- BR-10: product ingredient / allergen / high-risk counts on demand.
CREATE VIEW v_product_ingredient_stats AS
SELECT p.product_id,
       p.brand_name,
       p.product_name,
       COUNT(pi.ingredient_id) AS ingredient_count,
       COALESCE(SUM(CASE WHEN i.is_allergen = 1 THEN 1 ELSE 0 END), 0) AS allergen_count,
       COALESCE(SUM(CASE WHEN i.risk_level = 'High' THEN 1 ELSE 0 END), 0) AS high_risk_count
FROM Products p
LEFT JOIN Product_Ingredients pi ON pi.product_id = p.product_id
LEFT JOIN Ingredients i ON i.ingredient_id = pi.ingredient_id
GROUP BY p.product_id, p.brand_name, p.product_name;

-- BR-10: monthly skin averages linked to the user via Routines (no Skin_Logs.user_id).
CREATE VIEW v_monthly_skin_avg AS
SELECT r.user_id,
       s.routine_id,
       DATE_FORMAT(s.log_date, '%Y-%m') AS log_month,
       COUNT(*) AS log_count,
       ROUND(AVG(s.dryness_score), 2) AS avg_dryness,
       ROUND(AVG(s.redness_score), 2) AS avg_redness,
       ROUND(AVG(s.acne_score), 2) AS avg_acne
FROM Skin_Logs s
JOIN Routines r ON r.routine_id = s.routine_id
GROUP BY r.user_id, s.routine_id, DATE_FORMAT(s.log_date, '%Y-%m');

-- BR-06: pairs of products within one routine with conflicting active ingredients.
CREATE VIEW v_routine_conflicts AS
SELECT rs1.routine_id,
       rs1.product_id AS product_a_id,
       p1.product_name AS product_a_name,
       rs2.product_id AS product_b_id,
       p2.product_name AS product_b_name,
       i1.inci_name AS ingredient_a,
       i2.inci_name AS ingredient_b,
       ic.severity,
       ic.conflict_reason
FROM Routine_Steps rs1
JOIN Routine_Steps rs2
    ON rs2.routine_id = rs1.routine_id AND rs1.step_id < rs2.step_id
JOIN Products p1 ON p1.product_id = rs1.product_id
JOIN Products p2 ON p2.product_id = rs2.product_id
JOIN Product_Ingredients pi1 ON pi1.product_id = rs1.product_id
JOIN Product_Ingredients pi2 ON pi2.product_id = rs2.product_id
JOIN Ingredients i1 ON i1.ingredient_id = pi1.ingredient_id
JOIN Ingredients i2 ON i2.ingredient_id = pi2.ingredient_id
JOIN Ingredient_Conflicts ic
    ON (ic.ing_a_id = pi1.ingredient_id AND ic.ing_b_id = pi2.ingredient_id)
    OR (ic.ing_a_id = pi2.ingredient_id AND ic.ing_b_id = pi1.ingredient_id)
WHERE i1.is_active = 1 AND i2.is_active = 1;

-- BR-07: allergen and high-risk ingredient rows for product caution badges.
CREATE VIEW v_product_alerts AS
SELECT p.product_id,
       p.product_name,
       i.inci_name,
       i.risk_level,
       i.is_allergen,
       i.warning_note
FROM Products p
JOIN Product_Ingredients pi ON pi.product_id = p.product_id
JOIN Ingredients i ON i.ingredient_id = pi.ingredient_id
WHERE p.is_active = 1
  AND i.is_active = 1
  AND (i.is_allergen = 1 OR i.risk_level = 'High');

-- Product-effect analysis: averages for logs in routines containing a product;
-- association only, not proof that the product caused the score.
CREATE VIEW v_product_effect AS
SELECT p.product_id,
       p.product_name,
       COUNT(s.log_id) AS log_count,
       ROUND(AVG(s.dryness_score), 2) AS avg_dryness,
       ROUND(AVG(s.redness_score), 2) AS avg_redness,
       ROUND(AVG(s.acne_score), 2) AS avg_acne
FROM Products p
LEFT JOIN Routine_Steps rs ON rs.product_id = p.product_id
LEFT JOIN Skin_Logs s ON s.routine_id = rs.routine_id
GROUP BY p.product_id, p.product_name;

-- KVKK: mask personal identifiers for displays that do not require raw PII.
CREATE VIEW v_users_masked AS
SELECT u.user_id,
       CONCAT(
          LEFT(SUBSTRING_INDEX(TRIM(u.full_name), ' ', 1), 1), '***',
          CASE WHEN INSTR(TRIM(u.full_name), ' ') > 0
               THEN CONCAT(' ', LEFT(SUBSTRING_INDEX(TRIM(u.full_name), ' ', -1), 1), '***')
               ELSE '' END
       ) AS masked_name,
       CONCAT(LEFT(SUBSTRING_INDEX(u.email, '@', 1), 1),
              '***@', SUBSTRING_INDEX(u.email, '@', -1)) AS masked_email,
       u.skin_type
FROM Users u;

-- BR-12: format a sequential KVKK number without storing the display string.
CREATE VIEW v_kvkk_requests AS
SELECT k.request_id,
       CONCAT('KVKK-', YEAR(k.request_date), '-', LPAD(k.request_no, 4, '0'))
           AS request_display_no,
       k.user_id,
       k.request_type,
       k.request_date,
       k.status
FROM KVKK_Requests k;
