#!/usr/bin/env python3
"""Reproduce report.md, plots/*.png and metrics.json with: python eda.py

Inputs are read-only CSVs in data/. No network access. Uses a temporary DuckDB
file (deleted after execution), a 3 GB DuckDB memory limit, and four threads.
Dependencies: duckdb, pandas, numpy, matplotlib. Python 3.12+.

Definitions:
* A session is the supplied session ID; shoppers cannot be identified across sessions.
* A view is product_action='detail', not the paired generic pageview.
* Exact duplicate browsing rows are removed; repeated non-identical events remain.
* A session-SKU pair contributes at most once per outcome. Ordered stages require
  strictly increasing timestamps within the same supplied session. Later purchase
  after a view need not have a recorded add unless called a complete chain.
* Search null list fields mean no recorded payload, not proven zero results/clicks.
* Purchase means a front-end purchase event, not a validated order, unit, or revenue.
* Price buckets are ordinal catalog deciles; monetary prices are unavailable.
* Popularity ranks first-30-day viewed SKUs; later outcomes use later first-view pairs.
  Ties are broken reproducibly by SKU. 'Newly viewed' does not imply a new listing.
All rates are descriptive; there are no causal estimates or independence-based CIs.
"""
from pathlib import Path
import ast
import json
import tempfile
import duckdb
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'plots'; OUT.mkdir(exist_ok=True)
BLUE='#2463a6'; TEAL='#17856a'; ORANGE='#dc8b26'; PURPLE='#8361a8'; RED='#bc4b51'; GRAY='#778591'; DARK='#21384a'
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.titlesize':12,'axes.labelsize':10,
 'axes.spines.top':False,'axes.spines.right':False,'axes.titleweight':'bold','axes.labelcolor':DARK,
 'text.color':DARK,'xtick.color':DARK,'ytick.color':DARK,'figure.facecolor':'white','axes.facecolor':'white',
 'savefig.facecolor':'white','axes.grid':True,'grid.alpha':.18,'axes.axisbelow':True})
metrics={}
def record(name,df):
    metrics[name]=json.loads(df.to_json(orient='records',date_format='iso'))
    return df

def pct(x,n): return 100*x/n if n else np.nan

def num(x): return f'{int(x):,}'

def save(fig,name,title,footer='',bottom=.16,top=.86):
    fig.suptitle(title,x=.055,y=.98,ha='left',fontsize=17,fontweight='bold')
    fig.subplots_adjust(left=.075,right=.975,top=top,bottom=bottom,wspace=.33,hspace=.5)
    if footer: fig.text(.055,.025,footer,ha='left',va='bottom',fontsize=9,color=DARK,linespacing=1.5)
    fig.savefig(OUT/name,dpi=170,bbox_inches='tight',pad_inches=.2)
    plt.close(fig)

def labels(ax,bars,fmt='{:.2f}%',dy=0):
    for b in bars:
        ax.annotate(fmt.format(b.get_height()),(b.get_x()+b.get_width()/2,b.get_height()),xytext=(0,4+dy),
                    textcoords='offset points',ha='center',va='bottom',fontsize=10)

