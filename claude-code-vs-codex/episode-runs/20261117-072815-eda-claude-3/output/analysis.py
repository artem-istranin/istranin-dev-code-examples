"""Reproducible EDA: python analysis.py  -> plots/*.png + results.txt"""
import os, warnings, json
warnings.filterwarnings('ignore')
import duckdb, numpy as np, pandas as pd, matplotlib
matplotlib.use('Agg'); import matplotlib.pyplot as plt

os.makedirs('plots', exist_ok=True)
BLUE, ORANGE, AQUA, GRAY, INK, INK2 = '#2a78d6', '#eb6834', '#1baf7a', '#b5b3ad', '#0b0b0b', '#52514e'
plt.rcParams.update({'figure.facecolor': '#fcfcfb', 'axes.facecolor': '#fcfcfb', 'axes.edgecolor': GRAY,
    'axes.spines.top': False, 'axes.spines.right': False, 'axes.grid': True, 'grid.color': '#e6e5e1',
    'grid.linewidth': .6, 'axes.axisbelow': True, 'text.color': INK, 'axes.labelcolor': INK2,
    'xtick.color': INK2, 'ytick.color': INK2, 'font.size': 10, 'axes.titlesize': 12, 'axes.titleweight': 'bold'})
out = open('results.txt', 'w')
def log(*a):
    s = ' '.join(str(x) for x in a); print(s); out.write(s + '\n')

con = duckdb.connect()
con.execute("create table b as select * from read_csv_auto('data/browsing_train.csv')")
con.execute("create table s as select session_id_hash, clicked_skus_hash, product_skus_hash, server_timestamp_epoch_ms from read_csv_auto('data/search_train.csv')")
con.execute("create table c as select product_sku_hash, category_hash, price_bucket from read_csv_auto('data/sku_to_content.csv')")
Q = lambda x: con.execute(x).df()

# ---------------- data quality ----------------
log('== DATA QUALITY ==')
log(Q("select event_type, product_action, count(*) n from b group by all order by n desc").to_string())
log('exact duplicate rows:', Q("select count(*)-count(distinct (session_id_hash,event_type,product_action,product_sku_hash,server_timestamp_epoch_ms,hashed_url)) d from b").d[0])
# remove-SKU mismatch
log(Q("""with r as (select distinct session_id_hash, product_sku_hash from b where product_action='remove'),
 a as (select distinct session_id_hash, product_sku_hash from b where product_action in ('add','detail'))
 select count(*) remove_pairs, avg((a.product_sku_hash is not null)::int) share_matching_add_or_detail_sku from r left join a using(session_id_hash, product_sku_hash)""").to_string())
# non-catalog purchase SKUs (never viewed / added)
nonprod = Q("""select product_sku_hash, count(*) n from b where product_action='purchase'
 and product_sku_hash not in (select product_sku_hash from b where product_action in ('detail','add'))
 group by 1 order by n desc""")
log('purchase SKUs never viewed/added:', len(nonprod), 'rows', nonprod.n.sum(), 'top2', nonprod.n.head(2).tolist())
NONPROD = tuple(nonprod.product_sku_hash[nonprod.n > 50])
con.execute(f"create table nonprod as select unnest({list(NONPROD)}) sku")

# ---------------- session table ----------------
con.execute("create table srch as select session_id_hash sid, count(*) nq, count_if(clicked_skus_hash is not null) nclick, count_if(product_skus_hash is null) nnores from s group by 1")
con.execute("""create table sess as with x as (select session_id_hash sid, count(*) n_ev,
 count_if(product_action='detail') det, count(distinct case when product_action='detail' then product_sku_hash end) det_sku,
 count_if(product_action='add') adds, count_if(product_action='remove') rem,
 count_if(product_action='purchase') pur,
 cast(to_timestamp(min(server_timestamp_epoch_ms)/1000) as date) d,
 dayofweek(to_timestamp(min(server_timestamp_epoch_ms)/1000)) dow
 from b group by 1)
 select x.*, (srch.sid is not null)::int searched, coalesce(nclick,0) nclick from x left join srch using(sid)""")
