-- dim_date
DROP TABLE IF EXISTS analytics.dim_date CASCADE;
CREATE TABLE analytics.dim_date AS
WITH date_bounds AS (
    SELECT
        MIN(invoice_date::DATE) AS min_dt,
        MAX(invoice_date::DATE) AS max_dt
    FROM clean.transactions
),
date_series AS (
    SELECT generate_series(min_dt, max_dt, INTERVAL '1 day')::DATE AS full_date
    FROM date_bounds
)
SELECT
    TO_CHAR(full_date, 'YYYYMMDD')::INTEGER AS date_key, full_date,
    EXTRACT(YEAR FROM full_date)::INTEGER AS year,
    EXTRACT(QUARTER FROM full_date)::INTEGER AS quarter,
    EXTRACT(MONTH FROM full_date)::INTEGER AS month_num,
    TO_CHAR(full_date, 'Mon') AS month_short,
    TO_CHAR(full_date, 'YYYY-MM') AS year_month,
    EXTRACT(ISODOW FROM full_date)::INTEGER AS day_of_week_num,
    TO_CHAR(full_date, 'Dy') AS day_of_week,

    CASE
        WHEN EXTRACT(ISODOW FROM full_date) IN (6, 7) THEN TRUE
        ELSE FALSE
    END AS is_weekend
FROM date_series;
ALTER TABLE analytics.dim_date ADD PRIMARY KEY (date_key);

-- dim_product
DROP TABLE IF EXISTS analytics.dim_product CASCADE;
CREATE TABLE analytics.dim_product AS
WITH ranked_desc AS (
    SELECT -- verify this subq
        stock_code,
        description,
        is_non_product_fee,
        COUNT(*) AS freq,
        ROW_NUMBER() OVER (
            PARTITION BY stock_code
            ORDER BY COUNT(*) DESC, LENGTH(description) DESC
        ) AS rn
    FROM clean.transactions
    GROUP BY 1, 2, 3
)
SELECT
    stock_code,
    description AS canonical_description,
    is_non_product_fee
FROM ranked_desc
WHERE rn = 1;
ALTER TABLE analytics.dim_product ADD PRIMARY KEY (stock_code);

-- dim_customer
DROP TABLE IF EXISTS analytics.dim_customer CASCADE;
CREATE TABLE analytics.dim_customer AS
WITH country_rank AS (
    SELECT -- also verify this subq
        customer_id,
        country,
        ROW_NUMBER() OVER (
            PARTITION BY customer_id
            ORDER BY COUNT(*) DESC, country ASC
        ) AS rn
    FROM clean.transactions
    GROUP BY 1, 2
),
customer_stats AS (
    SELECT
        customer_id,
        MIN(invoice_date) AS first_order_date,
        MAX(invoice_date) AS last_order_date,
        COUNT(DISTINCT CASE WHEN NOT is_cancelled THEN invoice_no END) AS total_orders,
        ROUND(SUM(CASE WHEN NOT is_non_product_fee THEN line_total ELSE 0 END), 2) AS lifetime_net_spend
    FROM clean.transactions
    GROUP BY 1
)
SELECT
    cs.customer_id,
    cr.country AS primary_country,
    cs.first_order_date,
    cs.last_order_date,
    cs.total_orders,
    cs.lifetime_net_spend,
    CASE WHEN cs.total_orders >= 2 THEN TRUE ELSE FALSE END AS is_repeat_customer,
    CASE WHEN cs.customer_id = 'GUEST_UNKNOWN' THEN TRUE ELSE FALSE END AS is_guest_customer
FROM customer_stats cs
JOIN country_rank cr
  ON cs.customer_id = cr.customer_id
 AND cr.rn = 1; 
ALTER TABLE analytics.dim_customer ADD PRIMARY KEY (customer_id);

-- fact table
DROP TABLE IF EXISTS analytics.fact_sales CASCADE;
CREATE TABLE analytics.fact_sales AS
SELECT
    transaction_id,
    TO_CHAR(invoice_date::DATE, 'YYYYMMDD')::INTEGER AS date_key,
    invoice_no,
    invoice_date,
    EXTRACT(HOUR FROM invoice_date)::INTEGER AS invoice_hour,
    stock_code,
    customer_id,
    country,
    quantity,
    unit_price,
    line_total,
    is_cancelled,
    is_missing_customer_id,
    is_non_product_fee
FROM clean.transactions;
ALTER TABLE analytics.fact_sales ADD PRIMARY KEY (transaction_id); -- add indexes and views if have time after
CREATE INDEX idx_fact_sales_date_key    ON analytics.fact_sales (date_key);
CREATE INDEX idx_fact_sales_stock_code  ON analytics.fact_sales (stock_code);
CREATE INDEX idx_fact_sales_customer_id ON analytics.fact_sales (customer_id);

