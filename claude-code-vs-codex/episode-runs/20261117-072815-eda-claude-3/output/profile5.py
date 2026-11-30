import duckdb, warnings; warnings.filterwarnings('ignore')
con=duckdb.connect('eda.duckdb')
q=lambda x: print(con.execute(x).df().to_string(),"\n")
q("""select left(product_sku_hash,10) sku, count(*) n, count(distinct session_id_hash) s,
 (select count(*) from b b2 where b2.product_sku_hash=b.product_sku_hash and product_action='detail') det,
 (select count(*) from b b2 where b2.product_sku_hash=b.product_sku_hash and product_action='add') adds
 from b where product_action='purchase' and product_sku_hash not in (select product_sku_hash from c where price_bucket is not null) group by product_sku_hash order by n desc""")
q("select left(product_sku_hash,10), count(*) n from b where product_action='purchase' group by product_sku_hash order by n desc limit 5")
q("select left(product_sku_hash,10), count(*) n from b where product_action='add' group by product_sku_hash order by n desc limit 5")
# detail vs pageview pairing
q("select count(*) from b x where product_action='detail' and exists (select 1 from b y where y.session_id_hash=x.session_id_hash and y.server_timestamp_epoch_ms=x.server_timestamp_epoch_ms and y.event_type='pageview')")