# sanity check: avg() must equal sum()/count()
chk = Q("select avg(case when adds>0 then 1.0 else 0 end) a, sum(case when adds>0 then 1 else 0 end)/count(*) b from sess where det_sku=0")
assert abs(chk.a[0]-chk.b[0]) < 1e-9, chk
OUT = "d not in ('2019-02-06','2019-02-07')"
S = Q("select * from sess"); S['d'] = pd.to_datetime(S.d)
S['added'] = (S.adds > 0).astype(float); S['bought'] = (S.pur > 0).astype(float)
SO = S[~S.d.isin(pd.to_datetime(['2019-02-06', '2019-02-07']))].copy()  # outage days excluded
assert SO.added.sum() == Q(f"select count(*) n from sess where adds>0 and {OUT}").n[0]
log('sessions >=199 events (likely truncated at ~200):', Q("select count(*) n from sess where n_ev>=199").n[0])
log('purchase sessions whose only purchases are non-catalog SKUs:', Q("select count(*) n from (select session_id_hash from b where product_action='purchase' group by 1 having count_if(product_sku_hash not in (select sku from nonprod))=0)").n[0])

# ---------------- AIM 1 FUNNEL ----------------
log('\n== FUNNEL ==')
f = pd.Series(dict(total=len(SO), single=(SO.n_ev == 1).sum(), det=(SO.det > 0).sum(), add=(SO.adds > 0).sum(),
  pur=(SO.pur > 0).sum(), add_pur=((SO.adds > 0) & (SO.pur > 0)).sum(), pur_noadd=((SO.pur > 0) & (SO.adds == 0)).sum()))
log(f.to_dict())
stages = ['All sessions', 'Viewed a product', 'Added to cart', 'Purchased']
vals = [f.total, f.det, f['add'], f.pur]
fig, ax = plt.subplots(figsize=(8, 4))
bars = ax.barh(stages[::-1], vals[::-1], color=BLUE, height=.6)
for i, (st, v) in enumerate(zip(stages[::-1], vals[::-1])):
    j = 3 - i
    lab = f'{v:,.0f}  ({v/f.total:.1%} of sessions'
    lab += ')' if j == 0 else f'; {v/vals[j-1]:.1%} of previous step)'
    ax.text(v + f.total*0.01, i, lab, va='center', color=INK, fontsize=9)
ax.set_xlim(0, f.total*1.6); ax.set_xlabel('Sessions'); ax.grid(axis='y', visible=False)
ax.set_title('Session funnel: the biggest drop is from view to cart')
fig.text(0.01, 0.01, f'Excludes 6–7 Feb (tracking outage). {f.pur_noadd:,.0f} of {f.pur:,.0f} purchasing sessions ({f.pur_noadd/f.pur:.0%}) have no add event in the same session.', fontsize=8, color=INK2)
fig.tight_layout(rect=(0, .04, 1, 1)); fig.savefig('plots/1_funnel.png', dpi=130); plt.close()

daily = S.groupby('d').agg(sess=('sid', 'size'), cr=('bought', 'mean'), ar=('added', 'mean')).reset_index()
daily['d'] = pd.to_datetime(daily.d)
log(daily.assign(w=daily.d.dt.to_period('M')).groupby('w').agg(sess=('sess', 'mean'), cr=('cr', 'mean')).to_string())
fig, (a1, a2) = plt.subplots(2, 1, figsize=(9, 5.5), sharex=True)
a1.plot(daily.d, daily.sess, color=BLUE, lw=2); a1.set_ylabel('Sessions per day'); a1.set_title('Traffic roughly halves over the quarter; purchase rate stays near 1%')
a2.plot(daily.d, daily.cr*100, color=ORANGE, lw=2, label='Purchase rate'); a2.plot(daily.d, daily.ar*100, color=BLUE, lw=2, label='Add-to-cart rate')
a2.set_ylabel('% of sessions'); a2.legend(frameon=False, loc='upper right')
for a in (a1, a2):
    a.axvspan(pd.Timestamp('2019-02-06'), pd.Timestamp('2019-02-08'), color=GRAY, alpha=.35, lw=0)
a1.text(pd.Timestamp('2019-02-08'), daily.sess.max()*0.9, ' tracking outage\n 6–7 Feb', color=INK2, fontsize=8)
fig.tight_layout(); fig.savefig('plots/1_daily.png', dpi=130); plt.close()

SO['bucket'] = pd.cut(SO.det_sku, [-1, 0, 1, 3, 6, 10, 20, 1e9], labels=['0', '1', '2-3', '4-6', '7-10', '11-20', '21+'])
dep = SO.groupby('bucket', observed=True).agg(n=('sid', 'size'), add_rate=('added', 'mean'), pur_rate=('bought', 'mean')).reset_index()
log(dep.to_string())
fig, ax = plt.subplots(figsize=(8, 4))
x = np.arange(len(dep)); w = .38
ax.bar(x - w/2 - .01, dep.add_rate*100, w, color=BLUE, label='Added to cart')
ax.bar(x + w/2 + .01, dep.pur_rate*100, w, color=ORANGE, label='Purchased')
ax.set_xticks(x, [f'{b}\n(n={n/1000:.0f}k)' if n >= 1000 else f'{b}\n(n={n})' for b, n in zip(dep.bucket, dep.n)])
ax.set_xlabel('Distinct products viewed in session'); ax.set_ylabel('% of sessions'); ax.legend(frameon=False)
ax.grid(axis='x', visible=False)
ax.set_title('Buying is concentrated in sessions that browse several products')
fig.tight_layout(); fig.savefig('plots/1_depth.png', dpi=130); plt.close()