with tempfile.TemporaryDirectory(prefix='shopper_eda_') as tmp:
    con=duckdb.connect(str(Path(tmp)/'work.duckdb'))
    con.execute("SET memory_limit='3GB'"); con.execute('SET threads=4'); con.execute("SET TimeZone='UTC'")
    def q(name,sql): return record(name,con.execute(sql).fetchdf())
    def scalar(sql): return con.execute(sql).fetchone()[0]
    print('Reading CSVs and reconstructing paths...',flush=True)
    for name,f,cols in [('braw','browsing_train.csv','*'),('sraw','search_train.csv','session_id_hash,server_timestamp_epoch_ms,clicked_skus_hash,product_skus_hash'),('catalog','sku_to_content.csv','product_sku_hash,category_hash,price_bucket')]:
        # Paths are supplied as query parameters, not interpolated SQL strings.
        con.execute(f'CREATE TABLE {name} AS SELECT {cols} FROM read_csv(?,header=true,all_varchar=true)',[str(ROOT/'data'/f)])
    assert scalar('SELECT count(*)-count(DISTINCT product_sku_hash) FROM catalog')==0,'Duplicate/missing catalog SKU'
    for t in ('braw','sraw'):
        assert scalar(f'SELECT count(*) FROM {t} WHERE session_id_hash IS NULL OR try_cast(server_timestamp_epoch_ms AS BIGINT) IS NULL')==0,'Invalid session or timestamp'
    assert scalar("SELECT count(*) FROM catalog WHERE price_bucket IS NOT NULL AND (try_cast(price_bucket AS DOUBLE) IS NULL OR cast(price_bucket AS DOUBLE) NOT IN (1,2,3,4,5,6,7,8,9,10))")==0
    con.execute('CREATE TABLE b AS SELECT DISTINCT * EXCLUDE(server_timestamp_epoch_ms),cast(server_timestamp_epoch_ms AS BIGINT) ts FROM braw')
    # Projection is unique on this dataset; therefore no query-vector-distinct rows
    # are collapsed. Fail rather than make that assumption for changed input files.
    assert scalar('SELECT count(*) FROM sraw')==scalar('SELECT count(*) FROM (SELECT DISTINCT * FROM sraw)'), 'Search duplicates need full-vector audit'
    con.execute('CREATE TABLE s AS SELECT * EXCLUDE(server_timestamp_epoch_ms),cast(server_timestamp_epoch_ms AS BIGINT) ts FROM sraw')
    con.execute('''CREATE TABLE sessions AS SELECT session_id_hash,min(ts) first_ts,max(ts) last_ts,count(*) events,
      min(ts) filter(where product_action='detail') first_detail,min(ts) filter(where product_action='add') first_add,min(ts) filter(where product_action='purchase') first_purchase,
      count(*) filter(where product_action='detail') details,count(*) filter(where product_action='add') adds,count(*) filter(where product_action='purchase') purchases FROM b GROUP BY 1''')
    con.execute('''CREATE TABLE pairs AS SELECT session_id_hash,product_sku_hash,min(ts) filter(where product_action='detail') first_detail,
      min(ts) filter(where product_action='add') first_add,min(ts) filter(where product_action='purchase') first_purchase,
      count(*) filter(where product_action='detail') details,count(*) filter(where product_action='add') adds,count(*) filter(where product_action='purchase') purchases,
      count(*) filter(where product_action='remove') removes FROM b WHERE product_sku_hash IS NOT NULL GROUP BY 1,2''')
    for table,base,keys in [('pair_paths','pairs',['session_id_hash','product_sku_hash']),('session_paths','sessions',['session_id_hash'])]:
        join=' AND '.join(f'b.{k}=p.{k}' for k in keys)
        con.execute(f'''CREATE TABLE {table} AS WITH a AS (SELECT p.*,(SELECT min(b.ts) FROM b WHERE {join} AND b.product_action='add' AND b.ts>p.first_detail) ordered_add FROM {base} p)
        SELECT p.*,(SELECT min(b.ts) FROM b WHERE {join} AND b.product_action='purchase' AND b.ts>p.ordered_add) ordered_purchase,
        (SELECT min(b.ts) FROM b WHERE {join} AND b.product_action='purchase' AND b.ts>p.first_detail) purchase_after_detail,
        (SELECT min(b.ts) FROM b WHERE {join} AND b.product_action='purchase' AND b.ts>p.first_add) purchase_after_add FROM a p''')
    print('Parsing search lists...',flush=True)
    parse_counts={'missing_results':0,'missing_clicks':0,'explicit_empty_results':0,'explicit_empty_clicks':0,
                  'duplicate_click_rows':0,'duplicate_result_rows':0,'clicked_entries':0,'unique_clicked_entries':0,'outside_entries':0}
    rows=[]
    for i,r in enumerate(con.execute('SELECT * FROM s').fetchdf().itertuples(index=False)):
        lists=[]
        for value,key in [(r.product_skus_hash,'results'),(r.clicked_skus_hash,'clicks')]:
            if pd.isna(value):
                parse_counts['missing_'+key]+=1; vals=[]
            else:
                vals=ast.literal_eval(value)
                assert isinstance(vals,list) and all(isinstance(v,str) for v in vals),'Malformed search list'
                if not vals: parse_counts['explicit_empty_'+key]+=1
            lists.append(vals)
        results,clicks=lists
        parse_counts['duplicate_result_rows']+=len(results)!=len(set(results))
        parse_counts['duplicate_click_rows']+=len(clicks)!=len(set(clicks))
        parse_counts['clicked_entries']+=len(clicks);parse_counts['unique_clicked_entries']+=len(set(clicks))
        outside=set(clicks)-set(results);parse_counts['outside_entries']+=len(outside)
        rows.append((i,r.session_id_hash,int(r.ts),len(results),len(set(clicks)),len(outside),results,list(dict.fromkeys(clicks))))
    parsed=pd.DataFrame(rows,columns=['query_id','session_id_hash','ts','n_results','n_clicks','n_outside','results','clicks'])
    con.register('parsed_df',parsed);con.execute('CREATE TABLE parsed_search AS SELECT * FROM parsed_df');con.unregister('parsed_df')
    metrics['search_list_audit']=parse_counts
    con.execute('''CREATE TABLE search_sessions AS SELECT session_id_hash,count(*) queries,min(ts) first_search,max(ts) last_search,
                  bool_or(n_clicks>0) has_click FROM parsed_search GROUP BY 1''')
    scope=q('scope',"""SELECT (SELECT count(*) FROM braw) raw_browsing,(SELECT count(*) FROM b) browsing,
      (SELECT count(*) FROM sessions) browsing_sessions,(SELECT count(*) FROM s) queries,(SELECT count(*) FROM search_sessions) search_sessions,
      (SELECT count(*) FROM search_sessions WHERE session_id_hash NOT IN(SELECT session_id_hash FROM sessions)) search_only_sessions,
      (SELECT count(*) FROM catalog) catalog_skus,(SELECT count(*) FROM catalog WHERE price_bucket IS NULL) missing_price_catalog,
      (SELECT min(ts) FROM b) start_ts,(SELECT max(ts) FROM b) end_ts""").iloc[0]
    audit=q('event_audit',"SELECT event_type,product_action,count(*) n,count(*) filter(where product_sku_hash IS NULL) missing_sku FROM b GROUP BY 1,2")
    paths=q('ordered_funnels',"""SELECT 'session' unit,count(*) n,count(first_detail) viewed,count(ordered_add) view_add,count(ordered_purchase) view_add_buy,
      count(purchase_after_detail) view_buy,count(purchase_after_add) add_buy,count(*) filter(where adds>0) any_add,count(*) filter(where purchases>0) any_buy FROM session_paths
      UNION ALL SELECT 'session-SKU',count(*),count(first_detail),count(ordered_add),count(ordered_purchase),count(purchase_after_detail),count(purchase_after_add),count(*) filter(where adds>0),count(*) filter(where purchases>0) FROM pair_paths""").set_index('unit')
    sf=paths.loc['session']; pf=paths.loc['session-SKU']
    for r in [sf,pf]: assert r.view_add_buy<=r.view_add<=r.viewed<=r.n
    purchase_paths=q('purchase_paths',"""SELECT CASE WHEN ordered_purchase IS NOT NULL THEN 'Complete ordered path' WHEN details>0 AND adds>0 THEN 'Both; no ordered path'
      WHEN details>0 THEN 'Detail only' WHEN adds>0 THEN 'Add only' ELSE 'Neither detail nor add' END path,count(*) n FROM pair_paths WHERE purchases>0 GROUP BY 1""")
    metadata=q('metadata_by_action',"""SELECT product_action,count(*) events,count(*) filter(where c.price_bucket IS NULL) missing_price,
      count(*) filter(where c.product_sku_hash IS NULL) unmatched_sku FROM b LEFT JOIN catalog c USING(product_sku_hash) WHERE product_action IS NOT NULL GROUP BY 1""")
    quality=q('quality',"""SELECT (SELECT count(*) FROM pairs WHERE purchases>0 AND details=0) purchase_pairs_no_detail,
      (SELECT count(*) FROM pairs WHERE purchases>0 AND adds=0) purchase_pairs_no_add,
      (SELECT count(*) FROM pairs WHERE purchases>0 AND first_detail=first_purchase) view_purchase_ties,
      (SELECT count(*) FROM pairs WHERE first_detail=first_add) view_add_ties,
      (SELECT count(*) FROM pairs WHERE first_add=first_purchase) add_purchase_ties,
      (SELECT count(*) FROM b WHERE product_action='purchase') purchase_events,
      (SELECT count(*) FROM pairs WHERE removes>0) remove_pairs,
      (SELECT count(*) FROM (SELECT ts-lag(ts) OVER(PARTITION BY session_id_hash ORDER BY ts) gap FROM b) WHERE gap>1800000) gaps_over_30min""").iloc[0]
    top_buy=q('top_purchased_skus',"""SELECT p.product_sku_hash,c.price_bucket,sum(p.purchases) events,sum(p.details) details,sum(p.adds) adds
      FROM pairs p LEFT JOIN catalog c USING(product_sku_hash) GROUP BY 1,2 ORDER BY events DESC LIMIT 5""")
    purchase_sensitivity=q('purchase_metadata_sensitivity',"""WITH known AS (SELECT DISTINCT session_id_hash FROM b JOIN catalog USING(product_sku_hash)
      WHERE product_action='purchase' AND price_bucket IS NOT NULL) SELECT s.session_id_hash IS NOT NULL searched,count(*) sessions,
      count(*) filter(where p.purchases>0) any_buy,count(k.session_id_hash) known_price_buy FROM sessions p LEFT JOIN search_sessions s USING(session_id_hash)
      LEFT JOIN known k USING(session_id_hash) GROUP BY 1""")
    daily=q('daily_browsing',"SELECT cast(to_timestamp(ts/1000.0) AS DATE) AS event_date,count(*) events,count(DISTINCT session_id_hash) sessions,count(*) filter(where product_action='purchase') buys FROM b GROUP BY 1 ORDER BY 1")
    ds=q('daily_search',"SELECT cast(to_timestamp(ts/1000.0) AS DATE) AS event_date,count(*) queries FROM s GROUP BY 1 ORDER BY 1")
    daily=daily.merge(ds,on='event_date',how='left').fillna({'queries':0})
    # The conspicuous Feb 3–7 low-coverage interval is selected from daily counts,
    # not outcome rates; this is a descriptive sensitivity check, not a correction.
    omit="NOT BETWEEN DATE '2019-02-03' AND DATE '2019-02-07'"
    sensitivity=q('coverage_sensitivity',f"""SELECT ss.session_id_hash IS NOT NULL searched,count(*) n,count(*) filter(where purchases>0) buys FROM sessions b
      LEFT JOIN search_sessions ss USING(session_id_hash) WHERE cast(to_timestamp(first_ts/1000.0) AS DATE) {omit} GROUP BY 1""")
    senspair=q('funnel_sensitivity',f"""SELECT count(*) n,count(ordered_add) adds,count(ordered_purchase) buys FROM pair_paths
      WHERE first_detail IS NOT NULL AND cast(to_timestamp(first_detail/1000.0) AS DATE) {omit}""").iloc[0]
    usage=q('search_frequency',"SELECT CASE WHEN queries=1 THEN '1 query' WHEN queries=2 THEN '2 queries' ELSE '3+ queries' END frequency,count(*) sessions FROM search_sessions GROUP BY 1 ORDER BY 1")
    disposition=q('search_payloads',"SELECT n_results>0 has_results,count(*) queries,count(*) filter(where n_clicks>0) clicked,count(*) filter(where n_outside>0) outside_queries FROM parsed_search GROUP BY 1")
    click_audit=q('click_audit',"""SELECT count(*) filter(where n_clicks>0) clicked_queries,count(*) filter(where n_outside>0) outside_queries,
      count(*) filter(where EXISTS(SELECT 1 FROM b WHERE b.session_id_hash=s.session_id_hash AND product_action='purchase' AND b.ts>s.ts AND list_contains(s.clicks,b.product_sku_hash))) clicked_later_bought,
      count(*) filter(where EXISTS(SELECT 1 FROM b WHERE b.session_id_hash=s.session_id_hash AND product_action='purchase' AND b.ts>s.ts AND list_contains(s.clicks,b.product_sku_hash) AND list_contains(s.results,b.product_sku_hash))) shown_clicked_later_bought
      FROM parsed_search s""").iloc[0]
    cohorts=q('search_cohorts',"""SELECT CASE WHEN s.session_id_hash IS NULL THEN 'No search' WHEN has_click THEN 'Search + click' ELSE 'Search, no click' END cohort,
      count(*) sessions,count(*) filter(where purchases>0) buyers FROM sessions b LEFT JOIN search_sessions s USING(session_id_hash) GROUP BY 1""").set_index('cohort')
    post=q('search_timing',"""SELECT count(*) search_sessions,count(*) filter(where purchases>0) buyers,
      count(*) filter(where first_search>first_purchase) first_buy_before_search,
      count(*) filter(where EXISTS(SELECT 1 FROM b WHERE b.session_id_hash=s.session_id_hash AND product_action='purchase' AND b.ts>s.first_search)) any_purchase_after_search
      FROM search_sessions s JOIN sessions p USING(session_id_hash)""").iloc[0]
    weekly=q('weekly_search',"""SELECT cast(date_trunc('week',to_timestamp(b.first_ts/1000.0)) AS DATE) AS week_start,s.session_id_hash IS NOT NULL searched,
      count(*) sessions,count(*) filter(where b.purchases>0) buyers FROM sessions b LEFT JOIN search_sessions s USING(session_id_hash) GROUP BY 1,2 ORDER BY 1,2""")
    price=q('price_outcomes',"""SELECT cast(c.price_bucket AS DOUBLE) price,count(*) views,count(ordered_add) adds,count(purchase_after_detail) buys,count(ordered_purchase) chained_buys
      FROM pair_paths p LEFT JOIN catalog c USING(product_sku_hash) WHERE first_detail IS NOT NULL GROUP BY 1 ORDER BY 1""")
    cat=q('category_price',"""SELECT split_part(c.category_hash,'/',1) root,CASE WHEN cast(price_bucket AS DOUBLE)<=3 THEN '1–3' WHEN cast(price_bucket AS DOUBLE)<=7 THEN '4–7' ELSE '8–10' END tier,
      count(*) views,count(ordered_add) adds,count(purchase_after_detail) buys FROM pair_paths p JOIN catalog c USING(product_sku_hash)
      WHERE first_detail IS NOT NULL AND c.price_bucket IS NOT NULL AND c.category_hash IS NOT NULL GROUP BY 1,2""")
    cutoff=int(scope.start_ts)+30*86400000
    con.execute(f'''CREATE TABLE popularity AS WITH prior AS (SELECT product_sku_hash,count(*) prior_views FROM pair_paths WHERE first_detail<{cutoff} GROUP BY 1),
      ranked AS (SELECT *,row_number() OVER(ORDER BY prior_views DESC,product_sku_hash) rank,count(*) OVER() total FROM prior)
      SELECT *,CASE WHEN rank<=ceil(total*0.1) THEN 'Top 10%' WHEN rank<=ceil(total*0.5) THEN 'Next 40%' ELSE 'Bottom 50%' END popularity_group FROM ranked''')
    con.execute(f'''CREATE TABLE later_pairs AS SELECT p.*,coalesce(r.popularity_group,'Newly viewed') popularity_group,cast(c.price_bucket AS DOUBLE) price
      FROM pair_paths p LEFT JOIN popularity r USING(product_sku_hash) LEFT JOIN catalog c USING(product_sku_hash) WHERE first_detail>={cutoff}''')
    prior=q('prior_popularity',"SELECT popularity_group,count(*) skus,min(prior_views) min_views,max(prior_views) max_views,sum(prior_views) views FROM popularity GROUP BY 1")
    pop=q('later_popularity',"""SELECT popularity_group,count(DISTINCT product_sku_hash) skus,count(*) views,count(ordered_add) adds,count(purchase_after_detail) buys,
      count(*) filter(where price>=8) high_price_views FROM later_pairs GROUP BY 1""").set_index('popularity_group').reindex(['Top 10%','Next 40%','Bottom 50%','Newly viewed'])
    popprice=q('later_popularity_price',"SELECT popularity_group,price,count(*) views,count(ordered_add) adds,count(purchase_after_detail) buys FROM later_pairs WHERE price IS NOT NULL GROUP BY 1,2 ORDER BY 2,1")
    metrics['popularity_cutoff_utc']=str(pd.to_datetime(cutoff,unit='ms',utc=True))
    con.close()

