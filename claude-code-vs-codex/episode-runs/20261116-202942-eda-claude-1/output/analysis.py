"""EDA of shopper behaviour. Run `python prep.py` first, then `python analysis.py`.
Writes plots to plots/ and key numbers to work/stats.json."""
import json
import duckdb
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BLUE, ORANGE, GRAY, INK, INK2, SURF = "#2a78d6", "#eb6834", "#9a9893", "#0b0b0b", "#52514e", "#fcfcfb"
plt.rcParams.update({
    "figure.facecolor": SURF, "axes.facecolor": SURF, "axes.edgecolor": "#c9c8c3",
    "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": "#e6e5e0", "grid.linewidth": 0.8, "axes.axisbelow": True,
    "font.size": 10, "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
})
S = {}  # stats collected for the report


def save(fig, name):
    fig.tight_layout()
    fig.savefig(f"plots/{name}.png", dpi=130)
    plt.close(fig)


def wilson(k, n, z=1.96):
    k, n = np.asarray(k, float), np.asarray(n, float)
    p = k / n
    d = 1 + z**2 / n
    c = (p + z**2 / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / d
    return c - h, c + h


c = duckdb.connect()
q = lambda s: c.sql(s).df()
# --- load, drop exact duplicate rows (126 groups / 264 rows) ---
c.sql("create table b as select distinct * from 'work/browsing.parquet'")
c.sql("create table k as select * from 'work/sku.parquet'")
c.sql("""create table s as select session_id_hash sid, server_timestamp_epoch_ms ts,
  json_extract_string(replace(product_skus_hash,'''','"'),'$[*]') shown,
  json_extract_string(replace(clicked_skus_hash,'''','"'),'$[*]') clicked from 'work/search.parquet'""")
S["raw_rows"] = int(q("select count(*) n from 'work/browsing.parquet'").n[0])
S["dedup_rows"] = int(q("select count(*) n from b").n[0])

c.sql("""create table sess as select session_id_hash sid, count(*) n,
  min(server_timestamp_epoch_ms) t0, max(server_timestamp_epoch_ms) t1,
  count(*) filter (where product_action='detail') det, count(*) filter (where product_action='add') adds,
  count(*) filter (where product_action='purchase') pur, count(*) filter (where product_action='remove') rem,
  count(*) filter (where event_type='pageview') pv,
  count(distinct product_sku_hash) filter (where product_action='detail') nview
  from b group by 1""")
c.sql("alter table sess add column day date")
c.sql("update sess set day = cast(to_timestamp(t0/1000) as date)")
OUTAGE = ("2019-02-06", "2019-02-07")
c.sql(f"create view sv as select * from sess where day not in ('{OUTAGE[0]}','{OUTAGE[1]}')")

# =============================== AIM 1: FUNNEL ===============================
# Plot 1a: daily product-event volume & conversion -> exposes tracking outage
d = q("""select day, count(*) sess, sum(det) det, sum((pur>0)::int) conv, sum(n) ev from sess group by 1 order by 1""")
d["day"] = pd.to_datetime(d["day"])
d["det_per_sess"] = d.det / d.sess
d["cr"] = d.conv / d.sess
fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
ax = axes[0]
ax.plot(d.day, d.sess, color=BLUE, lw=2)
ax.set_title("Sessions per day"); ax.set_ylabel("sessions")
ax = axes[1]
ax.plot(d.day, d.cr * 100, color=BLUE, lw=2)
ax.set_title("Share of sessions with a purchase (%)"); ax.set_ylabel("% sessions")
for a in axes:
    a.axvspan(pd.Timestamp(OUTAGE[0]), pd.Timestamp(OUTAGE[1]) + pd.Timedelta(days=1), color=ORANGE, alpha=0.15, lw=0)
axes[0].annotate("6–7 Feb: product events missing\n(tracking outage, excluded)", xy=(pd.Timestamp("2019-02-07"), 1500),
                 xytext=(pd.Timestamp("2019-02-12"), 9500), color=INK2, fontsize=9, arrowprops=dict(arrowstyle="-", color=INK2))
save(fig, "1a_daily_sessions_conversion")
dd = d.set_index("day")
S["outage"] = {k: {"sess": int(dd.loc[k, "sess"]), "det": int(dd.loc[k, "det"]), "conv": int(dd.loc[k, "conv"])} for k in OUTAGE}
S["typical_det_per_sess"] = float(d.det_per_sess.median())
first2w = d[d.day < "2019-01-29"]; last2w = d[(d.day >= "2019-04-01") & (d.day < "2019-04-15")]
S["sess_day_first2w"] = float(first2w.sess.mean()); S["sess_day_last2w"] = float(last2w.sess.mean())
S["cr_first2w"] = float(first2w.conv.sum() / first2w.sess.sum()); S["cr_last2w"] = float(last2w.conv.sum() / last2w.sess.sum())
mar = d[(d.day >= "2019-03-13") & (d.day < "2019-04-10")]
S["cr_mid_mar_early_apr"] = float(mar.conv.sum() / mar.sess.sum())
S["sess_day_mid_mar_early_apr"] = float(mar.sess.mean())

# Plot 1b: session funnel
f = q("""select count(*) all_s, sum((n>1)::int) multi, sum((det>0)::int) det, sum((adds>0)::int) adds,
  sum((pur>0)::int) pur, sum((adds>0 and pur>0)::int) add_pur, sum((adds=0 and pur>0)::int) pur_noadd,
  sum((rem>0)::int) rem from sv""").iloc[0]
S["funnel"] = {k: int(v) for k, v in f.items()}
steps = [("All sessions", f.all_s), ("> 1 event\n(not a bounce)", f.multi), ("Viewed a product", f.det),
         ("Added to cart", f.adds), ("Purchased", f.pur)]
fig, ax = plt.subplots(figsize=(10, 4.6))
labels = [s[0] for s in steps]; vals = np.array([s[1] for s in steps], float)
ax.barh(labels[::-1], vals[::-1], color=BLUE, height=0.6)
for i, (lab, v) in enumerate(steps[::-1]):
    j = len(steps) - 1 - i
    txt = f"{v:,.0f}  ({v / vals[0]:.1%} of sessions"
    txt += f"; {v / vals[j - 1]:.1%} of previous step)" if j > 0 else ")"
    ax.text(v + vals[0] * 0.01, i, txt, va="center", fontsize=9, color=INK)
ax.set_xlim(0, vals[0] * 1.55); ax.set_xlabel("sessions (excl. 6–7 Feb outage)")
ax.set_title("Session funnel: most shoppers leave before adding to cart")
ax.grid(axis="y", visible=False)
save(fig, "1b_session_funnel")

# Plot 1c: purchase rate by depth of browsing (number of distinct products viewed)
e = q("""select case when nview>=10 then 10 else nview end v, count(*) s, sum((adds>0)::int) a, sum((pur>0)::int) p
         from sv group by 1 order by 1""")
lo, hi = wilson(e.p, e.s)
fig, ax = plt.subplots(figsize=(10, 4.2))
x = e.v.values
ax.plot(x, e.a / e.s * 100, color=ORANGE, lw=2, marker="o", ms=6, label="added to cart")
ax.plot(x, e.p / e.s * 100, color=BLUE, lw=2, marker="o", ms=6, label="purchased")
ax.fill_between(x, lo * 100, hi * 100, color=BLUE, alpha=0.15, lw=0)
ax.set_xticks(x); ax.set_xticklabels([str(int(v)) if v < 10 else "10+" for v in x])
ax.set_xlabel("distinct products viewed in session"); ax.set_ylabel("% of sessions")
ax.set_title("Sessions that view more products are more likely to add to cart and buy")
ax.legend(frameon=False, loc="upper left")
for xi, s_ in zip(x, e.s):
    ax.text(xi, -0.9, f"n={s_/1000:.0f}k" if s_ >= 1000 else f"n={s_}", ha="center", fontsize=7, color=INK2)
ax.set_ylim(-1.5, None)
save(fig, "1c_conversion_by_products_viewed")
S["depth"] = e.assign(add_rate=e.a / e.s, pur_rate=e.p / e.s).to_dict("records")

# purchase-without-add & cart removes data quality
S["remove_skus_linkable"] = q("""select count(distinct product_sku_hash) n_rem,
  count(distinct product_sku_hash) filter (where product_sku_hash in (select product_sku_hash from b where product_action in ('detail','add'))) linked
  from b where product_action='remove'""").iloc[0].to_dict()

# =============================== AIM 2: SEARCH ===============================
c.sql("""create table ss as select sid, count(*) nq, sum((shown is null)::int) noshown,
  sum((clicked is not null)::int) withclick from s group by 1""")
S["search_queries"] = int(q("select count(*) n from s").n[0])
S["search_sessions"] = int(q("select count(*) n from ss").n[0])
S["search_sessions_in_browsing"] = int(q("select count(*) n from ss join sess using(sid)").n[0])
S["q_no_results_share"] = float(q("select avg((shown is null)::int) x from s").x[0])
S["q_click_share"] = float(q("select avg((clicked is not null)::int) x from s").x[0])
S["clicked_not_in_shown_share"] = float(q("""select 1-avg((len(list_intersect(clicked, shown))=len(clicked))::int) x
  from s where clicked is not null and shown is not null""").x[0])

# search logging is missing/degraded 3-7 Feb (0 queries on 4 and 6 Feb) -> exclude so searchers are not mislabelled
S["search_daily_low"] = q("""select to_timestamp(ts/1000)::date d, count(*) n from s group by 1 having n<600 order by 1""").assign(d=lambda x: x.d.astype(str)).to_dict("records")
c.sql("""create table j as select sess.*, ss.nq is not null searched, coalesce(ss.nq,0) nq,
  coalesce(ss.noshown,0) noshown, coalesce(ss.withclick,0) withclick from sess left join ss using(sid)
  where day not between '2019-02-03' and '2019-02-07'""")
# Plot 2a: conversion search vs no-search, stratified by session depth
g = q("""select case when nview=0 then '0' when nview<=2 then '1–2' when nview<=5 then '3–5'
      when nview<=10 then '6–10' else '11+' end bucket, min(nview) o, searched,
      count(*) s, sum((pur>0)::int) p from j group by 1,3 order by 2,3""")
tot = q("select searched, count(*) s, sum((pur>0)::int) p, sum((adds>0)::int) a from j group by 1 order by 1")
S["search_overall"] = tot.to_dict("records")
S["search_share_of_sessions"] = float(tot.s[tot.searched].sum() / tot.s.sum())
S["search_share_of_buying_sessions"] = float(tot.p[tot.searched].sum() / tot.p.sum())
S["search_strat"] = g.to_dict("records")
fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), gridspec_kw={"width_ratios": [1, 2.6]})
ax = axes[0]
r = tot.p / tot.s * 100; l, h = wilson(tot.p, tot.s)
cols = [GRAY, BLUE]
ax.bar(["no search", "searched"], r, color=cols, width=0.55, yerr=[r - l * 100, h * 100 - r], capsize=4, ecolor=INK2)
for i, (v, hh) in enumerate(zip(r, h)): ax.text(i, hh * 100 + 0.1, f"{v:.2f}%", ha="center", fontsize=9)
ax.set_ylabel("% of sessions with a purchase"); ax.set_title("All sessions"); ax.grid(axis="x", visible=False)
ax = axes[1]
buckets = list(dict.fromkeys(g.bucket)); xb = np.arange(len(buckets)); w = 0.38
for k, (flag, col, lab) in enumerate([(False, GRAY, "no search"), (True, BLUE, "searched")]):
    sub = g[g.searched == flag].set_index("bucket").reindex(buckets)
    rr = sub.p / sub.s * 100; l, h = wilson(sub.p, sub.s)
    ax.bar(xb + (k - .5) * w, rr, width=w - 0.03, color=col, label=lab, yerr=[rr - l * 100, h * 100 - rr], capsize=3, ecolor=INK2)
    for xi, v, hh in zip(xb + (k - .5) * w, rr, h): ax.text(xi, hh * 100 + 0.2, f"{v:.1f}", ha="center", fontsize=8, color=INK2)