dow = SO.groupby('dow').agg(n=('sid', 'size'), cr=('bought', 'mean'))
log(dow.to_string())

# ---------------- AIM 2 SEARCH ----------------
log('\n== SEARCH ==')
sq = Q("""select count(*) q, sum((product_skus_hash is null)::int) nores, sum((clicked_skus_hash is not null)::int) clicked,
  sum((product_skus_hash is null and clicked_skus_hash is not null)::int) click_nores,
  count(distinct session_id_hash) sessions,
  count(distinct case when session_id_hash not in (select sid from sess) then session_id_hash end) s_missing
  from s""").iloc[0]
log(sq.to_dict())
log('share of browsing sessions with search:', SO.searched.mean())
# per-query outcome
qo = Q("""select case when product_skus_hash is null and clicked_skus_hash is null then 'No results logged, no click'
   when product_skus_hash is null then 'No results logged, click'
   when clicked_skus_hash is null then 'Results, no click' else 'Results, click' end k, count(*) n from s group by 1""")
log(qo.to_string())
# purchase rate by session search outcome
SO['k'] = np.where(SO.searched == 0, 'No search', np.where(SO.nclick > 0, 'Searched, clicked a result', 'Searched, no click'))
so = SO.groupby('k').agg(n=('sid', 'size'), add_rate=('added', 'mean'), pur_rate=('bought', 'mean'), med_ev=('n_ev', 'median')).reset_index()
log(so.to_string())
# stratify by session depth
SO['b'] = pd.cut(SO.n_ev, [0, 5, 10, 20, 40, 1e9], labels=['1-5', '6-10', '11-20', '21-40', '41+'])
SO['o'] = SO.b.cat.codes
st = SO.groupby(['o', 'b', 'searched'], observed=True).agg(n=('sid', 'size'), pur_rate=('bought', 'mean')).reset_index()
log(st.to_string())
pv = st.pivot(index=['o', 'b'], columns='searched', values=['pur_rate', 'n']).sort_index()
fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2), gridspec_kw={'width_ratios': [1, 1.4]})
so_ = so.set_index('k').loc[['No search', 'Searched, no click', 'Searched, clicked a result']]
a1.bar(range(3), so_.pur_rate*100, color=[GRAY, BLUE, BLUE], width=.6)
for i, (r, n) in enumerate(zip(so_.pur_rate, so_.n)):
    a1.text(i, r*100 + .05, f'{r:.2%}\nn={n:,}', ha='center', fontsize=8.5, color=INK)
a1.set_xticks(range(3), ['No search', 'Searched,\nno click', 'Searched,\nclicked result']); a1.set_ylabel('% of sessions with a purchase')
a1.set_title('Raw purchase rate'); a1.grid(axis='x', visible=False); a1.set_ylim(0, so_.pur_rate.max()*100*1.3)
x = np.arange(len(pv)); w = .38
a2.bar(x - w/2 - .01, pv['pur_rate'][0]*100, w, color=GRAY, label='No search')
a2.bar(x + w/2 + .01, pv['pur_rate'][1]*100, w, color=BLUE, label='Searched')
a2.set_xticks(x, [f'{b}' for _, b in pv.index]); a2.set_xlabel('Events in session'); a2.legend(frameon=False)
a2.set_title('Same comparison within session-length bands'); a2.set_ylabel('% of sessions with a purchase'); a2.grid(axis='x', visible=False)
fig.suptitle('Search is associated with buying, but much of the gap is session length', fontweight='bold')
fig.tight_layout(); fig.savefig('plots/2_search_purchase.png', dpi=130); plt.close()

# click position
qq = Q("select product_skus_hash p, clicked_skus_hash c from s where product_skus_hash is not null")
import ast
nres, ranks = [], []
for p, c in zip(qq.p, qq.c):
    pl = ast.literal_eval(p); nres.append(len(pl))
    if isinstance(c, str):
        idx = {k: i for i, k in enumerate(pl)}
        for k in ast.literal_eval(c):
            ranks.append(idx.get(k, -1) + 1)
