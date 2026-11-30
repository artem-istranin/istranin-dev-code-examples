import duckdb, warnings; warnings.filterwarnings('ignore')
con=duckdb.connect('eda.duckdb')
q=lambda x: print(con.execute(x).df().to_string(),"\n")
q("""with r as (select distinct session_id_hash, product_sku_hash from b where product_action='remove'),
 a as (select distinct session_id_hash, product_sku_hash from b where product_action in ('add','detail'))
 select count(*), avg((a.product_sku_hash is not null)::int) from r left join a using(session_id_hash, product_sku_hash)""")
q("""select count(distinct product_sku_hash) from b where product_action='remove' and product_sku_hash in (select product_sku_hash from b where product_action in ('detail','add'))""")
q("""select count(distinct product_sku_hash), count(distinct case when product_sku_hash in (select product_sku_hash from c where price_bucket is not null) then product_sku_hash end) from b where product_action='purchase'""")
q("""select count(*) n_sku, count(category_hash) cat, count(price_bucket) pr from c where product_sku_hash in (select product_sku_hash from b where product_action='remove')""")
# purchases lacking price: do they match sku seen elsewhere?
q("""select count(*), sum((product_sku_hash in (select product_sku_hash from b where product_action in ('detail','add')))::int) from (select distinct product_sku_hash from b where product_action='purchase' and product_sku_hash not in (select product_sku_hash from c where price_bucket is not null))""")
q("select n_ev, count(*) from sess where n_ev>=190 group by 1 order by 1")
q("select count(distinct hashed_url) from b")
