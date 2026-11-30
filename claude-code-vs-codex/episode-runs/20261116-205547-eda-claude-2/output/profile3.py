import duckdb
con = duckdb.connect()
con.sql("create table b as select distinct * from read_csv_auto('data/browsing_train.csv')")
con.sql("create table s as select * from read_csv_auto('data/search_train.csv')")
con.sql("create table k as select * exclude(description_vector,image_vector) from read_csv_auto('data/sku_to_content.csv')")
q=lambda x: print(con.sql(x).df().to_string())
con.sql("""create table sess as select session_id_hash sid, count(*) n, sum((product_action='detail')::int) det, sum((product_action='add')::int) a,
 sum((product_action='purchase')::int) p, sum((product_action='remove')::int) r, count(*) filter (where event_type='pageview') pv,
 (max(server_timestamp_epoch_ms)-min(server_timestamp_epoch_ms))/60000 dur_min from b group by 1""")
q("select count(*), sum((det>0)::int) det, sum((a>0)::int) a, sum((p>0)::int) p, sum((p>0 and a=0)::int) p_noadd, sum((p>0 and det=0)::int) p_nodet, sum((a>0 and det=0)::int) a_nodet, sum((r>0 and a=0)::int) r_noadd from sess")
q("select quantile_cont(n,[0.5,0.9,0.99,0.999]) qn, max(n), quantile_cont(dur_min,[0.5,0.9,0.99,0.999]) qd, max(dur_min) from sess")
q("select n>=200 big, count(*), sum(p) from sess group by 1")
# purchase duplicates per session-sku
q("select cnt, count(*) from (select session_id_hash, product_sku_hash, count(*) cnt from b where product_action='purchase' group by all) group by 1 order by 1")
q("select cnt, count(*) from (select session_id_hash, product_sku_hash, count(*) cnt from b where product_action='add' group by all) group by 1 order by 1 limit 8")
# purchased skus added within same session?
q("""select count(*) n, sum(added::int) added, sum(viewed::int) viewed from (select p.session_id_hash, p.product_sku_hash,
 exists(select 1 from b x where x.session_id_hash=p.session_id_hash and x.product_sku_hash=p.product_sku_hash and x.product_action='add') added,
 exists(select 1 from b x where x.session_id_hash=p.session_id_hash and x.product_sku_hash=p.product_sku_hash and x.product_action='detail') viewed
 from (select distinct session_id_hash, product_sku_hash from b where product_action='purchase') p)""")
# sku catalog coverage
q("""select product_action, count(*) n, count(k.product_sku_hash) in_cat, count(k.price_bucket) has_price from b left join k using(product_sku_hash) where product_action is not null group by 1""")
q("select count(distinct product_sku_hash) skus_browsed from b")
# event_type/ product_action timestamps purchase pattern: events with same ts
q("select count(*) from b where product_action='purchase' and event_type='pageview'")
# search
q("select count(*) n, count(product_skus_hash) has_res, count(clicked_skus_hash) has_click, count(distinct session_id_hash) ss from s")
q("select count(*) from (select distinct session_id_hash from s) x where session_id_hash in (select sid from sess)")
q("select count(*) from s where clicked_skus_hash is not null and product_skus_hash is null")
q("select count(*) from s where query_vector is null")