-- view of customer recency frequency monetary (rfm)
CREATE OR REPLACE VIEW analytics.vw_customer_rfm AS
WITH reference_date AS (
    SELECT MAX(invoice_date)::DATE + INTERVAL '1 day' AS ref_date
    FROM analytics.fact_sales
),
customer_metrics AS (
    SELECT
        f.customer_id,
        c.primary_country,
        EXTRACT(DAY FROM (r.ref_date - MAX(f.invoice_date)))::INTEGER AS recency_days,
        COUNT(DISTINCT CASE WHEN NOT f.is_cancelled THEN f.invoice_no END) AS frequency_orders,
        ROUND(SUM(f.line_total), 2) AS monetary_net_spend
    FROM analytics.fact_sales f
    JOIN analytics.dim_customer c
      ON f.customer_id = c.customer_id
    CROSS JOIN reference_date r
    WHERE f.is_missing_customer_id = FALSE
      AND f.is_non_product_fee = FALSE
    GROUP BY f.customer_id, c.primary_country, r.ref_date
    HAVING COUNT(DISTINCT CASE WHEN NOT f.is_cancelled THEN f.invoice_no END) > 0
       AND SUM(f.line_total) > 0
),
rfm_scores AS (
    SELECT
        customer_id,
        primary_country,
        recency_days,
        frequency_orders,
        monetary_net_spend,
        NTILE(5) OVER (ORDER BY recency_days DESC)      AS r_score,
        NTILE(5) OVER (ORDER BY frequency_orders ASC)   AS f_score,
        NTILE(5) OVER (ORDER BY monetary_net_spend ASC) AS m_score
    FROM customer_metrics
)
SELECT
    customer_id,
    primary_country,
    recency_days,
    frequency_orders,
    monetary_net_spend,
    r_score,
    f_score,
    m_score,
    (r_score::TEXT || f_score::TEXT || m_score::TEXT) AS rfm_code,
    CASE
        WHEN r_score >= 4 AND f_score >= 4 AND m_score >= 4 THEN 'Champions'
        WHEN r_score >= 3 AND f_score >= 4 THEN 'Loyal Customers'
        WHEN r_score >= 4 AND f_score BETWEEN 2 AND 3 THEN 'Potential Loyalists'
        WHEN r_score = 5  AND f_score = 1 THEN 'New Customers'
        WHEN r_score <= 2 AND f_score >= 3 AND m_score >= 3 THEN 'At Risk'
        WHEN r_score <= 2 AND f_score <= 2 AND m_score <= 2 THEN 'Hibernating'
        ELSE 'Needs Attention'
    END AS rfm_segment
FROM rfm_scores;

-- pareto
CREATE OR REPLACE VIEW analytics.vw_product_pareto AS
WITH sku_agg AS (
    SELECT
        f.stock_code,
        p.canonical_description,
        SUM(CASE WHEN NOT f.is_cancelled THEN f.quantity ELSE 0 END)     AS units_sold,
        SUM(CASE WHEN f.is_cancelled THEN ABS(f.quantity) ELSE 0 END)    AS units_returned,
        ROUND(SUM(CASE WHEN NOT f.is_cancelled THEN f.line_total ELSE 0 END), 2) AS gross_revenue,
        ROUND(SUM(f.line_total), 2)                                      AS net_revenue
    FROM analytics.fact_sales f
    JOIN analytics.dim_product p
      ON f.stock_code = p.stock_code
    WHERE f.is_non_product_fee = FALSE
    GROUP BY f.stock_code, p.canonical_description
    HAVING SUM(f.line_total) > 0
),
ranked AS (
    SELECT
        stock_code,
        canonical_description,
        units_sold,
        units_returned,
        ROUND(
            CASE
                WHEN units_sold > 0 THEN units_returned::NUMERIC / units_sold::NUMERIC
                ELSE 0
            END,
            4
        ) AS return_rate,
        gross_revenue,
        net_revenue,
        ROW_NUMBER() OVER (ORDER BY net_revenue DESC) AS revenue_rank,
        SUM(net_revenue) OVER (
            ORDER BY net_revenue DESC
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS cumulative_net_revenue,
        SUM(net_revenue) OVER () AS total_net_revenue
    FROM sku_agg
)
SELECT
    stock_code,
    canonical_description,
    units_sold,
    units_returned,
    return_rate,
    gross_revenue,
    net_revenue,
    revenue_rank,
    ROUND(cumulative_net_revenue / NULLIF(total_net_revenue, 0), 4) AS cum_revenue_share,
    CASE
        WHEN (cumulative_net_revenue / NULLIF(total_net_revenue, 0)) <= 0.80 THEN 'Class A (Top 80%)'
        WHEN (cumulative_net_revenue / NULLIF(total_net_revenue, 0)) <= 0.95 THEN 'Class B (Next 15%)'
        ELSE 'Class C (Bottom 5%)'
    END AS abc_tier
FROM ranked;