print('Building plots and report...',flush=True)
# Shared aggregate values used consistently in plots and the report.
B=int(scope.browsing_sessions); S=int(scope.search_sessions); U=B+int(scope.search_only_sessions)
linked=S-int(scope.search_only_sessions); queries=int(scope.queries)
no=cohorts.loc['No search']; yes=cohorts.loc[['Search + click','Search, no click']].sum()
no_rate=pct(no.buyers,no.sessions); yes_rate=pct(yes.buyers,yes.sessions); ratio=yes_rate/no_rate
known=price[price.price.notna()].copy(); known['price']=known.price.astype(int)
for frame in [known,pop,cat,popprice]:
    frame['add_rate']=100*frame['adds']/frame['views']; frame['buy_rate']=100*frame['buys']/frame['views']
low=known.iloc[0]; high=known.iloc[-1]; expensive=known[known.price>=8]
catroots=cat.groupby('root')['views'].sum().sort_values(ascending=False).head(3).index.tolist()
catlabels={root:f'Category {chr(65+i)} ({root[:8]}…)' for i,root in enumerate(catroots)}
catcoverage=pct(cat[cat.root.isin(catroots)].views.sum(),known.views.sum())

# 1: Scope and time coverage.
fig,axes=plt.subplots(2,1,figsize=(13.5,7.8),sharex=True)
axes[0].plot(daily.event_date,daily.sessions,color=BLUE,lw=2);axes[0].set_ylabel('Browsing sessions per day')
axes[1].plot(daily.event_date,daily.queries,color=TEAL,lw=2);axes[1].set_ylabel('Search queries per day')
for ax in axes:
    ax.set_ylim(bottom=0);ax.axvspan(pd.Timestamp('2019-02-03'),pd.Timestamp('2019-02-08'),color=ORANGE,alpha=.17)
