import duckdb
con = duckdb.connect()
con.sql("create table b as select * from read_csv_auto('data/browsing_train.csv')")
con.sql("create table s as select * from read_csv_auto('data/search_train.csv')")
con.sql("create table k as select * exclude(description_vector,image_vector) from read_csv_auto('data/sku_to_content.csv')")
q=lambda x: print(con.sql(x).df().to_string())
q("select date_trunc('day', to_timestamp(server_timestamp_epoch_ms/1000))::date d, count(*) n, count(distinct session_id_hash) sess, sum((product_action='purchase')::int) p, sum((product_action='add')::int) a, sum((product_action='detail')::int) det from b group by 1 order by 1")
