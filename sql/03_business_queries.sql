-- DermaTrack | Squad 17 | AI Developer: Beste Erman
-- MySQL 8. Run Q1-Q7b first; T1 and T2 change the database.
-- Execute each transaction separately and stop on error.
USE dermatrack;

-- Q1. Multi-table JOIN: products in the demo user's routines (BR-01, BR-04)
SELECT u.full_name, r.routine_id, r.routine_name, rs.step_order, p.product_name
FROM Users u
JOIN Routines r ON r.user_id = u.user_id
JOIN Routine_Steps rs ON rs.routine_id = r.routine_id
JOIN Products p ON p.product_id = rs.product_id
WHERE u.user_id = 1
ORDER BY r.routine_id, rs.step_order;

-- Q2. LEFT JOIN: include users who have no routines (BR-10)
SELECT u.user_id, u.full_name, COUNT(r.routine_id) AS routine_count
FROM Users u
LEFT JOIN Routines r ON r.user_id = u.user_id
GROUP BY u.user_id, u.full_name
ORDER BY routine_count DESC, u.user_id;

-- Q3. GROUP BY / HAVING: products used in at least five routines (BR-10)
SELECT p.product_id, p.product_name, COUNT(rs.routine_id) AS routine_count
FROM Products p
JOIN Routine_Steps rs ON rs.product_id = p.product_id
GROUP BY p.product_id, p.product_name
HAVING COUNT(rs.routine_id) >= 5
ORDER BY routine_count DESC, p.product_id;

-- Q4. Window function: latest skin log per routine of demo user (BR-08)
SELECT routine_id, log_date, dryness_score, redness_score, acne_score
FROM (
    SELECT s.routine_id, s.log_date, s.dryness_score, s.redness_score, s.acne_score,
           ROW_NUMBER() OVER (PARTITION BY s.routine_id ORDER BY s.log_date DESC, s.log_id DESC) AS rn
    FROM Skin_Logs s
    JOIN Routines r ON r.routine_id = s.routine_id
    WHERE r.user_id = 1
) ranked
WHERE rn = 1
ORDER BY routine_id;

-- Q5. CTE: product-associated skin scores; minimum five observations (BR-10)
WITH product_scores AS (
    SELECT p.product_id, p.product_name, COUNT(s.log_id) AS log_count,
           ROUND(AVG(s.dryness_score), 2) AS avg_dryness,
           ROUND(AVG(s.redness_score), 2) AS avg_redness,
           ROUND(AVG(s.acne_score), 2) AS avg_acne
    FROM Products p
    JOIN Routine_Steps rs ON rs.product_id = p.product_id
    JOIN Skin_Logs s ON s.routine_id = rs.routine_id
    GROUP BY p.product_id, p.product_name
)
SELECT * FROM product_scores
WHERE log_count >= 5
ORDER BY avg_redness DESC, product_id;

-- Q6. View + JOIN: high-severity conflicts in active routines (BR-06).
-- The final view checks both ingredient orders and excludes inactive ingredients.
SELECT c.routine_id, c.product_a_name, c.product_b_name,
       c.ingredient_a, c.ingredient_b, c.severity
FROM v_routine_conflicts c
JOIN Routines r ON r.routine_id = c.routine_id
WHERE c.severity = 'High' AND r.is_active = 1
ORDER BY c.routine_id, c.product_a_name, c.product_b_name,
         c.ingredient_a, c.ingredient_b;

-- Q7. KVKK gap audit: missing ranges, including a missing first number (BR-12)
WITH ordered_requests AS (
    SELECT request_no, COALESCE(LAG(request_no) OVER (ORDER BY request_no), 0) AS prev_no
    FROM KVKK_Requests
)
SELECT prev_no + 1 AS missing_from, request_no - 1 AS missing_to
FROM ordered_requests
WHERE request_no > prev_no + 1
ORDER BY missing_from;
-- Q7b: invalid numbers check; expected zero rows, in addition to Q7.
SELECT request_no FROM KVKK_Requests WHERE request_no < 1;

-- T1. BR-04 / BR-05: add product 8 to routine 1, using the first free step.
-- Run the whole transaction in one connection; stop and ROLLBACK on any error.
-- READ COMMITTED makes the post-lock step reads see the latest committed rows.
-- All concurrent step writers must lock the same parent routine first.
-- The CHECK and UNIQUE constraints remain the final protection.
SET @routine_id = 1;
SET @product_id = 8;
SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
START TRANSACTION;
SELECT routine_id FROM Routines WHERE routine_id = @routine_id FOR UPDATE;
SELECT COUNT(*) INTO @step_count FROM Routine_Steps WHERE routine_id = @routine_id;
SELECT MIN(slots.n) INTO @next_step
FROM (SELECT 1 AS n UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4
      UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7 UNION ALL SELECT 8
      UNION ALL SELECT 9 UNION ALL SELECT 10) slots
LEFT JOIN Routine_Steps rs ON rs.routine_id = @routine_id AND rs.step_order = slots.n
WHERE rs.step_id IS NULL;
INSERT INTO Routine_Steps (routine_id, product_id, step_order, usage_note)
SELECT r.routine_id, p.product_id, @next_step, 'Added in transaction demo.'
FROM Routines r JOIN Products p ON p.product_id = @product_id
WHERE r.routine_id = @routine_id AND r.is_active = 1 AND p.is_active = 1
  AND @step_count < 10 AND @next_step IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM Routine_Steps rs
                  WHERE rs.routine_id = @routine_id AND rs.product_id = @product_id);
SELECT ROW_COUNT() AS inserted_steps; -- 1 on fresh seed; 0 if duplicate/full/inactive.
COMMIT;
SELECT routine_id, product_id, step_order FROM Routine_Steps
WHERE routine_id = @routine_id ORDER BY step_order;

-- T2. BR-12: next KVKK number (team's MAX + FOR UPDATE pattern).
-- Use InnoDB REPEATABLE READ, a unique request_no index and the same
-- numbering protocol for every writer. On 1213/1205/1062: ROLLBACK and retry
-- the ENTIRE transaction; do not reuse @next_no. Never delete requests.
-- Run once for demonstration: every successful run creates a new request.
SET TRANSACTION ISOLATION LEVEL REPEATABLE READ;
START TRANSACTION;
-- Explicitly lock the positive-number range of the existing unique index.
-- In REPEATABLE READ this also protects the upper gap; all request writers
-- must use this protocol. On an empty table, retry any deadlock from scratch.
SELECT request_no FROM KVKK_Requests FORCE INDEX (uq_kvkk_request_no)
WHERE request_no >= 1 ORDER BY request_no FOR UPDATE;
SELECT COALESCE(MAX(request_no), 0) + 1 INTO @next_no
FROM KVKK_Requests FOR UPDATE;
INSERT INTO KVKK_Requests (request_no, user_id, request_type)
VALUES (@next_no, 1, 'Access');
COMMIT;
SELECT request_id, request_display_no, user_id, request_type, status
FROM v_kvkk_requests WHERE request_id = LAST_INSERT_ID();
-- For an error in either transaction, stop and execute ROLLBACK; separately.
-- Re-run Q7 and Q7b to check the sequence again.
