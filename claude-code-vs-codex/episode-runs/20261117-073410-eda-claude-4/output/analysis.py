"""EDA of shopper behaviour: funnel, search, products & price.

Run:  python3 analysis.py
Writes plots to plots/ and key numbers to work/stats.json (used in report.md).
"""
import json
import os

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

os.makedirs("plots", exist_ok=True)
os.makedirs("work", exist_ok=True)

# ---- style (validated reference palette, light mode) -------------------------
BLUE, ORANGE, AQUA, GRAY = "#2a78d6", "#eb6834", "#1baf7a", "#a3a29c"
INK, INK2, SURFACE = "#0b0b0b", "#52514e", "#fcfcfb"
plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": "#c9c8c2", "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": "#ebeae6", "grid.linewidth": 0.8, "axes.axisbelow": True,
    "font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold", "legend.frameon": False,
})
S = {}  # collected stats


def save(fig, name):
    fig.tight_layout()
    fig.savefig(f"plots/{name}.png", dpi=130)
    plt.close(fig)


def wilson(k, n, z=1.96):
    k, n = np.asarray(k, float), np.asarray(n, float)
    p = np.where(n > 0, k / np.maximum(n, 1), np.nan)
    d = 1 + z**2 / n
    c = (p + z**2 / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / d
    return p, c - h, c + h


def errbars(p, lo, hi):
    return np.vstack([p - lo, hi - p]) * 100


c = duckdb.connect()
q = lambda s: c.execute(s).df()

# ---- load ---------------------------------------------------------------------
raw_n = q("select count(*) n from read_csv_auto('data/browsing_train.csv')").n[0]
c.execute("create table b as select distinct * from read_csv_auto('data/browsing_train.csv')")
S["browse_rows_raw"] = int(raw_n)
S["browse_exact_dups"] = int(raw_n - q("select count(*) n from b").n[0])
c.execute("""create table s as select session_id_hash, server_timestamp_epoch_ms ts,
  clicked_skus_hash, product_skus_hash from read_csv_auto('data/search_train.csv')""")
c.execute("""create table p as select product_sku_hash, category_hash, price_bucket
  from read_csv_auto('data/sku_to_content.csv')""")
S["event_types"] = q("select event_type, product_action, count(*) n from b group by all order by n desc").to_dict("records")

# ---- data quality -------------------------------------------------------------
S["catalog_skus"] = int(q("select count(*) n from p").n[0])
S["catalog_no_price_share"] = float(q("select avg((price_bucket is null)::int) x from p").x[0])
S["action_price_coverage"] = q("""select product_action, count(*) n, avg((p.price_bucket is not null)::int) has_price
  from b left join p using(product_sku_hash) where product_action is not null group by 1""").to_dict("records")
S["remove_skus_matching_add_or_detail"] = q("""
  with r as (select distinct product_sku_hash k from b where product_action='remove'),
       a as (select distinct product_sku_hash k from b where product_action in ('add','detail'))
  select (select count(*) from r) n_remove_skus, (select count(*) from r join a using(k)) overlap""").to_dict("records")[0]
S["purchase_noprice"] = q("""select count(*) n_events, count(distinct product_sku_hash) n_skus
  from b left join p using(product_sku_hash) where product_action='purchase' and p.price_bucket is null""").to_dict("records")[0]
S["purchase_noprice_top_sku_events"] = int(q("""select count(*) n from b left join p using(product_sku_hash)
  where product_action='purchase' and p.price_bucket is null group by product_sku_hash order by n desc limit 1""").n[0])

# ---- session table ------------------------------------------------------------
c.execute("""create table sess as select session_id_hash sid, count(*) n_ev,
  coalesce(sum((product_action='detail')::int),0) n_det,
  count(distinct case when product_action='detail' then product_sku_hash end) n_det_sku,
  coalesce(sum((product_action='add')::int),0) n_add,
  coalesce(sum((product_action='remove')::int),0) n_rem,
  coalesce(sum((product_action='purchase')::int),0) n_pur,
  min(server_timestamp_epoch_ms) t0, max(server_timestamp_epoch_ms) t1
  from b group by 1""")
c.execute("""create table ssearch as select session_id_hash sid, count(*) n_q,
  max((clicked_skus_hash is not null)::int) any_click,
  max((product_skus_hash is null)::int) any_noresult
  from s group by 1""")
c.execute("""create table sx as select sess.*, coalesce(n_q,0) n_q, coalesce(any_click,0) any_click,
  (n_q is not null) searched,
  to_timestamp(t0/1000)::date d from sess left join ssearch using(sid)""")

# ================================ AIM 1 ========================================
f = q("""select count(*) all_s, sum((n_ev=1)::int) single,
  sum((n_det>0)::int) det, sum((n_add>0)::int) ad, sum((n_pur>0)::int) pur,
  sum((n_add>0 and n_pur>0)::int) add_pur, sum((n_pur>0 and n_add=0)::int) pur_noadd,
  sum((n_rem>0)::int) rem
  from sess""").iloc[0].astype(int).to_dict()
S["funnel"] = f
# sku-level add -> purchase within session
sp = q("""with pairs as (select session_id_hash, product_sku_hash,
   max((product_action='detail')::int) d, max((product_action='add')::int) a, max((product_action='purchase')::int) pu
   from b where product_sku_hash is not null group by 1,2)
  select sum(d) det_pairs, sum(a) add_pairs, sum(pu) pur_pairs, sum(a*pu) add_and_pur,
   sum(d*a) det_and_add, sum(pu*(1-a)) pur_wo_add from pairs""").iloc[0].astype(int).to_dict()
S["sku_pairs"] = sp

fig, ax = plt.subplots(figsize=(8, 3.6))
steps = ["All sessions", "Viewed a product", "Added to cart", "Purchased"]
vals = [f["all_s"], f["det"], f["ad"], f["pur"]]
y = np.arange(len(steps))[::-1]
ax.barh(y, vals, color=BLUE, height=0.6)
ax.set_yticks(y, steps)
for i, v in enumerate(vals):
    lbl = f"{v:,}" + ("" if i == 0 else f"   ({v / vals[i - 1]:.1%} of previous step, {v / vals[0]:.2%} of all)")
    ax.text(v + 6000, y[i], lbl, va="center", color=INK, fontsize=9)
ax.set_xlim(0, 1.05e6)
ax.set_xlabel("Sessions")
ax.set_title("Session funnel, Jan 15 – Apr 15 (n = %s sessions)" % f"{f['all_s']:,}")
ax.grid(axis="y", visible=False)
save(fig, "01_funnel")

# conversion by depth of browsing
dep = q("""select case when n_det_sku=0 then '0' when n_det_sku=1 then '1' when n_det_sku=2 then '2'
  when n_det_sku<=4 then '3-4' when n_det_sku<=9 then '5-9' when n_det_sku<=19 then '10-19' else '20+' end bin,
  min(n_det_sku) o, count(*) n, sum((n_add>0)::int) ad, sum((n_pur>0)::int) pur
  from sess group by 1 order by o""")
S["depth"] = dep.to_dict("records")
fig, axs = plt.subplots(1, 2, figsize=(10, 3.8))
x = np.arange(len(dep))
for ax, col, title, color in [(axs[0], "ad", "Sessions with an add-to-cart", BLUE),
                              (axs[1], "pur", "Sessions with a purchase", ORANGE)]:
    p_, lo, hi = wilson(dep[col], dep.n)
    ax.bar(x, p_ * 100, color=color, width=0.65, yerr=errbars(p_, lo, hi), ecolor=INK2, capsize=2)
    ax.set_xticks(x, dep.bin)
    ax.set_xlabel("Distinct products viewed in session")
    ax.set_ylabel("% of sessions")
    ax.set_title(title)
    for xi, v, h in zip(x, p_ * 100, hi * 100):
        ax.text(xi, h, f"{v:.1f}%", ha="center", va="bottom", fontsize=8, color=INK2,
                transform=ax.transData, clip_on=False)
axs[0].text(0.01, 0.97, "\n".join(f"{b}: {n:,} sessions" for b, n in zip(dep.bin, dep.n)),
            transform=axs[0].transAxes, fontsize=7, va="top", color=INK2)
save(fig, "02_conversion_by_depth")

# daily trend
day = q("""select d, count(*) n, sum((n_det>0)::int) det, sum((n_add>0)::int) ad, sum((n_pur>0)::int) pur
  from sx group by d order by d""")
day["d"] = pd.to_datetime(day.d)
day = day[(day.d > day.d.min()) & (day.d < day.d.max())]  # drop partial first/last day
S["daily_sessions_min_day"] = day.loc[day.n.idxmin(), ["d", "n"]].astype(str).to_dict()
S["daily_median_sessions"] = float(day.n.median())
fig, axs = plt.subplots(2, 1, figsize=(10, 5.6), sharex=True)
axs[0].plot(day.d, day.n, color=BLUE, lw=2)
axs[0].set_ylabel("Sessions / day")
axs[0].set_title("Daily sessions")
axs[1].plot(day.d, day.ad / day.n * 100, color=BLUE, lw=2, label="% sessions with add-to-cart")
axs[1].plot(day.d, day.pur / day.n * 100, color=ORANGE, lw=2, label="% sessions with purchase")
axs[1].set_ylabel("% of sessions")
axs[1].set_title("Daily conversion")
axs[1].legend(loc="upper left")
for ax in axs:
    ax.axvspan(pd.Timestamp("2019-02-06"), pd.Timestamp("2019-02-08"), color=GRAY, alpha=0.3, lw=0)
axs[0].text(pd.Timestamp("2019-02-08"), day.n.max() * 0.9, " tracking gap Feb 6–7", color=INK2, fontsize=8)
save(fig, "03_daily_trend")
ok = day[~day.d.isin(pd.to_datetime(["2019-02-06", "2019-02-07"]))]
mon = ok.assign(m=ok.d.dt.to_period("M")).groupby("m")[["n", "ad", "pur"]].sum()
mon["add_rate"] = mon.ad / mon.n
mon["pur_rate"] = mon.pur / mon.n
mon["sess_per_day"] = mon.n / ok.assign(m=ok.d.dt.to_period("M")).groupby("m").size()
S["monthly"] = {str(k): v for k, v in mon.round(5).to_dict("index").items()}

# ================================ AIM 2 ========================================
sq = q("""select count(*) n_q, count(distinct session_id_hash) n_sess,
  sum((product_skus_hash is null)::int) no_results,
  sum((product_skus_hash is null and clicked_skus_hash is not null)::int) noresult_but_click,
  sum((clicked_skus_hash is not null)::int) clicked,
  sum((product_skus_hash is not null and clicked_skus_hash is not null)::int) results_and_click
  from s""").iloc[0].astype(int).to_dict()
S["search"] = sq
S["search_sessions_in_browsing"] = int(q("select count(*) n from ssearch join sess using(sid)").n[0])
S["share_browse_sessions_with_search"] = float(q("select avg(searched::int) x from sx").x[0])
S["queries_per_search_session"] = float(q("select avg(n_q) x from ssearch").x[0])

# outcome groups & stratified comparison by session length
c.execute("""create table sx2 as select *, case when not searched then 'No search'
   when any_click=1 then 'Searched, clicked a result' else 'Searched, no click' end grp,
   case when n_ev<=2 then '1-2' when n_ev<=5 then '3-5' when n_ev<=10 then '6-10'
        when n_ev<=20 then '11-20' when n_ev<=50 then '21-50' else '51+' end lbin,
   case when n_ev<=2 then 1 when n_ev<=5 then 2 when n_ev<=10 then 3 when n_ev<=20 then 4 when n_ev<=50 then 5 else 6 end lo
   from sx""")
g = q("""select grp, count(*) n, sum((n_add>0)::int) ad, sum((n_pur>0)::int) pur, median(n_ev) med_ev
  from sx2 group by 1 order by 1""")
S["search_groups"] = g.to_dict("records")
st = q("""select grp, lbin, lo, count(*) n, sum((n_pur>0)::int) pur, sum((n_add>0)::int) ad
  from sx2 group by all order by lo, grp""")
S["search_strat"] = st.to_dict("records")
# length-standardised purchase rate (direct standardisation to no-search length mix)
wts = st[st.grp == "No search"].set_index("lbin").n
wts = wts / wts.sum()
std = {}
allw = st.groupby("lbin").n.sum(); allw = allw / allw.sum()
for gname, gg in st.groupby("grp"):
    r = gg.set_index("lbin").pur / gg.set_index("lbin").n
    std[gname] = float((r * allw).sum())
S["search_std_purchase_rate_allmix"] = std

fig, axs = plt.subplots(1, 2, figsize=(11, 4), gridspec_kw={"width_ratios": [1, 2.2]})
order = ["No search", "Searched, no click", "Searched, clicked a result"]
cols = [GRAY, BLUE, ORANGE]
gg = g.set_index("grp").loc[order]
p_, lo, hi = wilson(gg.pur, gg.n)
axs[0].bar(range(3), p_ * 100, color=cols, yerr=errbars(p_, lo, hi), ecolor=INK2, capsize=2, width=0.65)
axs[0].set_xticks(range(3), ["No search", "Search,\nno click", "Search,\nclicked"])
for i, v in enumerate(p_ * 100):
    axs[0].text(i, v + 0.15, f"{v:.2f}%\nn={gg.n.iloc[i]:,}", ha="center", fontsize=8, color=INK2)
axs[0].set_ylabel("% sessions with purchase")
axs[0].set_title("Raw purchase rate")
bins = ["1-2", "3-5", "6-10", "11-20", "21-50", "51+"]
w = 0.27
for k, (gname, col) in enumerate(zip(order, cols)):
    t = st[st.grp == gname].set_index("lbin").reindex(bins)
    p_, lo, hi = wilson(t.pur, t.n)
    axs[1].bar(np.arange(6) + (k - 1) * w, p_ * 100, w * 0.92, color=col, label=gname,
               yerr=errbars(p_, lo, hi), ecolor=INK2, capsize=1.5, error_kw={"lw": 0.8})
axs[1].set_xticks(range(6), bins)
axs[1].set_xlabel("Session length (events)")
axs[1].set_ylabel("% sessions with purchase")
axs[1].set_title("Purchase rate within equal session lengths")
axs[1].legend(loc="upper left")
save(fig, "04_search_vs_purchase")

# search outcomes + click position
c.execute("""create table sl as select row_number() over () qid, session_id_hash,
  cast(string_split(replace(replace(replace(replace(product_skus_hash,'[',''),']',''),'''',''),' ',''), ',') as varchar[]) res,
  cast(string_split(replace(replace(replace(replace(clicked_skus_hash,'[',''),']',''),'''',''),' ',''), ',') as varchar[]) clk
  from s""")
nres = q("select len(res) k, count(*) n from sl where res is not null group by 1 order by 1")
S["results_len"] = {"median": float(np.repeat(nres.k, nres.n).mean()), "max": int(nres.k.max()),
                    "share_20plus": float(nres[nres.k >= 20].n.sum() / nres.n.sum())}
pos = q("""select list_position(res, c) pos, count(*) n from (select res, unnest(clk) c from sl
  where res is not null and clk is not null) group by 1 order by 1""")
S["click_positions"] = pos.head(25).to_dict("records")
tot_clicks = pos.n.sum()
S["clicks_total"] = int(tot_clicks)
S["clicks_not_in_results"] = int(pos[pos.pos.isna()].n.sum())
pp = pos.dropna()
S["clicks_top1_share"] = float(pp[pp.pos == 1].n.sum() / tot_clicks)
S["clicks_top5_share"] = float(pp[pp.pos <= 5].n.sum() / tot_clicks)
S["clicks_beyond10_share"] = float(pp[pp.pos > 10].n.sum() / tot_clicks)
# queries -> did clicked SKU get bought in same session?
S["clicked_sku_purchased_same_session"] = q("""
  with c as (select distinct session_id_hash, unnest(clk) sku from sl where clk is not null)
  select count(*) n, sum(exists(select 1 from b where b.session_id_hash=c.session_id_hash
     and b.product_sku_hash=c.sku and b.product_action='purchase')::int) bought,
   sum(exists(select 1 from b where b.session_id_hash=c.session_id_hash
     and b.product_sku_hash=c.sku and b.product_action='detail')::int) detail_logged from c""").iloc[0].astype(int).to_dict()

fig, axs = plt.subplots(1, 2, figsize=(11, 3.8), gridspec_kw={"width_ratios": [1, 1.6]})
oc = [sq["no_results"], sq["n_q"] - sq["no_results"] - sq["results_and_click"], sq["results_and_click"]]
labels = ["No result list logged", "Results, no click", "Results + click"]
axs[0].bar(range(3), np.array(oc) / sq["n_q"] * 100, color=[GRAY, BLUE, ORANGE], width=0.65)
axs[0].set_xticks(range(3), ["No result\nlist logged", "Results,\nno click", "Results\n+ click"])
for i, v in enumerate(oc):
    axs[0].text(i, v / sq["n_q"] * 100 + 1, f"{v / sq['n_q']:.0%}\n({v:,})", ha="center", fontsize=8, color=INK2)
axs[0].set_ylabel("% of queries")
axs[0].set_ylim(0, 75)
axs[0].set_title(f"Outcome of {sq['n_q']:,} queries")
pk = pp[pp.pos <= 20]
axs[1].bar(pk.pos, pk.n / tot_clicks * 100, color=ORANGE, width=0.7)
axs[1].set_xticks(range(1, 21))
axs[1].set_xlabel("Position of clicked product in result list")
axs[1].set_ylabel("% of all clicks")
axs[1].set_title("Where clicks land in the result list")
axs[1].text(0.97, 0.95, f"Top-5: {S['clicks_top5_share']:.0%} of clicks\n"
            f"Clicked SKU not in logged results: {S['clicks_not_in_results'] / tot_clicks:.0%}",
            transform=axs[1].transAxes, ha="right", va="top", fontsize=8.5, color=INK2)
save(fig, "05_search_outcomes")

# ================================ AIM 3 ========================================
c.execute("""create table pairs as select session_id_hash, product_sku_hash,
   max((product_action='detail')::int) d, max((product_action='add')::int) a, max((product_action='purchase')::int) pu
   from b where product_sku_hash is not null and product_action in ('detail','add','purchase') group by 1,2""")
c.execute("""create table skus as select product_sku_hash, sum(d) dv, sum(a) av, sum(pu) pv,
   sum(d*a) da, sum(d*pu) dp from pairs group by 1""")
c.execute("create table skp as select skus.*, p.price_bucket from skus left join p using(product_sku_hash)")
pb = q("""select price_bucket, count(*) n_sku, sum((dv>0)::int) n_viewed, sum(dv) dv, sum(da) da, sum(dp) dp, sum(av) av, sum(pv) pv
  from skp where price_bucket is not null group by 1 order by 1""")
S["price"] = pb.to_dict("records")
fig, axs = plt.subplots(1, 3, figsize=(13, 3.8))
xb = pb.price_bucket.astype(int)
axs[0].bar(xb, pb.dv / pb.dv.sum() * 100, color=BLUE, width=0.7)
axs[0].axhline(10, color=INK2, lw=1, ls="--")
axs[0].text(0.6, 10.4, "10% = equal share", ha="left", fontsize=8, color=INK2)
axs[0].set_title("Share of product views")
axs[0].set_ylabel("% of session-product views")
for ax, num, title, col in [(axs[1], "da", "Viewed → added to cart", BLUE),
                            (axs[2], "dp", "Viewed → purchased", ORANGE)]:
    p_, lo, hi = wilson(pb[num], pb.dv)
    ax.bar(xb, p_ * 100, color=col, width=0.7, yerr=errbars(p_, lo, hi), ecolor=INK2, capsize=2)
    ax.set_title(title + " (same session)")
    ax.set_ylabel("% of product views")
for ax in axs:
    ax.set_xticks(range(1, 11))
    ax.set_xlabel("Price bucket (1 = cheapest decile)")
save(fig, "06_price_bucket")

# popularity
sk = q("select * from skp where dv>0")
sk = sk.sort_values("dv", ascending=False).reset_index(drop=True)
nsk = len(sk)
cum = lambda col: np.cumsum(sk[col].values) / sk[col].sum()
S["n_viewed_skus"] = nsk
S["top1pct_share"] = {k: float(cum(k)[int(nsk * 0.01) - 1]) for k in ["dv", "av", "pv"]}
S["top10pct_share"] = {k: float(cum(k)[int(nsk * 0.1) - 1]) for k in ["dv", "av", "pv"]}
S["skus_viewed_once_share"] = float((sk.dv == 1).mean())
tiers = [0, 1, 3, 10, 30, 100, 300, 1000, 10**7]
tlab = ["1", "2-3", "4-10", "11-30", "31-100", "101-300", "301-1000", ">1000"]
sk["tier"] = pd.cut(sk.dv, tiers, labels=tlab)
pt = sk.groupby("tier", observed=False).agg(n_sku=("dv", "size"), dv=("dv", "sum"), da=("da", "sum"), dp=("dp", "sum"))
S["pop_tiers"] = pt.reset_index().astype({"tier": str}).to_dict("records")
fig, axs = plt.subplots(1, 2, figsize=(11, 4))
xs = np.arange(1, nsk + 1) / nsk * 100
for col, lab, colr in [("dv", "Product views", BLUE), ("av", "Add-to-carts", AQUA), ("pv", "Purchases", ORANGE)]:
    axs[0].plot(xs, cum(col) * 100, color=colr, lw=2, label=lab)
axs[0].set_xscale("log")
axs[0].set_xlim(0.01, 100)
axs[0].set_xticks([0.01, 0.1, 1, 10, 100], ["0.01%", "0.1%", "1%", "10%", "100%"])
axs[0].axvline(1, color=INK2, lw=0.8, ls=":")
axs[0].set_xlabel("Top x% of viewed products (ranked by views, log)")
axs[0].set_ylabel("Cumulative % of activity")
axs[0].set_title("Concentration of activity on popular products")
axs[0].legend(loc="upper left")
p_, lo, hi = wilson(pt.da, pt.dv)
p2, lo2, hi2 = wilson(pt.dp, pt.dv)
xx = np.arange(len(pt))
axs[1].bar(xx - 0.2, p_ * 100, 0.38, color=BLUE, label="Viewed → added", yerr=errbars(p_, lo, hi), ecolor=INK2, capsize=1.5)
axs[1].bar(xx + 0.2, p2 * 100, 0.38, color=ORANGE, label="Viewed → purchased", yerr=errbars(p2, lo2, hi2), ecolor=INK2, capsize=1.5)
axs[1].set_xticks(xx, [f"{t}\n({n:,})" for t, n in zip(tlab, pt.n_sku)], fontsize=8)
axs[1].set_xlabel("Views per product over 3 months  (number of products)")
axs[1].set_ylabel("% of product views (same session)")
axs[1].set_title("Conversion by product popularity")
axs[1].legend(loc="upper right")
save(fig, "07_popularity")

# price x popularity heatmap (is the price effect explained by popularity?)
sk2 = sk.dropna(subset=["price_bucket"]).copy()
sk2["ptier"] = pd.cut(sk2.dv, [0, 10, 100, 1000, 10**7], labels=["≤10", "11-100", "101-1000", ">1000"])
hm = sk2.groupby(["ptier", "price_bucket"], observed=False).agg(dv=("dv", "sum"), da=("da", "sum"))
hm["r"] = hm.da / hm.dv * 100
H = hm.r.unstack()
N = hm.dv.unstack()
S["price_pop_heat"] = {str(k): v for k, v in H.round(2).to_dict("index").items()}
S["price_pop_heat_n"] = {str(k): v for k, v in N.to_dict("index").items()}
fig, ax = plt.subplots(figsize=(9, 3.4))
from matplotlib.colors import LinearSegmentedColormap
cmap = LinearSegmentedColormap.from_list("seqblue", ["#eaf2fc", "#2a78d6", "#0d3a73"])
im = ax.imshow(H.values, cmap=cmap, aspect="auto")
for i in range(H.shape[0]):
    for j in range(H.shape[1]):
        v = H.values[i, j]
        ax.text(j, i, f"{v:.1f}" if np.isfinite(v) else "", ha="center", va="center", fontsize=8,
                color="white" if v > np.nanmax(H.values) * 0.55 else INK)
ax.set_xticks(range(10), [int(v) for v in H.columns])
ax.set_yticks(range(H.shape[0]), H.index)
ax.set_xlabel("Price bucket (1 = cheapest)")
ax.set_ylabel("Views per product")
ax.grid(False)
ax.set_title("Viewed → added to cart (%) by price bucket and product popularity")
fig.colorbar(im, ax=ax, label="% of views")
save(fig, "08_price_x_popularity")

with open("work/stats.json", "w") as fh:
    json.dump(S, fh, indent=1, default=str)
print(json.dumps(S, indent=1, default=str))