ax.set_xticks(xb); ax.set_xticklabels(buckets); ax.set_xlabel("distinct products viewed in session")
ax.set_title("Same comparison within equal browsing depth"); ax.legend(frameon=False); ax.grid(axis="x", visible=False)
fig.suptitle("Search sessions buy more often — also at equal browsing depth", x=0.01, ha="left", fontweight="bold")
save(fig, "2a_search_vs_conversion")

# Plot 2b: search outcome (no results / results no click / clicked) vs conversion + click-tracking change
c.sql("""create table so as select *, case when withclick>0 then 'clicked a result'
   when noshown=nq then 'only zero-result\nsearches' else 'saw results,\nno click recorded' end outcome from j where searched""")
o = q("""select outcome, count(*) s, sum((pur>0)::int) p, avg(nview) nv from so group by 1""")
order = ["only zero-result\nsearches", "saw results,\nno click recorded", "clicked a result"]
o = o.set_index("outcome").reindex(order).reset_index()
S["search_outcome"] = o.to_dict("records")
wk = q("""select date_trunc('week', to_timestamp(ts/1000))::date w, count(*) n, avg((shown is null)::int) nores,
   avg((clicked is not null)::int) clk from s group by 1 having count(*)>1000 order by 1""")
S["search_weekly"] = wk.assign(w=wk.w.astype(str)).to_dict("records")
fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
ax = axes[0]
rr = o.p / o.s * 100; l, h = wilson(o.p, o.s)
ax.bar(range(3), rr, color=[GRAY, GRAY, BLUE], width=0.55, yerr=[rr - l * 100, h * 100 - rr], capsize=4, ecolor=INK2)
for i, (v, n_, hh) in enumerate(zip(rr, o.s, h)): ax.text(i, hh * 100 + 0.15, f"{v:.1f}%\n(n={n_:,})", ha="center", fontsize=8)
ax.set_xticks(range(3)); ax.set_xticklabels(order, fontsize=9)
ax.set_ylabel("% of search sessions with a purchase"); ax.set_title("Purchase rate by search outcome"); ax.grid(axis="x", visible=False)
ax.set_ylim(0, rr.max() * 1.35)
ax = axes[1]
wk["w"] = pd.to_datetime(wk.w)
ax.plot(wk.w, wk.nores * 100, color=ORANGE, lw=2, marker="o", ms=5, label="queries with zero results")
ax.plot(wk.w, wk.clk * 100, color=BLUE, lw=2, marker="o", ms=5, label="queries with a recorded click")
ax.set_ylabel("% of queries"); ax.set_title("Weekly search quality"); ax.legend(frameon=False, loc="upper left")
ax.set_ylim(0, 45); ax.tick_params(axis="x", rotation=30)
ax.annotate("click logging jumps 11%→23%\nin one week (tracking change?)", xy=(pd.Timestamp("2019-01-28"), 23),
            xytext=(pd.Timestamp("2019-02-18"), 7), fontsize=8, color=INK2, arrowprops=dict(arrowstyle="-", color=INK2))
