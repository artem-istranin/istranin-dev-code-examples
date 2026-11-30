# Data description

Three months of tracking data from one online store, collected by front-end
tracking. Front-end tracking is by nature imperfect, so small inconsistencies are
to be expected. All identifiers are hashed for anonymization, and timestamps were
shifted by an unspecified number of weeks; patterns within the week are kept intact.

(Field descriptions are copied from the data provider's documentation.)

## browsing_train.csv

Each row is a browsing event in a session.

| Field | Type | Description |
|---|---|---|
| session_id_hash | string | Hashed session id. A session groups events that are at most 30 minutes apart. |
| event_type | enum | One of { pageview, event }. For example, an add event can happen on a page load or as a stand-alone event. |
| product_action | enum | One of { detail, add, purchase, remove }. Empty for simple page views without a product (e.g. the FAQ page). Removing a product from the cart might lead to several consecutive remove events. |
| product_sku_hash | string | Hashed product id, if the event is a product event. |
| server_timestamp_epoch_ms | int | Epoch time in milliseconds. |
| hashed_url | string | Hashed URL of the current page. |

A product detail page may generate both a detail and a pageview event. Rows are not
strictly in chronological order: use the session id and timestamp to reconstruct the
sequence of events.

## search_train.csv

Each row is a search query issued by a shopper.

| Field | Type | Description |
|---|---|---|
| session_id_hash | string | Hashed session id (same as in browsing). |
| server_timestamp_epoch_ms | int | Epoch time in milliseconds. |
| query_vector | vector | Dense representation of the search query. |
| product_skus_hash | list | Hashed ids of the products in the search response. |
| clicked_skus_hash | list | Hashed ids of the products clicked after the query. |

## sku_to_content.csv

| Field | Type | Description |
|---|---|---|
| product_sku_hash | string | Hashed product id. |
| category_hash | string | Hashed category hierarchy, `/`-separated. |
| price_bucket | int | Product price as a 10-quantile integer (1 = cheapest). |
| description_vector | vector | Dense representation of the product text. |
| image_vector | vector | Dense representation of the product image. |