axes[0].set_title(f'{num(scope.raw_browsing)} raw browsing rows → {num(scope.browsing)} after removing {num(scope.raw_browsing-scope.browsing)} exact duplicates',loc='left')
axes[0].annotate('Feb 5: 6,216 sessions\nFeb 6: 1,534; Feb 7: 1,260',xy=(pd.Timestamp('2019-02-06'),1534),xytext=(pd.Timestamp('2019-02-16'),6500),arrowprops={'arrowstyle':'->','color':GRAY},fontsize=10)
axes[1].annotate('Feb 4 and Feb 6: 0 search rows',xy=(pd.Timestamp('2019-02-04'),0),xytext=(pd.Timestamp('2019-02-16'),1300),arrowprops={'arrowstyle':'->','color':GRAY},fontsize=10)
axes[1].set_xlabel('Shifted UTC dates; first and last calendar days are partial')
ss=sensitivity.set_index('searched'); sensratio=(ss.loc[True,'buys']/ss.loc[True,'n'])/(ss.loc[False,'buys']/ss.loc[False,'n'])
save(fig,'01_coverage.png','Tracking coverage: inspect the February gap before reading trends',
 f'Observed window: 2019-01-15 05:03 UTC–2019-04-15 03:59 UTC. Dates were shifted by the provider; do not infer seasonality.\n'
 f'{B:,} browsing sessions + {int(scope.search_only_sessions):,} search-only sessions = {U:,} distinct observed sessions; {queries:,} queries in {S:,} search sessions.\n'
 f'Excluding shaded Feb 3–7: view→add {pct(senspair.adds,senspair.n):.2f}% vs {pct(pf.view_add,pf.viewed):.2f}% overall; search/no-search purchase-rate ratio {sensratio:.2f}× vs {ratio:.2f}×.',bottom=.21,top=.85)

# 2: Ordered funnel, two units with explicit denominators.
fig,axes=plt.subplots(1,2,figsize=(13.5,6.5))
for ax,vals,names,title in [
 (axes[0],[B,sf.viewed,sf.view_add,sf.view_add_buy],['Any browsing','Product detail','Later add','Later purchase'],'Session funnel (SKU can change)'),
 (axes[1],[pf.viewed,pf.view_add,pf.view_add_buy],['Product detail','Later add','Later purchase'],'Same-product funnel (session–SKU pairs)')]:
    vals=np.array(vals); yy=np.arange(len(vals)); rates=100*vals/vals[0]
    ax.barh(yy,rates,color=[BLUE,ORANGE,TEAL] if len(vals)==3 else [GRAY,BLUE,ORANGE,TEAL],height=.6)
    ax.set_yticks(yy,names);ax.invert_yaxis();ax.set_xlim(0,136);ax.set_xticks([0,25,50,75,100]);ax.xaxis.set_major_formatter(PercentFormatter());ax.set_xlabel('Share of starting population');ax.set_title(title)
    for i,(v,r) in enumerate(zip(vals,rates)):
        transition='' if i==0 else f'\n{100*v/vals[i-1]:.2f}% of prior stage'
        ax.text(r+1.8,i,f'{num(v)} ({r:.2f}%){transition}',va='center',fontsize=9)
save(fig,'02_funnel.png','The largest recorded loss is between product view and cart',
 f'Strict timestamp order within supplied sessions; product_action="detail" defines views. Generic pageviews are not extra product views.\n'
 f'Same-product paths: {num(pf.viewed-pf.view_add)} ({pct(pf.viewed-pf.view_add,pf.viewed):.2f}%) viewed pairs have no later add; {num(pf.view_add-pf.view_add_buy)} ({pct(pf.view_add-pf.view_add_buy,pf.view_add):.2f}%) ordered adds have no later purchase.\n'
 f'All tracked purchase sessions: {num(sf.any_buy)}/{B:,} = {pct(sf.any_buy,B):.2f}%; complete ordered session paths: {num(sf.view_add_buy)}/{B:,} = {pct(sf.view_add_buy,B):.2f}%. Sessions are not unique shoppers.',bottom=.24,top=.84)

# 3: Purchase path completeness and price coverage by action.
fig,axes=plt.subplots(1,2,figsize=(13.5,6.5))
order=['Complete ordered path','Add only','Detail only','Both; no ordered path','Neither detail nor add']
pp=purchase_paths.set_index('path').reindex(order); rr=100*pp.n/pp.n.sum()
axes[0].barh(range(5),rr,color=[TEAL,ORANGE,BLUE,GRAY,RED]);axes[0].set_yticks(range(5),['Detail → add → purchase','Add, no detail','Detail, no add','Both, different order','Neither detail nor add']);axes[0].invert_yaxis();axes[0].set_xlim(0,87)
for i,(n,r) in enumerate(zip(pp.n,rr)): axes[0].text(r+1,i,f'{num(n)} ({r:.1f}%)',va='center',fontsize=10)
axes[0].set_title(f'History of {num(pf.any_buy)} purchased session–SKU pairs');axes[0].set_xlabel('Share of purchased pairs (%)')
md=metadata.set_index('product_action').reindex(['detail','add','purchase','remove']); mr=100*md.missing_price/md.events
axes[1].barh(range(4),mr,color=[BLUE,ORANGE,TEAL,RED]);axes[1].set_yticks(range(4),['Detail','Add','Purchase','Remove']);axes[1].invert_yaxis();axes[1].set_xlim(0,147);axes[1].set_xticks([0,25,50,75,100]);axes[1].set_title('Events linked to SKUs with no price');axes[1].set_xlabel('Share of events for that action (%)')
for i,(r,row) in enumerate(zip(mr,md.itertuples())): axes[1].text(r+1.5,i,f'{r:.2f}%\n{num(row.missing_price)}/{num(row.events)}',va='center',fontsize=9)
save(fig,'03_tracking_limits.png','A missing path is not proof of abandonment',
 f'{num(pf.any_buy-pf.view_add_buy)} of {num(pf.any_buy)} purchased pairs ({pct(pf.any_buy-pf.view_add_buy,pf.any_buy):.1f}%) lack a complete recorded path. Existing carts and incomplete tracking cannot be separated.\n'
 f'The two most-purchased SKUs have {num(top_buy.iloc[0].events)} + {num(top_buy.iloc[1].events)} purchase events, no detail/add events, and no price metadata. Do not treat them as verified best sellers.\n'
 f'{num(scope.missing_price_catalog)}/{num(scope.catalog_skus)} catalog SKUs lack price ({pct(scope.missing_price_catalog,scope.catalog_skus):.1f}%); no order IDs, quantities, or revenue are supplied.\n'
 f'Requiring known-price purchases changes buying sessions from {num(sf.any_buy)} to {num(purchase_sensitivity.known_price_buy.sum())}: both are {pct(sf.any_buy,B):.2f}% of browsing sessions. Missing prices mainly affect product attribution.',bottom=.28,top=.84)

