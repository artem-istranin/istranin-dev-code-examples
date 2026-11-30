"""EDA of shopper behaviour. Run: python analysis.py  -> plots/*.png + results.json"""
import json, duckdb, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BLUE, ORANGE, AQUA, GRAY = "#2a78d6", "#eb6834", "#1baf7a", "#9a9993"
INK, INK2, SURF = "#0b0b0b", "#52514e", "#fcfcfb"
plt.rcParams.update({"figure.facecolor": SURF, "axes.facecolor": SURF, "axes.edgecolor": "#c9c8c2",
    "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": "#ebeae6",
    "axes.axisbelow": True, "font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.titlelocation": "left", "legend.frameon": False})
R = {}
con = duckdb.connect()
def q(x): return con.sql(x).df()
def save(fig, name):
    fig.tight_layout(); fig.savefig(f"plots/{name}.png", dpi=130); plt.close(fig)

# ---------------- load + clean ----------------
raw_n = q("select count(*) n from read_csv_auto('data/browsing_train.csv')").n[0]
con.sql("create table b as select distinct *, to_timestamp(server_timestamp_epoch_ms/1000) ts from read_csv_auto('data/browsing_train.csv')")
R["browse_rows_raw"] = int(raw_n); R["browse_dupes"] = int(raw_n - q("select count(*) n from b").n[0])
con.sql("create table s as select session_id_hash, clicked_skus_hash, product_skus_hash, server_timestamp_epoch_ms from read_csv_auto('data/search_train.csv')")
con.sql("create table k as select * exclude(description_vector,image_vector) from read_csv_auto('data/sku_to_content.csv')")
# non-product line items: purchased SKUs that have no price/category and are never viewed
con.sql("""create table nonprod as select distinct b.product_sku_hash from b join k using(product_sku_hash)
           where product_action='purchase' and k.price_bucket is null""")
R["nonprod_skus"] = int(q("select count(*) n from nonprod").n[0])
R["nonprod_purch_events"] = int(q("select count(*) n from b where product_action='purchase' and product_sku_hash in (select * from nonprod)").n[0])
R["purch_events"] = int(q("select count(*) n from b where product_action='purchase'").n[0])
# remove-event SKUs do not match the SKUs of other events
R["remove_skus"], R["remove_skus_linkable"] = map(int, q("""with r as (select distinct product_sku_hash h from b where product_action='remove'),
  o as (select distinct product_sku_hash h from b where product_action in ('detail','add','purchase'))
  select (select count(*) from r) a, (select count(*) from r where h in (select h from o)) c""").iloc[0])

# session table
con.sql("""create table sess as select session_id_hash sid, count(*) n,
  count(*) filter (where product_action='detail') det, count(distinct product_sku_hash) filter (where product_action='detail') det_skus,
  count(*) filter (where product_action='add') a, count(*) filter (where product_action='purchase') p,
  min(ts) t0, (session_id_hash in (select session_id_hash from s)) searched from b group by 1""")
# ---------------- AIM 1: funnel ----------------
f = q("""select count(*) all_s, count(*) filter(where det>0) det, count(*) filter(where a>0) add_, count(*) filter(where p>0) pur,
  count(*) filter(where det>0 and a>0) det_add, count(*) filter(where det>0 and a>0 and p>0) det_add_pur,
  count(*) filter(where p>0 and a=0) pur_noadd from sess""").iloc[0].astype(int)
R["funnel"] = f.to_dict()
steps = ["All sessions", "Viewed a product", "Added to cart", "Purchased"]
vals = [f.all_s, f.det, f.add_, f.pur]
fig, ax = plt.subplots(figsize=(8, 4))
ax.barh(steps[::-1], vals[::-1], color=BLUE, height=0.6)
ax.set_xscale("log"); ax.set_xlim(1000, 3e7); ax.grid(axis="y", visible=False)
for i, v in enumerate(vals[::-1]):
    j = 3 - i
    lab = f"{v:,}  ({v/f.all_s:.1%} of sessions" + (f"; {v/vals[j-1]:.1%} of previous step)" if j > 0 else ")")
    ax.text(v * 1.08, i, lab, va="center", color=INK, fontsize=9)
ax.set_xlabel("Sessions (log scale)")
ax.set_title("Session funnel: the big drop is between viewing and adding to cart")
save(fig, "a1_funnel")

