import duckdb
con = duckdb.connect()
B="read_csv_auto('data/browsing_train.csv')"
print(con.sql(f"select event_type, product_action, count(*), count(product_sku_hash) from {B} group by all order by 3 desc"))
print(con.sql(f"select count(*), count(distinct session_id_hash), min(server_timestamp_epoch_ms), max(server_timestamp_epoch_ms), to_timestamp(min(server_timestamp_epoch_ms)/1000), to_timestamp(max(server_timestamp_epoch_ms)/1000) from {B}"))
print(con.sql(f"select count(*) from (select distinct * from {B})"))
S="read_csv_auto('data/search_train.csv')"
print(con.sql(f"select count(*), count(distinct session_id_hash), count(clicked_skus_hash), count(product_skus_hash), to_timestamp(min(server_timestamp_epoch_ms)/1000), to_timestamp(max(server_timestamp_epoch_ms)/1000) from {S}"))
print(con.sql(f"select clicked_skus_hash, left(product_skus_hash,100) from {S} limit 5"))
K="read_csv_auto('data/sku_to_content.csv')"
print(con.sql(f"select price_bucket, count(*), count(category_hash), count(description_vector) from {K} group by all order by 1"))
print(con.sql(f"select count(*), count(distinct product_sku_hash) from {K}"))
