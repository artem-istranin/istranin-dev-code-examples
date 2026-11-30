import duckdb, warnings; warnings.filterwarnings('ignore')
con=duckdb.connect('eda.duckdb')
q=lambda x: print(con.execute(x).df().to_string(),"\n")
con.execute("""create or replace table sess as select session_id_hash sid, count(*) n_ev,
 sum((event_type='pageview')::int) pv, sum((product_action='detail')::int) det, sum((product_action='add')::int) adds,
 sum((product_action='remove')::int) rem, sum((product_action='purchase')::int) pur,
 count(distinct case when product_action='purchase' then product_sku_hash end) pur_sku,
 (max(server_timestamp_epoch_ms)-min(server_timestamp_epoch_ms))/1000.0 dur_s,
 min(server_timestamp_epoch_ms) t0
 from b group by 1""")
q("select count(*), sum((det>0)::int) det, sum((adds>0)::int) add, sum((pur>0)::int) pur, sum((pur>0 and adds=0)::int) pur_no_add, sum((pur>0 and det=0)::int) pur_no_det, sum((adds>0 and det=0)::int) add_no_det, sum((rem>0 and adds=0)::int) rem_no_add, sum((n_ev=1)::int) single, sum((pv=0)::int) no_pv from sess")
q("select quantile_cont(n_ev,[.5,.9,.99,.999]) q, max(n_ev), quantile_cont(dur_s,[.5,.9,.99]) d, max(dur_s) from sess")
q("select pur, count(*) from sess where pur>0 group by 1 order by 1 limit 15")
q("select pur-pur_sku extra, count(*) from sess where pur>0 group by 1 order by 1 limit 10")
q("select n_ev, det, adds, pur, rem, dur_s from sess order by n_ev desc limit 10")
# purchase sku in catalog / sku coverage
q("select product_action, count(*) n, avg((c.product_sku_hash is not null)::int) in_cat, avg((c.price_bucket is not null)::int) has_price from b left join c using(product_sku_hash) where product_action is not null group by 1")
# purchased sku previously added in same session?
q("""with p as (select distinct session_id_hash, product_sku_hash from b where product_action='purchase'),
 a as (select distinct session_id_hash, product_sku_hash from b where product_action='add')
 select count(*), avg((a.product_sku_hash is not null)::int) from p left join a using(session_id_hash, product_sku_hash)""")
q("select count(*) , count(distinct (session_id_hash, server_timestamp_epoch_ms)) from b where product_action='purchase'")