# conversion by browsing depth (distinct products viewed)
con.sql("""create table depth as select case when det_skus=0 then '0' when det_skus=1 then '1' when det_skus=2 then '2'
  when det_skus<=4 then '3-4' when det_skus<=9 then '5-9' when det_skus<=19 then '10-19' else '20+' end bin,
  count(*) n, avg((a>0)::int) add_rate, avg((p>0)::int) pur_rate from sess group by 1""")
d = q("select * from depth"); order = ["0","1","2","3-4","5-9","10-19","20+"]
d = d.set_index("bin").loc[order]; R["depth"] = d.reset_index().to_dict("records")
fig, axs = plt.subplots(1, 2, figsize=(10, 3.8))
axs[0].bar(order, d.n, color=GRAY, width=0.7); axs[0].set_title("Sessions by # distinct products viewed")
axs[0].set_ylabel("Sessions"); axs[0].grid(axis="x", visible=False)
for i, v in enumerate(d.n): axs[0].text(i, v, f"{v/d.n.sum():.0%}", ha="center", va="bottom", fontsize=8, color=INK2)
axs[1].plot(order, d.add_rate*100, "-o", color=BLUE, lw=2, ms=6, label="Added to cart")
axs[1].plot(order, d.pur_rate*100, "-o", color=ORANGE, lw=2, ms=6, label="Purchased")
for i in [1, 4, 6]:
    axs[1].annotate(f"{d.add_rate.iloc[i]:.1%}", (i, d.add_rate.iloc[i]*100), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=8)
    axs[1].annotate(f"{d.pur_rate.iloc[i]:.1%}", (i, d.pur_rate.iloc[i]*100), textcoords="offset points", xytext=(0, -13), ha="center", fontsize=8)
axs[1].set_ylabel("% of sessions"); axs[1].set_title("Add / purchase rate by # products viewed"); axs[1].legend()
for a in axs: a.set_xlabel("Distinct products viewed in session")
save(fig, "a1_depth")

# daily trend incl. tracking outage
dd = q("""select t0::date d, count(*) n, avg((a>0)::int) add_rate, avg((p>0)::int) pur_rate from sess group by 1 order by 1""")
dd["d"] = pd.to_datetime(dd.d); R["daily"] = {"first_full_week_sessions_per_day": float(dd.n.iloc[1:8].mean()),
   "last_full_week_sessions_per_day": float(dd.n.iloc[-8:-1].mean())}
wk = dd[(dd.d > dd.d.min()) & (dd.d < dd.d.max())]
out = wk[wk.d.isin(pd.to_datetime(["2019-02-06", "2019-02-07"]))]
R["outage"] = out[["n", "add_rate", "pur_rate"]].to_dict("records")
fig, axs = plt.subplots(2, 1, figsize=(10, 5.5), sharex=True)
axs[0].plot(wk.d, wk.n, color=GRAY, lw=2); axs[0].set_ylabel("Sessions / day"); axs[0].set_title("Daily sessions (dates shifted by the provider)")
axs[1].plot(wk.d, wk.add_rate*100, color=BLUE, lw=2, label="Added to cart")
axs[1].plot(wk.d, wk.pur_rate*100, color=ORANGE, lw=2, label="Purchased")
axs[1].set_ylabel("% of sessions"); axs[1].set_title("Daily session conversion"); axs[1].legend(loc="upper left", ncols=2)
for a in axs: a.axvspan(pd.Timestamp("2019-02-06"), pd.Timestamp("2019-02-08"), color="#f3d9cf", lw=0)
axs[0].text(pd.Timestamp("2019-02-08"), wk.n.max()*0.92, " tracking gap (Feb 6-7):\n almost no product events", fontsize=8, color=INK2)
axs[1].axvspan(pd.Timestamp("2019-04-11"), wk.d.max() + pd.Timedelta(days=1), color="#e8e7e2", lw=0)
axs[1].text(pd.Timestamp("2019-04-10"), 7.4, "step change from Apr 11 ", fontsize=8, color=INK2, ha="right")
save(fig, "a1_daily")
# monthly conversion (excl. outage days and partial first/last day)
m = q("""select date_trunc('month', t0)::date m, count(*) n, avg((a>0)::int) add_rate, avg((p>0)::int) pur_rate from sess
  where t0::date not in ('2019-02-06','2019-02-07') group by 1 order by 1""")
R["monthly"] = m.assign(m=m.m.astype(str)).to_dict("records")

# ---------------- AIM 2: search ----------------
sq = q("""select count(*) n, count(product_skus_hash) has_res, count(clicked_skus_hash) has_click,
  count(*) filter (where product_skus_hash is null and clicked_skus_hash is not null) click_no_res,
  count(distinct session_id_hash) ss, count(distinct session_id_hash) filter (where session_id_hash in (select sid from sess)) ss_matched from s""").iloc[0].astype(int)
