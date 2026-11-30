import duckdb
con = duckdb.connect()
con.sql("create table b as select distinct * from read_csv_auto('data/browsing_train.csv')")
con.sql("create table k as select * exclude(description_vector,image_vector) from read_csv_auto('data/sku_to_content.csv')")
q=lambda x: print(con.sql(x).df().to_string())
q("""select b.product_sku_hash[:8] sku, k.price_bucket, count(*) filter(where product_action='purchase') p, count(*) filter(where product_action='add') a, count(*) filter(where product_action='detail') d
 from b join k using(product_sku_hash) where product_action is not null group by all order by p desc limit 15""")
# sessions purchasing only no-price items
q("""with ps as (select session_id_hash, bool_and(k.price_bucket is null) only_np, bool_or(k.price_bucket is null) any_np from b join k using(product_sku_hash) where product_action='purchase' group by 1)
 select count(*), sum(only_np::int), sum(any_np::int) from ps""")