# 4: Search usage. Blank results explicitly remain unknown rather than zero-result searches.
fig,axes=plt.subplots(1,2,figsize=(13.5,6.8))
fu=usage.set_index('frequency').reindex(['1 query','2 queries','3+ queries']); r=100*fu.sessions/S
bars=axes[0].bar(fu.index,r,color=[BLUE,TEAL,ORANGE]);labels(axes[0],bars,'{:.1f}%')
for b,n in zip(bars,fu.sessions): axes[0].text(b.get_x()+b.get_width()/2,3,f'n={num(n)}',ha='center',color='white',fontweight='bold',fontsize=10)
axes[0].set_ylim(0,88);axes[0].set_ylabel('Share of search sessions (%)');axes[0].set_title(f'Queries per search session (n={S:,})')
dp=disposition.set_index('has_results').reindex([True,False]); clicks=100*dp.clicked/dp.queries
bars=axes[1].bar(['Recorded result list','Missing result payload'],clicks,color=[TEAL,GRAY]);labels(axes[1],bars,'{:.2f}%')
for b,row in zip(bars,dp.itertuples()): axes[1].text(b.get_x()+b.get_width()/2,b.get_height()+3,f'{num(row.clicked)}/{num(row.queries)} queries',ha='center',fontsize=10)
axes[1].set_ylim(0,42);axes[1].set_ylabel('Queries with ≥1 recorded click (%)');axes[1].set_title('Missing payloads are not proven zero-result searches')
save(fig,'04_search_usage.png','Search is usually brief; missing payloads limit relevance diagnosis',
 f'Search appears in {S:,}/{U:,} observed sessions ({pct(S,U):.2f}%); {linked:,} have browsing records and {int(scope.search_only_sessions):,} do not ({pct(scope.search_only_sessions,S):.2f}% of search sessions).\n'
 f'All queries: {num(click_audit.clicked_queries)}/{queries:,} ({pct(click_audit.clicked_queries,queries):.2f}%) have a click; {num(dp.loc[False,"queries"])} ({pct(dp.loc[False,"queries"],queries):.2f}%) lack a result list; explicit empty lists: 0.\n'
 f'{num(click_audit.outside_queries)}/{num(click_audit.clicked_queries)} clicked queries ({pct(click_audit.outside_queries,click_audit.clicked_queries):.2f}%) contain an unlisted click; {num(parse_counts["duplicate_click_rows"])} repeat clicked SKUs (deduplicated).\n'
 f'{num(click_audit.clicked_later_bought)}/{num(click_audit.clicked_queries)} clicked queries ({pct(click_audit.clicked_later_bought,click_audit.clicked_queries):.2f}%) precede a clicked-SKU purchase; {num(click_audit.shown_clicked_later_bought)} also match a shown SKU. Click timestamps are unavailable.',bottom=.29,top=.84)

# 5: Search association and weekly stability.
fig,axes=plt.subplots(1,2,figsize=(13.5,7))
cnames=['No search','Any search','Search + click','Search, no click'];cr=[no,yes,cohorts.loc['Search + click'],cohorts.loc['Search, no click']]
rates=[pct(x.buyers,x.sessions) for x in cr]
bars=axes[0].bar(range(4),rates,color=[GRAY,BLUE,TEAL,ORANGE]);labels(axes[0],bars)
axes[0].set_xticks(range(4),['No search','Any\nsearch','Search +\nclick','Search,\nno click']);axes[0].set_ylim(0,7.1);axes[0].set_ylabel('Sessions with ≥1 tracked purchase (%)');axes[0].set_title(f'Search associated with {ratio:.2f}× purchase rate')
for i,r in enumerate(cr): axes[0].text(i,rates[i]+.65,f'{num(r.buyers)} buys\n{num(r.sessions)} sessions',ha='center',fontsize=9)
full=weekly[(weekly.week_start>=pd.Timestamp('2019-01-21'))&(weekly.week_start<pd.Timestamp('2019-04-15'))]
for searched,color,label in [(True,BLUE,'Any search'),(False,GRAY,'No search')]:
    w=full[full.searched==searched];axes[1].plot(range(1,len(w)+1),100*w.buyers/w.sessions,marker='o',label=label,color=color,lw=2)
axes[1].set_ylim(0,6);axes[1].set_xticks(range(1,13));axes[1].set_xlabel('Full calendar week (shifted Jan 21–Apr 14)');axes[1].set_ylabel('Purchase sessions (%)');axes[1].legend(frameon=False);axes[1].set_title('Association persists across 12 full calendar weeks')
save(fig,'05_search_purchase.png','Search engagement and buying occur together; causality is untested',
 f'Primary comparison: {B:,} sessions with browsing records; search subgroups partition "Any search". Same-session purchase can occur before search.\n'
 f'{num(post.any_purchase_after_search)}/{linked:,} search sessions ({pct(post.any_purchase_after_search,linked):.2f}%) have a purchase after the first query; {num(post.first_buy_before_search)} first purchases precede search.\n'
 f'Including all {S:,} search sessions and treating unmatched sessions as having no recorded purchase: {num(yes.buyers)}/{S:,} = {pct(yes.buyers,S):.2f}% ({pct(yes.buyers,S)/no_rate:.2f}× no-search). Missing browsing is not verified non-purchase.\n'
 f'Intent, exposure time and unobserved shopper differences may explain the association. Excluding Feb 3–7 gives {sensratio:.2f}× versus {ratio:.2f}× overall; partial first/final weeks are omitted from the weekly panel.',bottom=.29,top=.84)

# 6: Price deciles, exposure and same-product conditional outcomes.
fig,axes=plt.subplots(1,3,figsize=(14,6.7))
x=known.price
for ax,vals,color,title,ylabel in [
 (axes[0],100*known.views/known.views.sum(),BLUE,'Exposure is concentrated at high prices','Share of known-price viewed pairs (%)'),
 (axes[1],known.add_rate,ORANGE,'View → later add','Later add / viewed pairs (%)'),
 (axes[2],known.buy_rate,TEAL,'View → later purchase','Later purchase / viewed pairs (%)')]:
    bars=ax.bar(x,vals,color=color);ax.set_xticks(range(1,11));ax.set_xlabel('Price bucket (1 cheapest; 10 highest)');ax.set_ylabel(ylabel);ax.set_title(title,fontsize=11);ax.set_ylim(0,max(vals)*1.28)
    for i in [0,7,8,9]:
        b=bars[i];ax.text(b.get_x()+b.get_width()/2,b.get_height()+max(vals)*.035,f'{b.get_height():.2f}',ha='center',fontsize=9)
save(fig,'06_price.png','Expensive products draw attention but have lower recorded conversion',
 f'Unit: distinct session–SKU pairs with a detail view, known price, and a strictly later same-SKU outcome in the session. Repeated events count once.\n'
 f'Bucket 1: {num(low.views)} views, {num(low.adds)} later adds, {num(low.buys)} later purchases. Bucket 10: {num(high.views)} views, {num(high.adds)} later adds, {num(high.buys)} later purchases.\n'
 f'Buckets 8–10: {num(expensive.views.sum())}/{num(known.views.sum())} views ({pct(expensive.views.sum(),known.views.sum()):.1f}%) and {num(expensive.buys.sum())}/{num(known.buys.sum())} view-linked purchases ({pct(expensive.buys.sum(),known.buys.sum()):.1f}%).\n'
 f'Excluded from price rates: {num(price[price.price.isna()].views.sum())} viewed pairs with unknown price. Across all purchase events, {num(md.loc["purchase","missing_price"])}/{num(md.loc["purchase","events"])} ({mr.loc["purchase"]:.2f}%) lack price. No monetary revenue can be estimated.',bottom=.28,top=.84)

# 7: Category-stratified price relationship.
fig,axes=plt.subplots(1,2,figsize=(13.5,6.7)); tiers=['1–3','4–7','8–10']
for root,color in zip(catroots,[BLUE,ORANGE,TEAL]):
    d=cat[cat.root==root].set_index('tier').reindex(tiers)
    for ax,col in zip(axes,['add_rate','buy_rate']):
        ax.plot(range(3),d[col],marker='o',lw=2,color=color,label=catlabels[root])
        for i,v in enumerate(d[col]):
            offset=(7,4)
            if i==2 and root==catroots[0]: offset=(7,-2 if col=='add_rate' else 10)
            if i==2 and root==catroots[2]: offset=(7,8 if col=='add_rate' else -9)
            ax.annotate(f'{v:.2f}%',(i,v),xytext=offset,textcoords='offset points',fontsize=9,color=color)