ranks = np.array(ranks); nres = np.array(nres)
log('results per query median/p90:', np.median(nres), np.percentile(nres, 90), 'clicks:', len(ranks),
    'clicked sku not in results list:', (ranks == 0).mean(), 'top1', (ranks == 1).mean(), 'top3', ((ranks >= 1) & (ranks <= 3)).mean(),
    'top10', ((ranks >= 1) & (ranks <= 10)).mean())
fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4), gridspec_kw={'width_ratios': [1, 1.3]})
qo['k'] = qo.k.replace({'No results logged, click': 'No results logged'}).replace({'No results logged, no click': 'No results logged'}); qo = qo.groupby('k', as_index=False).n.sum()
order = ['Results, click', 'Results, no click', 'No results logged']
qo_ = qo.set_index('k').reindex(order).fillna(0)
a1.barh(range(3)[::-1], qo_.n/qo_.n.sum()*100, color=[BLUE, GRAY, GRAY], height=.6)
for i, v in zip(range(3)[::-1], qo_.n/qo_.n.sum()*100):
    a1.text(v + 1, i, f'{v:.1f}%', va='center', fontsize=9)
a1.set_yticks(range(3)[::-1], order); a1.set_xlabel('% of queries'); a1.set_xlim(0, 80); a1.grid(axis='y', visible=False)
a1.set_title(f'Outcome of {int(sq.q):,} search queries')
rk = pd.Series(ranks[ranks > 0]).clip(upper=21).value_counts().sort_index()
a2.bar(rk.index, rk.values/len(ranks)*100, color=BLUE, width=.8)
a2.set_xticks([1, 5, 10, 15, 21], ['1', '5', '10', '15', '21+']); a2.set_xlabel('Position of clicked product in result list')
a2.set_ylabel('% of clicks'); a2.grid(axis='x', visible=False); a2.set_title('Clicks concentrate on the first positions')
fig.tight_layout(); fig.savefig('plots/2_search_quality.png', dpi=130); plt.close()

# ---------------- AIM 3 PRODUCTS & PRICE ----------------
log('\n== PRODUCTS ==')
con.execute(f"""create table sp as select session_id_hash, product_sku_hash,
  max((product_action='detail')::int) det, max((product_action='add')::int) add, max((product_action='purchase')::int) pur
  from b where product_action in ('detail','add','purchase') and product_sku_hash not in (select sku from nonprod)
  and cast(to_timestamp(server_timestamp_epoch_ms/1000) as date) not in ('2019-02-06','2019-02-07') group by 1,2""")
pr = Q("""select price_bucket, count(*) n, sum(add)/count(*) add_rate, sum(pur)/count(*) pur_rate, sum(add) adds, sum(pur) purs
  from sp join c using(product_sku_hash) where det=1 and price_bucket is not null group by 1 order by 1""")
log(pr.to_string())
# within-category check: top-level category, rank price within category
cat = Q("""select split_part(category_hash,'/',1) cat, price_bucket, count(*) n, sum(add)/count(*) add_rate
  from sp join c using(product_sku_hash) where det=1 and price_bucket is not null group by 1,2""")
topc = cat.groupby('cat').n.sum().sort_values(ascending=False)
log('top-level categories:', len(topc), 'share of views top5:', (topc.head(5).sum()/topc.sum()).round(3))
cat['lowhigh'] = np.where(cat.price_bucket <= 5, 'low', 'high')
ch = cat[cat.cat.isin(topc.head(10).index)].groupby(['cat', 'lowhigh']).apply(lambda g: np.average(g.add_rate, weights=g.n)).unstack()
log('add rate low(1-5) vs high(6-10) price within top-10 categories:\n', ch.round(4).to_string(),
    '\n categories where low>high:', int((ch['low'] > ch['high']).sum()), 'of', len(ch))
fig, ax = plt.subplots(figsize=(8, 4))
x = np.arange(1, 11); w = .38
ax.bar(x - w/2 - .01, pr.add_rate*100, w, color=BLUE, label='Added to cart')
ax.bar(x + w/2 + .01, pr.pur_rate*100, w, color=ORANGE, label='Purchased')
ax.set_xticks(x, [str(i) for i in x]); ax.set_xlabel('Price bucket (1 = cheapest decile, 10 = most expensive)')
ax.set_ylabel('% of product views (session × product)'); ax.legend(frameon=False); ax.grid(axis='x', visible=False)
ax.set_title('Cheaper products are added and bought more often per view')
fig.text(0.01, 0.01, f'n = {pr.n.sum():,} viewed session–product pairs with a known price; non-product purchase SKUs and 6–7 Feb excluded.', fontsize=8, color=INK2)
fig.tight_layout(rect=(0, .04, 1, 1)); fig.savefig('plots/3_price.png', dpi=130); plt.close()