save(fig, "2b_search_outcomes")

# ========================= AIM 3: PRODUCTS & PRICE ==========================
c.sql("""create table sku as select product_sku_hash, count(*) filter (where product_action='detail') det,
   count(*) filter (where product_action='add') adds, count(*) filter (where product_action='purchase') pur from b
   where product_sku_hash is not null and product_action<>'remove' group by 1""")
c.sql("create table skuk as select sku.*, k.price_bucket, k.category_hash from sku left join k using(product_sku_hash)")
nop = q("""select product_sku_hash, det, adds, pur from skuk where price_bucket is null and pur>0 order by pur desc limit 3""")
S["unpriced_top_purchases"] = nop.to_dict("records")
S["purch_total"] = int(q("select sum(pur) x from skuk").x[0])
S["purch_unpriced"] = int(q("select sum(pur) x from skuk where price_bucket is null").x[0])
pb = q("""select price_bucket::int pb, count(*) filter (where det>0) skus_viewed, sum(det) det, sum(adds) adds, sum(pur) pur
          from skuk where price_bucket is not null group by 1 order by 1""")
S["price"] = pb.to_dict("records")
fig, axes = plt.subplots(1, 3, figsize=(12, 4))
specs = [("det", "detail views (thousands)", pb.det / 1000, None, GRAY),
         ("add", "add-to-cart per 100 detail views", pb.adds / pb.det * 100, wilson(pb.adds, pb.det), BLUE),
         ("pur", "purchases per 100 adds", pb.pur / pb.adds * 100, None, BLUE)]