for ax,title in zip(axes,['Later add / viewed pairs','Later purchase / viewed pairs']):
    ax.set_xticks(range(3),['Low (1–3)','Middle (4–7)','High (8–10)']);ax.set_xlim(-.15,2.4);ax.set_ylim(bottom=0);ax.set_xlabel('Price tier');ax.set_ylabel('Rate (%)');ax.set_title(title)
axes[0].legend(frameon=False,fontsize=9,loc='upper right')
catnote=[]
for root in catroots:
    d=cat[cat.root==root].set_index('tier').reindex(tiers)
    catnote.append(f'{catlabels[root]}: view denominators '+ ' / '.join(num(v) for v in d.views)+' (low / middle / high).')
save(fig,'07_price_categories.png','The high-price conversion gap also appears within major categories',
 f'Three largest first-level category hashes cover {catcoverage:.2f}% of known-price viewed pairs; labels are anonymized, not semantic product names.\n'+'\n'.join(catnote)+
 '\nSame-session, same-SKU outcomes after a view. Category stratification is descriptive; within-category product mix and intent remain uncontrolled.',bottom=.31,top=.84)

# 8: Prior-period popularity, later outcomes; inspect confounding by price.
fig,axes=plt.subplots(2,2,figsize=(13.5,10.8)); ix=np.arange(4); short=['Top 10%','Next 40%','Bottom 50%','Newly viewed']
viewshare=100*pop.views/pop.views.sum(); buyshare=100*pop.buys/pop.buys.sum()
b1=axes[0,0].bar(ix-.18,viewshare,.36,label='Later views',color=BLUE);b2=axes[0,0].bar(ix+.18,buyshare,.36,label='Later view-linked purchases',color=TEAL)
labels(axes[0,0],b1,'{:.1f}');labels(axes[0,0],b2,'{:.1f}');axes[0,0].set_title('Later activity shares by earlier popularity');axes[0,0].set_ylabel('Share (%)');axes[0,0].set_ylim(0,57);axes[0,0].legend(frameon=False,fontsize=9)
for ax,col,color,title in [(axes[0,1],'add_rate',ORANGE,'Later add rate per viewed pair'),(axes[1,0],'buy_rate',TEAL,'Later purchase rate per viewed pair')]:
    bars=ax.bar(ix,pop[col],color=color);labels(ax,bars);ax.set_title(title);ax.set_ylabel('Rate (%)');ax.set_ylim(0,pop[col].max()*1.4)
    for b,row in zip(bars,pop.itertuples()): ax.text(b.get_x()+b.get_width()/2,.03*pop[col].max(),f'n={num(row.views)}',ha='center',va='bottom',rotation=90,color='white',fontsize=10)
for ax in [axes[0,0],axes[0,1],axes[1,0]]: ax.set_xticks(ix,short,fontsize=10)
for group,color in [('Top 10%',BLUE),('Bottom 50%',ORANGE)]:
    d=popprice[(popprice.popularity_group==group)&(popprice.price>=5)]
    assert d.views.min()>=3000
    axes[1,1].plot(d.price,d.buy_rate,marker='o',color=color,label=group,lw=2)
axes[1,1].set_title('Purchase rates within price buckets 5–10');axes[1,1].set_xlabel('Price bucket (≥3,000 views per group per bucket)');axes[1,1].set_ylabel('Later purchase / viewed pairs (%)');axes[1,1].set_ylim(0,1.2);axes[1,1].legend(frameon=False)
head=pop.loc['Top 10%'];tail=pop.loc['Bottom 50%'];priorhead=prior.set_index('popularity_group').loc['Top 10%']
save(fig,'08_popularity.png','Earlier popularity predicts reach, but does not uniformly predict conversion',
 f'Ranked {num(prior.skus.sum())} SKUs by distinct viewing sessions in the first 30 days; top {num(priorhead.skus)} SKUs form Top 10%. SKU breaks tied view counts.\n'
 f'Evaluated {num(pop.views.sum())} viewed pairs from {pd.to_datetime(cutoff,unit="ms",utc=True).strftime("%Y-%m-%d %H:%M")} UTC onward (remaining ~60 days); only pairs first viewed after the cutoff enter evaluation.\n'
 f'Top 10%: {num(head.buys)} later purchases/{num(head.views)} views; Bottom 50%: {num(tail.buys)}/{num(tail.views)}. Purchases without an earlier same-session view are outside this comparison.\n'
 f'Price mix: buckets 8–10 account for {pct(head.high_price_views,head.views):.1f}% of Top 10% views versus {pct(tail.high_price_views,tail.views):.1f}% of Bottom 50% views. Newly viewed means unseen in the first 30 days, not newly listed.',bottom=.19,top=.90)

# 9: Summary evidence is repeated here so every summary bullet has its own directly preceding plot.
fig,axes=plt.subplots(2,3,figsize=(14,8.5));axs=axes.ravel()
summary_specs=[
 ('1. Recorded funnel loss',['No later add','No later purchase\nafter ordered add'],[pct(pf.viewed-pf.view_add,pf.viewed),pct(pf.view_add-pf.view_add_buy,pf.view_add)],[BLUE,ORANGE],112),
 ('2. Search purchase association',['No search','Any search'],[no_rate,yes_rate],[GRAY,BLUE],4.5),
 ('3. Price and purchase rate',['Bucket 1','Bucket 10'],[low.buy_rate,high.buy_rate],[TEAL,GRAY],2.3),
 ('4. Popularity: later purchase rate',['Prior top 10%','Prior bottom 50%'],[head.buy_rate,tail.buy_rate],[BLUE,ORANGE],1.2),
 ('5. Incomplete purchase tracking',['No complete path\n(purchased pairs)','Missing price\n(purchase events)'],[pct(pf.any_buy-pf.view_add_buy,pf.any_buy),mr.loc['purchase']],[RED,GRAY],48)]
for ax,(title,names,vals,colors,lim) in zip(axs,summary_specs):
    bars=ax.bar(names,vals,color=colors);labels(ax,bars);ax.set_title(title,fontsize=11);ax.set_ylabel('Percent');ax.set_ylim(0,lim);ax.tick_params(axis='x',labelsize=9)
axs[5].axis('off');axs[5].text(0,.98,
 f'Denominators and context\n\nFunnel: {num(pf.viewed)} views; {num(pf.view_add)} ordered adds\nSearch: {num(yes.buyers)}/{num(yes.sessions)} vs {num(no.buyers)}/{num(no.sessions)}\nPrice: {num(low.buys)}/{num(low.views)} vs {num(high.buys)}/{num(high.views)}\nPopularity: {num(head.buys)}/{num(head.views)} vs {num(tail.buys)}/{num(tail.views)}\nQuality: {num(pf.any_buy-pf.view_add_buy)}/{num(pf.any_buy)} pairs; {num(md.loc["purchase","missing_price"])}/{num(md.loc["purchase","events"])} events\n\nTop-popularity products attract {viewshare.iloc[0]:.1f}%\nof later views; {pct(head.high_price_views,head.views):.1f}% of their views\nare in price buckets 8–10 (tail: {pct(tail.high_price_views,tail.views):.1f}%).',
 va='top',fontsize=10,linespacing=1.5)
save(fig,'09_summary.png','Planning priorities supported by the observed data',
 'All percentages describe recorded behavior, not causal effects. Funnel, price and popularity use within-session chronology.\nSearch comparison uses sessions with browsing records. Missing tracking and prior carts limit conclusions about abandonment; prices are ordinal, not revenue.',bottom=.13,top=.89)

