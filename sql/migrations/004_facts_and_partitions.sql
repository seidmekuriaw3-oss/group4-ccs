BEGIN;

CREATE TABLE warehouse.fact_sales (
    sale_key bigint GENERATED ALWAYS AS IDENTITY,
    sale_date date NOT NULL,
    time_key integer NOT NULL,
    order_id text NOT NULL,
    order_line_id text NOT NULL,
    customer_key bigint NOT NULL DEFAULT 0,
    product_key bigint NOT NULL DEFAULT 0,
    warehouse_key bigint NOT NULL DEFAULT 0,
    quantity integer NOT NULL CHECK (quantity > 0),
    unit_price numeric(12,2) NOT NULL CHECK (unit_price >= 0),
    discount_amount numeric(12,2) NOT NULL DEFAULT 0 CHECK (discount_amount >= 0),
    gross_amount numeric(12,2) NOT NULL,
    net_amount numeric(12,2) NOT NULL,
    currency_code char(3) NOT NULL CHECK (currency_code ~ '^[A-Z]{3}$'),
    loaded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (sale_date, sale_key),
    UNIQUE (sale_date, order_id, order_line_id),
    FOREIGN KEY (time_key) REFERENCES warehouse.dim_time (time_key),
    FOREIGN KEY (customer_key) REFERENCES warehouse.dim_customer (customer_key),
    FOREIGN KEY (product_key) REFERENCES warehouse.dim_product (product_key),
    FOREIGN KEY (warehouse_key) REFERENCES warehouse.dim_warehouse (warehouse_key),
    CHECK (gross_amount = quantity * unit_price),
    CHECK (net_amount = gross_amount - discount_amount),
    CHECK (discount_amount <= gross_amount),
    CHECK (time_key = to_char(sale_date, 'YYYYMMDD')::integer)
) PARTITION BY RANGE (sale_date);

DO $$
DECLARE
    partition_start date := DATE '2018-01-01';
    partition_end date;
BEGIN
    WHILE partition_start < DATE '2036-01-01' LOOP
        partition_end := (partition_start + INTERVAL '1 year')::date;
        EXECUTE format(
            'CREATE TABLE warehouse.fact_sales_%s PARTITION OF warehouse.fact_sales FOR VALUES FROM (%L) TO (%L)',
            to_char(partition_start, 'YYYY'),
            partition_start,
            partition_end
        );
        partition_start := partition_end;
    END LOOP;
END
$$;

CREATE TABLE warehouse.fact_sales_default
    PARTITION OF warehouse.fact_sales DEFAULT;

CREATE INDEX fact_sales_customer_date_idx
    ON warehouse.fact_sales (customer_key, sale_date);
CREATE INDEX fact_sales_product_date_idx
    ON warehouse.fact_sales (product_key, sale_date);
CREATE INDEX fact_sales_warehouse_date_idx
    ON warehouse.fact_sales (warehouse_key, sale_date);

CREATE TABLE warehouse.fact_deliveries (
    delivery_key bigint GENERATED ALWAYS AS IDENTITY,
    delivery_date date NOT NULL,
    time_key integer NOT NULL,
    delivery_id text NOT NULL,
    attempt_no integer NOT NULL CHECK (attempt_no > 0),
    order_id text NOT NULL,
    order_line_id text NOT NULL,
    customer_key bigint NOT NULL DEFAULT 0,
    product_key bigint NOT NULL DEFAULT 0,
    warehouse_key bigint NOT NULL DEFAULT 0,
    carrier text,
    delivery_status text NOT NULL,
    shipped_at timestamptz,
    delivered_at timestamptz,
    delivery_fee numeric(12,2) NOT NULL DEFAULT 0 CHECK (delivery_fee >= 0),
    currency_code char(3) NOT NULL CHECK (currency_code ~ '^[A-Z]{3}$'),
    loaded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (delivery_date, delivery_key),
    UNIQUE (delivery_date, delivery_id, attempt_no),
    FOREIGN KEY (time_key) REFERENCES warehouse.dim_time (time_key),
    FOREIGN KEY (customer_key) REFERENCES warehouse.dim_customer (customer_key),
    FOREIGN KEY (product_key) REFERENCES warehouse.dim_product (product_key),
    FOREIGN KEY (warehouse_key) REFERENCES warehouse.dim_warehouse (warehouse_key),
    CHECK (time_key = to_char(delivery_date, 'YYYYMMDD')::integer),
    CHECK (delivered_at IS NULL OR shipped_at IS NULL OR delivered_at >= shipped_at)
) PARTITION BY RANGE (delivery_date);

DO $$
DECLARE
    partition_start date := DATE '2018-01-01';
    partition_end date;
BEGIN
    WHILE partition_start < DATE '2036-01-01' LOOP
        partition_end := (partition_start + INTERVAL '1 year')::date;
        EXECUTE format(
            'CREATE TABLE warehouse.fact_deliveries_%s PARTITION OF warehouse.fact_deliveries FOR VALUES FROM (%L) TO (%L)',
            to_char(partition_start, 'YYYY'),
            partition_start,
            partition_end
        );
        partition_start := partition_end;
    END LOOP;
END
$$;

CREATE TABLE warehouse.fact_deliveries_default
    PARTITION OF warehouse.fact_deliveries DEFAULT;

CREATE INDEX fact_deliveries_customer_date_idx
    ON warehouse.fact_deliveries (customer_key, delivery_date);
CREATE INDEX fact_deliveries_warehouse_date_idx
    ON warehouse.fact_deliveries (warehouse_key, delivery_date);
CREATE INDEX fact_deliveries_status_date_idx
    ON warehouse.fact_deliveries (delivery_status, delivery_date);

COMMIT;