for ax, (_, title, y, ci, col) in zip(axes, specs):
    ax.bar(pb.pb, y, color=col, width=0.7)
    if ci is not None:
        ax.errorbar(pb.pb, y, yerr=[y - ci[0] * 100, ci[1] * 100 - y], fmt="none", ecolor=INK2, capsize=2)
    ax.set_title(title, fontsize=10); ax.set_xticks(pb.pb); ax.set_xlabel("price bucket (1 = cheapest decile)")
    ax.grid(axis="x", visible=False)
fig.suptitle("Price level vs. attention, add-to-cart and purchase (SKU-level event counts)", x=0.01, ha="left", fontweight="bold")
save(fig, "3a_price_buckets")

# Plot 3b: popularity — add rate by SKU view-count decile + concentration
c.sql("create table pop as select *, ntile(10) over (order by det) dec from skuk where det>0")
pd_ = q("""select dec, count(*) n, min(det) mn, max(det) mx, sum(det) det, sum(adds) adds, sum(pur) pur from pop group by 1 order by 1""")
S["pop"] = pd_.to_dict("records")
srt = q("select det, pur from skuk where det>0 order by det desc")
S["n_skus_viewed"] = len(srt)
cumv = srt.det.cumsum() / srt.det.sum(); cump = srt.pur.cumsum() / srt.pur.sum()
top1 = int(len(srt) * 0.01); top10 = int(len(srt) * 0.10)
S["top1pct_view_share"] = float(cumv.iloc[top1 - 1]); S["top1pct_pur_share"] = float(cump.iloc[top1 - 1])
S["top10pct_view_share"] = float(cumv.iloc[top10 - 1]); S["top10pct_pur_share"] = float(cump.iloc[top10 - 1])
S["skus_never_added"] = float((q("select avg((adds=0)::int) x from skuk where det>0").x[0]))
fig, axes = plt.subplots(1, 2, figsize=(11, 4.3))
ax = axes[0]
pct = np.arange(1, len(srt) + 1) / len(srt) * 100
ax.plot(pct, cumv * 100, color=GRAY, lw=2, label="detail views")
ax.plot(pct, cump * 100, color=BLUE, lw=2, label="purchases")
ax.axvline(10, color=INK2, lw=0.8, ls="--")
ax.text(11, 8, f"top 10% of SKUs:\n{S['top10pct_view_share']:.0%} of views,\n{S['top10pct_pur_share']:.0%} of purchases", fontsize=8, color=INK2)
ax.set_xlabel("% of viewed SKUs (most viewed first)"); ax.set_ylabel("cumulative %"); ax.set_title("Demand is concentrated")
ax.legend(frameon=False, loc="lower right")
ax = axes[1]
c.sql("""create table pop2 as select *, case when price_bucket<=3 then 'cheap (1–3)' when price_bucket<=7 then 'mid (4–7)' else 'expensive (8–10)' end pg
   from pop where price_bucket is not null""")
