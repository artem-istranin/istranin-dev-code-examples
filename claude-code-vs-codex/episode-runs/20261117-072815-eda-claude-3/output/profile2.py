import duckdb, warnings; warnings.filterwarnings('ignore')
con=duckdb.connect('eda.duckdb')
con.execute("create or replace table b as select * from read_csv_auto('data/browsing_train.csv')")
con.execute("create or replace table s as select session_id_hash, clicked_skus_hash, product_skus_hash, server_timestamp_epoch_ms from read_csv_auto('data/search_train.csv')")
con.execute("create or replace table c as select product_sku_hash, category_hash, price_bucket from read_csv_auto('data/sku_to_content.csv')")
q=lambda x: print(con.execute(x).df().to_string(),"\n")
# daily volumes
q("select cast(to_timestamp(server_timestamp_epoch_ms/1000) as date) d, count(*) n, count(distinct session_id_hash) sess, sum((product_action='purchase')::int) purch, sum((product_action='add')::int) adds, sum((product_action='detail')::int) det from b group by 1 order by 1")
