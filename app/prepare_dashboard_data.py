"""Builds the small files the dashboard reads, from the notebook outputs.

Run after notebooks 01-03:  python app/prepare_dashboard_data.py <dataset folder> <notebook output folder>
"""
import os, sys
import duckdb, pandas as pd

DATA_DIR = sys.argv[1] if len(sys.argv) > 1 else 'data'
NB_OUT = sys.argv[2] if len(sys.argv) > 2 else 'output'
HERE = os.path.dirname(os.path.abspath(__file__))
APP_DATA = os.path.join(HERE, 'data')
os.makedirs(APP_DATA, exist_ok=True)

con = duckdb.connect()
con.execute(f"CREATE TABLE assign AS SELECT * FROM read_csv('{DATA_DIR}/experiment_assignment.csv')")
con.execute(f"CREATE TABLE customers AS SELECT * FROM read_csv('{DATA_DIR}/customers.csv')")

# 1. Delivered orders with economics and experiment group: only the columns the dashboard uses
con.execute(f"""
COPY (
  SELECT e.customer_id, e.store_id, e.city, e.order_date, e.week, e.hour_ist, e.hour_band,
         e.is_night, e.since_launch, e.gmv, e.discount, e.refund_amt, e.delivery_fee,
         e.goods_margin, e.net_revenue, e.rider_cost, e.packaging_cost, e.store_cost, e.cm, e.on_time,
         a.experiment_group
  FROM '{NB_OUT}/orders_econ.parquet' e LEFT JOIN assign a USING (customer_id)
  ORDER BY e.order_date
) TO '{APP_DATA}/orders_dash.parquet' (FORMAT parquet, COMPRESSION zstd)""")

# 2. Assigned users per city and group (denominator for "per assigned user", which must include non-orderers)
con.execute(f"""COPY (SELECT c.city, a.experiment_group, count(*) AS assigned_users
FROM assign a JOIN customers c USING (customer_id) GROUP BY ALL ORDER BY ALL)
TO '{APP_DATA}/assigned_users.csv' (HEADER)""")

# 3. Store-nights per store (for orders per store-night in the drill-down)
con.execute(f"CREATE TABLE stores AS SELECT * FROM read_csv('{DATA_DIR}/stores.csv')")
con.execute(f"COPY stores TO '{APP_DATA}/stores.csv' (HEADER)")

# 4. Copy the small result tables
for f in ['data_quality_log.csv', 'experiment_results.csv', 'experiment_weekly_lift.csv']:
    pd.read_csv(f'{NB_OUT}/{f}').to_csv(f'{APP_DATA}/{f}', index=False)

# 5. One answer table for all 12 questions
nb1 = con.execute(f"""SELECT
  (SELECT count(*) FROM '{NB_OUT}/orders_clean.parquet' WHERE status = 'DELIVERED') AS q1,
  (SELECT count(*) FROM read_csv('{DATA_DIR}/orders.csv', all_varchar=true) WHERE source_system = 'legacy_pos') AS q11
""").fetchone()
dq = pd.read_csv(f'{NB_OUT}/data_quality_log.csv')
q10 = int(dq.loc[dq.issue.str.startswith('Duplicate'), 'rows_affected'].iloc[0])
rows = [
    {'question': 'Q1 Delivered orders after cleaning (all 16 weeks)', 'answer': f'{nb1[0]:,}',
     'query': "SELECT count(*) FROM orders_clean WHERE status = 'DELIVERED'  -- notebook 01"},
]
rest = pd.read_csv(f'{NB_OUT}/answers_q2_q9.csv')
rows += rest.to_dict('records')
rows += [
    {'question': 'Q10 Duplicate order rows removed', 'answer': f'{q10:,}',
     'query': 'SELECT count(*) FROM norm - count(*) FROM dedup  -- one row per order_id after fixing time and city (notebook 01)'},
    {'question': 'Q11 Raw rows with UTC timestamps', 'answer': f'{nb1[1]:,}',
     'query': "SELECT count(*) FROM raw WHERE source_system = 'legacy_pos'  -- every one ends in Z (notebook 01)"},
]
rows += pd.read_csv(f'{NB_OUT}/answers_q12.csv').to_dict('records')
pd.DataFrame(rows).to_csv(f'{APP_DATA}/answers.csv', index=False)

for f in sorted(os.listdir(APP_DATA)):
    print(f, round(os.path.getsize(os.path.join(APP_DATA, f)) / 1e6, 2), 'MB')