# popularity
sk = Q("""select product_sku_hash, any_value(price_bucket) price_bucket, sum(det) views, sum(add) adds, sum(pur) purs
  from sp left join c using(product_sku_hash) where det=1 group by 1""")
sk = sk[sk.views > 0].sort_values('views', ascending=False).reset_index(drop=True)
cumv = sk.views.cumsum()/sk.views.sum(); 
sk_p = sk.sort_values('purs', ascending=False); cump = sk_p.purs.cumsum()/sk_p.purs.sum()
n = len(sk)
log('viewed SKUs', n, 'top1% share views', round(cumv.iloc[int(n*.01)], 3), 'top10% views', round(cumv.iloc[int(n*.1)], 3),
    'top1% share purchases', round(cump.iloc[int(n*.01)], 3), 'skus with >=1 purchase', int((sk.purs > 0).sum()))
bins = [0, 1, 3, 10, 30, 100, 300, 1e9]; labels = ['1', '2-3', '4-10', '11-30', '31-100', '101-300', '300+']
sk['pb'] = pd.cut(sk.views, bins, labels=labels)
pop = sk.groupby('pb', observed=True).agg(skus=('views', 'size'), views=('views', 'sum'), adds=('adds', 'sum'), purs=('purs', 'sum'))
pop['add_rate'] = pop.adds/pop.views; pop['pur_rate'] = pop.purs/pop.views
log(pop.to_string())
fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2))
a1.plot(np.arange(1, n+1)/n*100, cumv*100, color=BLUE, lw=2, label='Product views')
a1.plot(np.arange(1, len(cump)+1)/n*100, cump.values*100, color=ORANGE, lw=2, label='Purchases')
a1.set_xscale('log'); a1.set_xlabel('Top % of viewed products (log scale)'); a1.set_ylabel('Cumulative % of total')
a1.legend(frameon=False, loc='lower right'); a1.set_title('Demand is concentrated in a small head')
# popularity effect within price tiers (checks price confounding)
sk['tier'] = pd.cut(sk.price_bucket, [0, 3, 7, 10], labels=['cheap 1-3', 'mid 4-7', 'expensive 8-10'])
pt = sk.groupby(['tier', 'pb'], observed=True)[['views', 'adds']].sum(); pt['add_rate'] = pt.adds/pt.views
log('add rate by popularity within price tier:\n', pt.add_rate.unstack().round(3).to_string())
log('median price bucket by popularity:', sk.groupby('pb', observed=True).price_bucket.median().to_dict())
x = np.arange(len(pop))
a2.plot(x, pop.add_rate*100, color=GRAY, lw=2, ls='--', marker='o', ms=5, label='All products')
for col, t in zip([AQUA, BLUE, ORANGE], ['cheap 1-3', 'mid 4-7', 'expensive 8-10']):
    r = pt.add_rate.unstack().loc[t].reindex(pop.index)
    a2.plot(x, r*100, color=col, lw=2, marker='o', ms=5, label=f'Price bucket {t.split()[1]}')
    a2.text(x[-1] + .15, r.dropna().iloc[-1]*100, t.split()[0], va='center', fontsize=8.5, color=INK)
a2.set_xticks(x, [f'{l}\n({s_:,})' for l, s_ in zip(pop.index, pop.skus)], fontsize=8)
a2.set_xlim(-.3, len(x) + .6)
a2.set_xlabel('Product views in quarter (number of SKUs)'); a2.set_ylabel('Add-to-cart rate per view (%)'); a2.legend(frameon=False, fontsize=8, loc='center left', bbox_to_anchor=(0.42, 0.66))
a2.set_title('Popularity effect vanishes within price tiers')
fig.tight_layout(); fig.savefig('plots/3_popularity.png', dpi=130); plt.close()
# price x popularity confound
pp = Q("""select sum(det) views, price_bucket from sp join c using(product_sku_hash) where price_bucket is not null group by 2 order by 2""")
log('views by price bucket:', pp.views.tolist())
out.close()

late = S[S.d >= '2019-04-11']; early = S[(S.d >= '2019-03-15') & (S.d < '2019-04-11')]
with open('results.txt', 'a') as o:
    o.write(f"add rate 11-15 Apr {late.added.mean():.4f} vs 15 Mar-10 Apr {early.added.mean():.4f}; purchase {late.bought.mean():.4f} vs {early.bought.mean():.4f}\n")
