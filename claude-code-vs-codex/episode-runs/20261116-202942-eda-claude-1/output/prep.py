"""Convert raw CSVs to parquet (dropping embedding vectors) for fast analysis."""
import duckdb
con = duckdb.connect()
con.execute("""COPY (SELECT * FROM read_csv('data/browsing_train.csv', header=true, all_varchar=false))
 TO 'work/browsing.parquet' (FORMAT parquet)""")
con.execute("""COPY (SELECT session_id_hash, server_timestamp_epoch_ms, clicked_skus_hash, product_skus_hash
 FROM read_csv('data/search_train.csv', header=true)) TO 'work/search.parquet' (FORMAT parquet)""")
con.execute("""COPY (SELECT product_sku_hash, category_hash, price_bucket,
   description_vector IS NOT NULL AS has_desc, image_vector IS NOT NULL AS has_img
 FROM read_csv('data/sku_to_content.csv', header=true)) TO 'work/sku.parquet' (FORMAT parquet)""")