R["search"] = sq.to_dict()
# per-session search outcome
con.sql("""create table ss as select session_id_hash sid, count(*) nq, bool_or(clicked_skus_hash is not null) clicked,
  bool_or(product_skus_hash is not null) any_res from s group by 1""")
con.sql("""create table sess2 as select sess.*, case when ss.sid is null then 'No search'
  when ss.clicked then 'Searched, clicked a result' when ss.any_res then 'Searched, results but no click'
  else 'Searched, only zero-result queries' end grp from sess left join ss using(sid)""")
g = q("select grp, count(*) n, avg((a>0)::int) add_rate, avg((p>0)::int) pur_rate, median(n) med_events from sess2 group by 1 order by n desc")
R["search_groups"] = g.to_dict("records")
fig, ax = plt.subplots(figsize=(9, 3.8))
order_g = ["No search", "Searched, only zero-result queries", "Searched, results but no click", "Searched, clicked a result"]
g = g.set_index("grp").loc[order_g]; y = np.arange(4)
ax.barh(y + 0.18, g.add_rate*100, 0.34, color=BLUE, label="Added to cart")
ax.barh(y - 0.18, g.pur_rate*100, 0.34, color=ORANGE, label="Purchased")
for i in range(4):
    ax.text(g.add_rate.iloc[i]*100 + 0.2, i + 0.18, f"{g.add_rate.iloc[i]:.1%}", va="center", fontsize=8)
    ax.text(g.pur_rate.iloc[i]*100 + 0.2, i - 0.18, f"{g.pur_rate.iloc[i]:.1%}", va="center", fontsize=8)
ax.set_yticks(y, [f"{o}\n(n={g.n.iloc[i]:,})" for i, o in enumerate(order_g)]); ax.invert_yaxis()
ax.set_xlabel("% of sessions"); ax.grid(axis="y", visible=False); ax.legend(loc="upper right")
ax.set_title("Session conversion by search outcome")
save(fig, "a2_search_outcome")

# search vs no-search within session-length strata (controls for engagement)
st = q("""select case when n<=5 then '1-5' when n<=10 then '6-10' when n<=20 then '11-20' when n<=50 then '21-50' else '51+' end bin,
  searched, count(*) n, avg((p>0)::int) pur_rate, avg((a>0)::int) add_rate from sess group by all""")
bins = ["1-5", "6-10", "11-20", "21-50", "51+"]
pv = st.pivot(index="bin", columns="searched", values=["pur_rate", "n", "add_rate"]).loc[bins]
R["search_strata"] = {b: {"pur_search": float(pv.loc[b, ("pur_rate", True)]), "pur_nosearch": float(pv.loc[b, ("pur_rate", False)]),
   "n_search": int(pv.loc[b, ("n", True)]), "n_nosearch": int(pv.loc[b, ("n", False)])} for b in bins}
R["search_overall"] = q("select searched, count(*) n, avg((p>0)::int) pur_rate, avg((a>0)::int) add_rate, median(n) med_events from sess group by 1").to_dict("records")
fig, ax = plt.subplots(figsize=(8, 3.8)); x = np.arange(len(bins))
ax.bar(x - 0.18, pv[("pur_rate", False)]*100, 0.34, color=GRAY, label="No search")
ax.bar(x + 0.18, pv[("pur_rate", True)]*100, 0.34, color=BLUE, label="Used search")
for i in range(len(bins)):
    for off, col in [(-0.18, False), (0.18, True)]:
        v = pv[("pur_rate", col)].iloc[i]*100; ax.text(i + off, v + 0.05, f"{v:.1f}%", ha="center", fontsize=8)
ax.set_xticks(x, bins); ax.set_xlabel("Events in session (engagement stratum)"); ax.set_ylabel("Purchase rate, % of sessions")
ax.grid(axis="x", visible=False); ax.legend(); ax.set_title("Purchase rate: search vs. no search, at equal session length")
save(fig, "a2_search_strata")

# click position within the results list
con.sql("""create table sl as select session_id_hash,
  string_split(regexp_replace(product_skus_hash, '[\\[\\]'' ]', '', 'g'), ',') res,
  string_split(regexp_replace(clicked_skus_hash, '[\\[\\]'' ]', '', 'g'), ',') clk from s
  where product_skus_hash is not null and clicked_skus_hash is not null""")