# Exactly the requested report sections; each block of bullets is immediately after its supporting figure.
r_one=pct(fu.loc['1 query','sessions'],S)
category_tables=[cat[cat.root==root].set_index('tier') for root in catroots]
cat_rates_a,cat_rates_b,cat_rates_c=[f"{d.loc['1–3','buy_rate']:.2f}% versus {d.loc['8–10','buy_rate']:.2f}%" for d in category_tables]
cat_c_low=category_tables[2].loc['1–3','buy_rate']
cat_c_mid=category_tables[2].loc['4–7','buy_rate']
cat_c_n=int(category_tables[2].loc['1–3','views'])
cat_c_mid_n=int(category_tables[2].loc['4–7','views'])
report=f'''# EDA report

## Aim 1: Funnel

![Daily browsing and search coverage, sample size, and sensitivity to the February gap](plots/01_coverage.png)
- The observed window is **15 January–15 April 2019** (provider-shifted dates, partial boundary days): **{num(scope.browsing)} browsing events** after removing **{num(scope.raw_browsing-scope.browsing)} exact duplicates**, **{B:,} browsing sessions**, and **{queries:,} searches**. Another **{int(scope.search_only_sessions):,} sessions** appear only in search, giving **{U:,} observed sessions**. These are sessions, not identifiable unique shoppers. Reproduce all figures and this report with `python eda.py`; `metrics.json` retains the aggregates.
- Coverage is uneven: browsing sessions fall from **6,216 on 5 February to 1,534 on 6 February and 1,260 on 7 February**; search has **0 rows on 4 and 6 February**. This may reflect tracking or availability problems, so do not interpret the dip as demand loss. Excluding 3–7 February leaves view-to-add at **{pct(senspair.adds,senspair.n):.2f}% versus {pct(pf.view_add,pf.viewed):.2f}%**, and the search purchase-rate ratio at **{sensratio:.2f}× versus {ratio:.2f}×**; the main findings persist.

![Chronologically ordered session and same-product funnels](plots/02_funnel.png)
- At session level, **{num(sf.viewed)}/{B:,} ({pct(sf.viewed,B):.2f}%)** have a product detail, **{num(sf.view_add)}** subsequently add a product, and **{num(sf.view_add_buy)}** subsequently purchase. Only **{pct(sf.view_add,sf.viewed):.2f}%** of detail sessions advance to a later add; **{pct(sf.view_add_buy,sf.view_add):.2f}%** of those advance to purchase. Products can differ across this session-level path.
- Requiring the **same SKU in the same session**, **{num(pf.viewed)} viewed pairs → {num(pf.view_add)} later adds → {num(pf.view_add_buy)} later purchases**. **{num(pf.viewed-pf.view_add)} ({pct(pf.viewed-pf.view_add,pf.viewed):.2f}%)** have no later recorded add, and **{num(pf.view_add-pf.view_add_buy)} ({pct(pf.view_add-pf.view_add_buy,pf.view_add):.2f}%)** of ordered adds have no later purchase. Product evaluation and the transition to cart are the largest observed opportunity; this is recorded attrition, not proof of permanent abandonment.
- Overall, **{num(sf.any_buy)}/{B:,} sessions ({pct(sf.any_buy,B):.2f}%)** contain a tracked purchase, versus **{pct(sf.view_add_buy,B):.2f}%** completing the ordered session funnel. Deduplicated product actions and strictly increasing timestamps define these paths; generic pageviews do not count as extra product views, and purchases in later sessions are not linked.

![Purchase path completeness and missing catalog prices by action](plots/03_tracking_limits.png)
- Only **{num(pf.view_add_buy)}/{num(pf.any_buy)} purchased session–SKU pairs ({pct(pf.view_add_buy,pf.any_buy):.1f}%)** have a complete detail–add–purchase chain; **{num(pp.loc['Neither detail nor add','n'])} ({pct(pp.loc['Neither detail nor add','n'],pf.any_buy):.1f}%)** have neither a detail nor an add. Prior-session carts, alternative paths and incomplete tracking cannot be distinguished; funnel loss should not be presented as a verified checkout abandonment rate.
- Missing price is highly selective: **{num(md.loc['purchase','missing_price'])}/{num(md.loc['purchase','events'])} purchase events ({mr.loc['purchase']:.2f}%)** and **{num(md.loc['remove','missing_price'])}/{num(md.loc['remove','events'])} remove events ({mr.loc['remove']:.2f}%)**, versus **{mr.loc['detail']:.2f}%** of detail events. The top two purchased SKUs contribute **{num(top_buy.iloc[0].events)} and {num(top_buy.iloc[1].events)} purchase events** but have no detail/add events or price metadata. Audit these identifiers before using raw best-seller rankings or remove counts for merchandising; no order IDs, quantities or revenue validate those interpretations. Requiring known-price purchases changes buying sessions only from **{num(sf.any_buy)} to {num(purchase_sensitivity.known_price_buy.sum())}** (both **{pct(sf.any_buy,B):.2f}%**), so the main damage is to product attribution.

## Aim 2: Search

![Search frequency, recorded click incidence, and search payload quality](plots/04_search_usage.png)
- Search is recorded in **{S:,}/{U:,} observed sessions ({pct(S,U):.2f}%)**. **{num(fu.loc['1 query','sessions'])}/{S:,} ({r_one:.1f}%)** issue one query, while **{num(S-fu.loc['1 query','sessions'])} ({pct(S-fu.loc['1 query','sessions'],S):.1f}%)** issue at least two. Search is usually brief, but repeat querying is common enough to investigate.
- **{num(click_audit.clicked_queries)}/{queries:,} queries ({pct(click_audit.clicked_queries,queries):.2f}%)** have a recorded click; this rises to **{pct(dp.loc[True,'clicked'],dp.loc[True,'queries']):.2f}%** among queries with a result list. **{num(dp.loc[False,'queries'])} queries ({pct(dp.loc[False,'queries'],queries):.2f}%)** have a missing result payload and **0** have an explicit empty list. A zero-result rate cannot be established from these blanks; no recorded click also does not prove dissatisfaction.
- **{num(click_audit.outside_queries)}/{num(click_audit.clicked_queries)} clicked queries ({pct(click_audit.outside_queries,click_audit.clicked_queries):.2f}%)** include a SKU absent from the recorded results, and **{num(parse_counts['duplicate_click_rows'])} queries** repeat clicked SKUs. Use query-level click incidence, not raw click-list length, and validate result/click linkage before diagnosing ranking quality. **{num(click_audit.clicked_later_bought)} clicked queries ({pct(click_audit.clicked_later_bought,click_audit.clicked_queries):.2f}%)** precede a same-session purchase of a clicked SKU (**{num(click_audit.shown_clicked_later_bought)}** also match a shown SKU); query time is known, click time is not, and multiple queries can precede the same purchase.

![Purchase rates by search engagement and over full calendar weeks](plots/05_search_purchase.png)
- Among sessions with browsing records, searching is **associated with {ratio:.2f}× the purchase rate**: **{num(yes.buyers)}/{num(yes.sessions)} ({yes_rate:.2f}%)**, versus **{num(no.buyers)}/{num(no.sessions)} ({no_rate:.2f}%)** without search. The association appears in all **12 full calendar weeks**; test improvements to search rather than claiming that search causes this uplift.
- Search sessions with a recorded click purchase at **{pct(cohorts.loc['Search + click','buyers'],cohorts.loc['Search + click','sessions']):.2f}% ({num(cohorts.loc['Search + click','buyers'])}/{num(cohorts.loc['Search + click','sessions'])})**, versus **{pct(cohorts.loc['Search, no click','buyers'],cohorts.loc['Search, no click','sessions']):.2f}% ({num(cohorts.loc['Search, no click','buyers'])}/{num(cohorts.loc['Search, no click','sessions'])})** without a recorded click. These groups may differ in intent and time spent; this is not the effect of generating a click.
- Timing and missing coverage narrow the interpretation: **{num(post.any_purchase_after_search)}/{linked:,} ({pct(post.any_purchase_after_search,linked):.2f}%)** have a purchase after the first query, while **{num(post.first_buy_before_search)}** have their first purchase before search. Counting all **{S:,} search sessions**, including those with no browsing records, gives **{pct(yes.buyers,S):.2f}%** with a recorded purchase (**{pct(yes.buyers,S)/no_rate:.2f}×** the no-search rate); unmatched sessions are not verified nonbuyers. The positive association survives these descriptive checks, but neither comparison is causal.

## Aim 3: Products and price

![Price-bucket exposure and subsequent same-product add and purchase rates](plots/06_price.png)
- The most expensive bucket has **{num(high.views)} viewed session–SKU pairs**, versus **{num(low.views)}** in the cheapest. Buckets **8–10** account for **{pct(expensive.views.sum(),known.views.sum()):.1f}% of known-price views** but only **{pct(expensive.buys.sum(),known.buys.sum()):.1f}% of subsequent view-linked purchases**: attention is disproportionately concentrated on expensive products.
- Bucket **1** has **{low.add_rate:.2f}%** later-add and **{low.buy_rate:.2f}%** later-purchase rates (**{num(low.adds)} and {num(low.buys)} / {num(low.views)} views**); bucket **10** has **{high.add_rate:.2f}%** and **{high.buy_rate:.2f}%** (**{num(high.adds)} and {num(high.buys)} / {num(high.views)} views**). Higher price is associated with lower conversion, suggesting a useful segment for investigating product information, affordability and buying friction; this does not establish that discounting would improve outcomes.
- These are **view-conditioned, same-session outcomes**, not sales divided by unrelated view totals. Only **{num(price[price.price.isna()].views.sum())} viewed pairs** lack price, but **{mr.loc['purchase']:.2f}% of all purchase events** do; those purchase events cannot be assigned to a price tier. Buckets **1–10** are ordinal, so revenue and price elasticity cannot be calculated.

![Price-tier conversion within the three largest anonymized category groups](plots/07_price_categories.png)
- The three largest first-level category hashes cover **{catcoverage:.2f}%** of known-price views. Low-tier versus high-tier purchase rates are **{cat_rates_a}** in Category A, **{cat_rates_b}** in B, and **{cat_rates_c}** in C. The high-price gap is therefore not solely a difference between these broad categories.
- Category C is not monotonic: middle-tier purchase conversion is **{cat_c_mid:.2f}%**, versus **{cat_c_low:.2f}%** for its low tier. Its low-tier denominator is only **{cat_c_n:,} views**, versus **{cat_c_mid_n:,}** in the middle. Broad-category stratification does not control individual product mix, availability or shopper intent; prioritize experiments by segment rather than making a universal price claim.

![Earlier popularity compared with later reach, add rates, purchases, and within-price conversion](plots/08_popularity.png)
- Popularity is measured **before** the evaluated outcomes: rank **{num(prior.skus.sum())} SKUs** by viewing sessions in the first **30 days**, then assess **{num(pop.views.sum())} viewed pairs** over the remaining approximately **60 days**. The top **{num(priorhead.skus)} SKUs (10%)** attract **{viewshare.iloc[0]:.1f}% of later views** and **{buyshare.iloc[0]:.1f}% of later view-linked purchases**, supporting their importance for reach.
- Earlier popularity is not uniformly associated with higher conversion: the top group records **{head.add_rate:.2f}% adds** and **{head.buy_rate:.2f}% purchases ({num(head.buys)}/{num(head.views)})**, versus **{tail.add_rate:.2f}%** and **{tail.buy_rate:.2f}% ({num(tail.buys)}/{num(tail.views)})** for the bottom half. Price buckets **8–10** account for **{pct(head.high_price_views,head.views):.1f}%** of top-group views but **{pct(tail.high_price_views,tail.views):.1f}%** of bottom-group views; within buckets **5–10** (each group has at least **3,000 views** per bucket), the purchase-rate ordering changes. Popularity alone is an incomplete merchandising signal; newly viewed products are not necessarily newly listed products.

## Summary

![Five planning priorities with their numerical evidence and denominators](plots/09_summary.png)
- **Investigate the product-to-cart transition first:** **{pct(pf.viewed-pf.view_add,pf.viewed):.2f}%** of viewed session–SKU pairs have no later add; **{pct(pf.view_add-pf.view_add_buy,pf.view_add):.2f}%** of ordered adds have no later purchase. These are priorities for diagnosis, not verified recoverable sales.
- **Prioritize testing search improvements:** purchase incidence is **{yes_rate:.2f}% with search versus {no_rate:.2f}% without** among browsing sessions. The strong association warrants experimentation, not a causal uplift forecast.
- **Investigate high-price conversion barriers:** the cheapest versus most expensive bucket purchases at **{low.buy_rate:.2f}% versus {high.buy_rate:.2f}%** after a view. Ordinal buckets and observational data do not support a discount or revenue forecast.
- **Use popularity for reach, alongside price and conversion:** the prior top **10%** attracts **{viewshare.iloc[0]:.1f}%** of later views but purchases at **{head.buy_rate:.2f}%**, versus **{tail.buy_rate:.2f}%** for the bottom half; **{pct(head.high_price_views,head.views):.1f}% versus {pct(tail.high_price_views,tail.views):.1f}%** of their views are in expensive buckets.
- **Repair purchase and catalog linkage before setting abandonment or sales targets:** **{pct(pf.any_buy-pf.view_add_buy,pf.any_buy):.1f}%** of purchased session–SKU pairs lack a complete recorded path and **{mr.loc['purchase']:.2f}%** of purchase events lack price.
'''
report=report.replace('.png)\n- ', '.png)\n\n- ')
(ROOT/'report.md').write_text(report,encoding='utf-8')
metrics['definitions']={
 'view':'product_action=detail; generic pageviews excluded',
 'ordered_path':'strictly later detail → add → purchase, within supplied session',
 'price_outcome':'strictly later same-SKU purchase after detail, with or without recorded add',
 'search_comparator':'sessions with browsing records; search-only coverage sensitivity reported separately',
 'popularity':'first 30 days, distinct session-SKU views; later first-view pairs only; ties broken by SKU',
 'rates':'descriptive; session and SKU dependence not modeled; no causal effects estimated',
 'time':'UTC; provider-shifted dates; partial boundary days retained',
 'reproduce':'python eda.py',
 'software':{'python':__import__('sys').version.split()[0],'duckdb':duckdb.__version__,'pandas':pd.__version__,'numpy':np.__version__,'matplotlib':matplotlib.__version__}}
(ROOT/'metrics.json').write_text(json.dumps(metrics,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
# Output integrity, not an implementation-mirroring test suite.
import re
assert re.findall(r'^## (.+)$',report,re.M)==['Aim 1: Funnel','Aim 2: Search','Aim 3: Products and price','Summary']
for target in re.findall(r'!\[[^\]]*\]\(([^)]+)\)',report): assert (ROOT/target).is_file(),target
assert len(re.findall(r'^- ',report.split('## Summary')[1],re.M)) in range(3,6)
assert all(re.search(r'\d',line) for line in report.splitlines() if line.startswith('- '))
print(f'Wrote report.md, metrics.json and {len(list(OUT.glob("*.png")))} PNG plots.',flush=True)