p2 = q("""select pg, dec, sum(det) det, sum(adds) adds from pop2 group by 1,2 order by 1,2""")
S["pop_by_price"] = p2.to_dict("records")
S["pop_price_mix"] = q("""select dec, avg(price_bucket) avg_pb from pop2 group by 1 order by 1""").to_dict("records")
lab = [f"D{d_}\n{mn:.0f}–{mx:.0f}" if mn != mx else f"D{d_}\n{mn:.0f}" for d_, mn, mx in zip(pd_.dec, pd_.mn, pd_.mx)]
y = pd_.adds / pd_.det * 100
ax.plot(range(10), y, color=INK, lw=2.5, marker="o", ms=6, label="all viewed SKUs")
for pg, col in [("cheap (1–3)", ORANGE), ("mid (4–7)", "#1baf7a"), ("expensive (8–10)", BLUE)]:
    sub = p2[p2.pg == pg]
    ax.plot(sub.dec - 1, sub.adds / sub.det * 100, color=col, lw=2, marker="o", ms=5, label=f"price {pg}")
ax.legend(frameon=False, fontsize=8, ncol=2, loc="upper center"); ax.set_ylim(0, 12.5)
ax.set_xticks(range(10)); ax.set_xticklabels(lab, fontsize=7)
ax.set_xlabel("SKU popularity decile (range of detail views per SKU)"); ax.set_ylabel("add-to-cart per 100 detail views")
ax.set_title("Add-to-cart rate by popularity, per price group")
save(fig, "3b_popularity")

json.dump(S, open("work/stats.json", "w"), indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
print(json.dumps(S, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
