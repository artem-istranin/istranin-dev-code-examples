import duckdb
con = duckdb.connect()
con.sql("create table b as select distinct * from read_csv_auto('data/browsing_train.csv')")
con.sql("create table k as select * exclude(description_vector,image_vector) from read_csv_auto('data/sku_to_content.csv')")
q=lambda x: print(con.sql(x).df().to_string())
q("""with r as (select distinct product_sku_hash from b where product_action='remove'), o as (select distinct product_sku_hash from b where product_action in ('detail','add','purchase'))
select (select count(*) from r) r, (select count(*) from r where product_sku_hash in (select * from o)) r_in_other""")
q("""with r as (select distinct product_sku_hash from b where product_action='purchase' ), o as (select distinct product_sku_hash from b where product_action in ('detail','add'))
select (select count(*) from r) p, (select count(*) from r where product_sku_hash in (select * from o)) p_in_other""")
q("""select k.price_bucket is null nop, count(*), count(distinct b.product_sku_hash) from b join k using(product_sku_hash) where product_action='purchase' group by 1""")
q("""select product_action, count(*) from b join k using(product_sku_hash) where k.product_sku_hash in (select product_sku_hash from b where product_action='purchase') and k.price_bucket is null group by 1""")
# does purchase event happen before add in the same session (ordering)?
q("""select count(*) n, sum((first_p < first_a)::int) p_before_a from (select session_id_hash, min(server_timestamp_epoch_ms) filter(where product_action='purchase') first_p, min(server_timestamp_epoch_ms) filter(where product_action='add') first_a from b group by 1) where first_p is not null and first_a is not null""")
# url count for purchase page
q("select count(distinct hashed_url) from b where product_action='purchase'")
q("select category_hash is null, count(*) from k where price_bucket is null group by 1")