pos = q("select list_position(res, c) pos from (select res, unnest(clk) c from sl)")
R["click_pos"] = {"n_clicks": len(pos), "not_in_results": float(pos.pos.isna().mean()),
  "share_top1": float((pos.pos == 1).mean()), "share_top5": float((pos.pos <= 5).mean()), "share_top10": float((pos.pos <= 10).mean())}
R["result_len"] = q("select median(len(string_split(product_skus_hash, ','))) m from s where product_skus_hash is not null").m[0]
pp = pos.pos.dropna().astype(int).clip(upper=21).value_counts().sort_index()
fig, ax = plt.subplots(figsize=(8, 3.5))
ax.bar(pp.index, pp.values / len(pos) * 100, color=BLUE, width=0.75)
ax.set_xticks(range(1, 22), [str(i) for i in range(1, 21)] + ["21+"])
ax.set_xlabel("Position of clicked product in search results"); ax.set_ylabel("% of clicks"); ax.grid(axis="x", visible=False)
ax.set_title("Where search clicks land in the result list")
save(fig, "a2_click_position")

# ---------------- AIM 3: products & price ----------------
# unit: (session, sku) pairs with a detail view; did the same session add / purchase that sku?
con.sql("""create table ps as select session_id_hash, product_sku_hash,
  bool_or(product_action='detail') det, bool_or(product_action='add') ad, bool_or(product_action='purchase') pu
  from b where product_action in ('detail','add','purchase') group by all""")
pr = q("""select k.price_bucket pb, count(*) filter(where det) views, avg(ad::int) filter(where det) v2a,
  avg(pu::int) filter(where det) v2p, count(*) filter (where ad) adds, avg(pu::int) filter (where ad) a2p,
  count(*) filter (where pu) purchases
  from ps join k using(product_sku_hash) where k.price_bucket is not null group by 1 order by 1""")
cat_n = q("select price_bucket pb, count(*) n_cat from k where price_bucket is not null group by 1")
pr = pr.merge(cat_n, on="pb"); R["price"] = pr.to_dict("records")
fig, axs = plt.subplots(1, 3, figsize=(13, 3.8))
x = pr.pb.astype(int)
axs[0].bar(x - 0.2, pr.views/pr.views.sum()*100, 0.4, color=GRAY, label="Share of product views")
axs[0].bar(x + 0.2, pr.purchases/pr.purchases.sum()*100, 0.4, color=ORANGE, label="Share of purchases")
axs[0].axhline(10, color=INK2, lw=1, ls=":"); axs[0].text(0.6, 10.3, "catalog share (10% each)", fontsize=8, color=INK2)
axs[0].set_ylabel("%"); axs[0].legend(loc="upper left"); axs[0].grid(axis="x", visible=False)
axs[0].set_title("Views and purchases by price decile")
for a, col, c, t in [(axs[1], "v2a", BLUE, "View → add to cart (same session)"), (axs[2], "a2p", ORANGE, "Add → purchase (same session)")]:
    a.plot(x, pr[col]*100, "-o", color=c, lw=2, ms=6)
    for i in range(10):
        a.annotate(f"{pr[col].iloc[i]:.1%}", (x.iloc[i], pr[col].iloc[i]*100), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=7)
    a.set_ylim(0, pr[col].max()*100*1.2); a.set_ylabel("% of (session, product) pairs"); a.set_title(t)
for a in axs: a.set_xticks(x); a.set_xlabel("Price bucket (1 = cheapest decile)")
save(fig, "a3_price")

# popularity: concentration and conversion vs popularity
sk = q("""select product_sku_hash, count(*) filter(where det) views, count(*) filter(where ad and det) adds_v, count(*) filter(where pu) purchases
  from ps where product_sku_hash not in (select * from nonprod) group by 1""")
sk = sk.sort_values("views", ascending=False).reset_index(drop=True)
nviewed = (sk.views > 0).sum()
top1 = sk.head(int(nviewed * 0.01)); top10 = sk.head(int(nviewed * 0.10))
R["popularity"] = {"skus_viewed": int(nviewed), "catalog_skus": int(q("select count(*) n from k").n[0]),
  "top1pct_view_share": float(top1.views.sum() / sk.views.sum()), "top10pct_view_share": float(top10.views.sum() / sk.views.sum()),
  "top1pct_purch_share": float(top1.purchases.sum() / sk.purchases.sum()), "top10pct_purch_share": float(top10.purchases.sum() / sk.purchases.sum()),
  "skus_purchased": int((sk.purchases > 0).sum())}
