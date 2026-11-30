"""Independent pandas/event-scan validation: python validate.py (after analyze.py)."""
from pathlib import Path
import json
import re
import pandas as pd

ROOT=Path(__file__).resolve().parent
sid='session_id_hash'; sku='product_sku_hash'; action='product_action'; ts='server_timestamp_epoch_ms'
all_sessions=set(); pieces=[]
for chunk in pd.read_csv(ROOT/'data'/'browsing_train.csv',usecols=[sid,sku,action,ts],chunksize=300_000):
    all_sessions.update(chunk[sid])
    pieces.append(chunk.loc[chunk[action].isin(['detail','add','purchase']),[sid,sku,action,ts]])
events=pd.concat(pieces,ignore_index=True)
del pieces
# Sort ties in eligible stage order to reproduce non-strict time semantics.
events['stage']=events[action].map({'detail':0,'add':1,'purchase':2})
events=events.sort_values([ts,'stage'])
s_view=set();s_add=set();s_buy=set();p_view=set();p_add=set();p_buy=set();p_view_buy=set();any_buy=set()
for session,product,kind,time,stage in events[[sid,sku,action,ts,'stage']].itertuples(index=False,name=None):
    pair=(session,product)
    if kind=='detail':
        s_view.add(session);p_view.add(pair)
    elif kind=='add':
        if session in s_view:s_add.add(session)
        if pair in p_view:p_add.add(pair)
    elif kind=='purchase':
        any_buy.add(session)
        if session in s_add:s_buy.add(session)
        if pair in p_add:p_buy.add(pair)
        if pair in p_view:p_view_buy.add(pair)
f=pd.read_csv(ROOT/'tables'/'funnel.csv')
checks={
 'browsing_sessions':(len(all_sessions),int(f.iloc[0].total)),
 'session_views':(len(s_view),int(f.iloc[0].viewed)),
 'session_ordered_adds':(len(s_add),int(f.iloc[0].added)),
 'session_ordered_buys':(len(s_buy),int(f.iloc[0].bought)),
 'session_any_buys':(len(any_buy),int(f.iloc[0].any_buy)),
 'pair_views':(len(p_view),int(f.iloc[1].viewed)),
 'pair_ordered_adds':(len(p_add),int(f.iloc[1].added)),
 'pair_ordered_buys':(len(p_buy),int(f.iloc[1].bought)),
 'pair_purchase_after_view':(len(p_view_buy),int(pd.read_csv(ROOT/'tables'/'price.csv').bought_pairs.sum()))
}
for name,(observed,expected) in checks.items():
    assert observed==expected,(name,observed,expected)
    print(f'{name}: {observed:,} verified')
search=pd.read_csv(ROOT/'data'/'search_train.csv',usecols=[sid,ts])
search_ids=set(search[sid]);matched=search_ids&all_sessions
assoc=pd.read_csv(ROOT/'tables'/'search_association.csv').set_index('cohort')
assert len(matched)==int(assoc.loc['Recorded search','sessions'])
assert len(matched&any_buy)==int(assoc.loc['Recorded search','buyers'])
assert len((all_sessions-search_ids)&any_buy)==int(assoc.loc['No recorded search','buyers'])
print('Search cohort denominators and buyers independently verified')
report=(ROOT/'report.md').read_text()
assert re.findall(r'^#+ .*$',report,re.M)==['# EDA report','## Aim 1: Funnel','## Aim 2: Search','## Aim 3: Products and price','## Summary']
links=re.findall(r'!\[.*?\]\((.*?)\)',report)
assert len(links)==8 and all((ROOT/p).is_file() for p in links)
assert len(re.findall(r'^- ',report.split('## Summary')[1],re.M)) in range(3,6)
plot_seen=False
for line in report.splitlines():
    if line.startswith('#'):plot_seen=False
    if line.startswith('!['):plot_seen=True
    if line.startswith('- '):
        assert plot_seen,'Bullet has no preceding plot in its section'
        assert re.search(r'\d',line),'Bullet has no number'
result={'independent_counts':{k:v[0] for k,v in checks.items()},'search_cohorts_verified':True,'report_structure_verified':True,'plot_files':links}
(ROOT/'tables'/'validation.json').write_text(json.dumps(result,indent=2))
print('Report structure, numerical bullets and all 8 plot links verified')