v = sk[sk.views > 0].copy()
v["pbin"] = pd.cut(v.views, [0, 1, 4, 19, 99, 499, 1e9], labels=["1", "2-4", "5-19", "20-99", "100-499", "500+"])
pb = v.groupby("pbin", observed=True).agg(skus=("views", "size"), views=("views", "sum"), adds=("adds_v", "sum"), purch=("purchases", "sum"))
pb["v2a"] = pb.adds / pb.views; pb["p_per_1k"] = pb.purch / pb.views * 1000
R["pop_bins"] = pb.reset_index().astype({"pbin": str}).to_dict("records")
fig, axs = plt.subplots(1, 2, figsize=(10, 3.8))
cv = sk.views[sk.views > 0].cumsum() / sk.views.sum(); cp = sk.purchases[sk.views > 0].cumsum() / sk.purchases.sum()
xs = np.arange(1, len(cv) + 1) / len(cv) * 100
axs[0].plot(xs, cv * 100, color=GRAY, lw=2, label="Product views"); axs[0].plot(xs, cp * 100, color=ORANGE, lw=2, label="Purchases")
axs[0].plot([0, 100], [0, 100], color=INK2, lw=1, ls=":")
axs[0].axvline(10, color=INK2, lw=0.8); axs[0].text(25, 30, f"top 10% of viewed SKUs:\n{R['popularity']['top10pct_view_share']:.0%} of views, {R['popularity']['top10pct_purch_share']:.0%} of purchases", fontsize=8)
axs[0].set_xlabel("% of viewed SKUs (most viewed first)"); axs[0].set_ylabel("Cumulative %"); axs[0].legend(loc="center right")
axs[0].set_title("Demand concentration")
xi = np.arange(len(pb))
axs[1].plot(xi, pb.v2a * 100, "-o", color=BLUE, lw=2, ms=6, label="View → add to cart (%)")
for i in range(len(pb)): axs[1].annotate(f"{pb.v2a.iloc[i]:.1%}", (i, pb.v2a.iloc[i]*100), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=8)
axs[1].set_xticks(xi, [f"{l}\n({n:,} SKUs)" for l, n in zip(pb.index.astype(str), pb.skus)], fontsize=8)
axs[1].set_xlabel("SKU popularity: sessions viewing it"); axs[1].set_ylabel("View → add rate, %"); axs[1].set_ylim(0, pb.v2a.max()*130)
axs[1].set_title("Add-to-cart rate by product popularity")
save(fig, "a3_popularity")

# price x popularity: is the price effect just a popularity effect?
v2 = v.merge(k_pb := q("select product_sku_hash, price_bucket pb from k where price_bucket is not null"), on="product_sku_hash")
v2["pop3"] = pd.cut(v2.views, [0, 19, 99, 1e9], labels=["1-19 views", "20-99 views", "100+ views"])
v2["price3"] = pd.cut(v2.pb, [0, 3, 7, 10], labels=["cheap (1-3)", "mid (4-7)", "expensive (8-10)"])
hm = v2.groupby(["pop3", "price3"], observed=True).agg(views=("views", "sum"), adds=("adds_v", "sum"), skus=("views", "size"))
hm["v2a"] = hm.adds / hm.views
H = hm.v2a.unstack(); N = hm.skus.unstack()
R["price_pop"] = {f"{a}|{b}": {"v2a": float(hm.loc[(a, b), "v2a"]), "skus": int(hm.loc[(a, b), "skus"])} for a, b in hm.index}
from matplotlib.colors import LinearSegmentedColormap
cmap = LinearSegmentedColormap.from_list("blue", ["#eef4fc", "#2a78d6", "#0d3a73"])
fig, ax = plt.subplots(figsize=(7, 3.6))
im = ax.imshow(H.values * 100, cmap=cmap, aspect="auto", vmin=0)
for i in range(H.shape[0]):
    for j in range(H.shape[1]):
        val = H.values[i, j] * 100
        ax.text(j, i, f"{val:.1f}%\n{N.values[i, j]:,} SKUs", ha="center", va="center", fontsize=9,
                color="white" if val > 4 else INK)
ax.set_xticks(range(3), H.columns); ax.set_yticks(range(3), H.index); ax.grid(False)
ax.set_xlabel("Price level"); ax.set_ylabel("SKU popularity")
fig.colorbar(im, ax=ax, label="View → add rate, %")
ax.set_title("View → add rate by price level within popularity band")
save(fig, "a3_price_x_popularity")

json.dump(R, open("results.json", "w"), indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
print(json.dumps(R, indent=1, default=str))
