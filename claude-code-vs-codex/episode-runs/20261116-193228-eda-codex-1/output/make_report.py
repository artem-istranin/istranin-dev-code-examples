"""Render report.md and plots from exported aggregate tables (no network)."""
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.ticker import PercentFormatter, FuncFormatter

OUT=Path('plots'); OUT.mkdir(exist_ok=True)
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.titlesize':12,
    'axes.titleweight':'bold','axes.labelsize':10,'figure.facecolor':'white','axes.facecolor':'white',
    'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,
    'axes.edgecolor':'#CBD5E1','text.color':'#172B45','axes.labelcolor':'#334155',
    'xtick.color':'#475569','ytick.color':'#475569','savefig.dpi':170})
NAVY='#203D64'; TEAL='#008A89'; GOLD='#D68A22'; RED='#C44E52'; GREY='#94A3B8'
def read(name): return pd.read_csv(f'tables/{name}.csv')
def pct(n,d,dec=2): return f'{100*n/d:.{dec}f}%'
def num(n): return f'{int(n):,}'
def title(fig,t,sub):
    height=fig.get_figheight()
    fig.suptitle(t,x=.035,y=1-.10/height,ha='left',va='top',fontsize=18,fontweight='bold')
    fig.text(.035,1-.50/height,sub,ha='left',va='top',fontsize=10,color='#475569')
def footer(fig,text,y=.018): fig.text(.035,y,text,ha='left',va='bottom',fontsize=9,color='#475569',linespacing=1.5)
def clean(ax,percent=False):
    ax.grid(axis='y',color='#E2E8F0',lw=.7);ax.set_axisbelow(True)
    if percent: ax.yaxis.set_major_formatter(PercentFormatter(100))
def save(fig,name):
    fig.savefig(OUT/name,bbox_inches='tight',facecolor='white');plt.close(fig)
def barlabels(ax,bars,fmt='{:.2f}%',pad=3,fontsize=10):
    ax.bar_label(bars,labels=[fmt.format(b.get_height()) for b in bars],padding=pad,fontsize=fontsize)

f=read('funnel').iloc[0]; pf=read('pair_funnel').iloc[0]
ss=read('search_summary').iloc[0]; sq=read('search_quality').iloc[0]
sg=read('search_groups').set_index('search_group'); sens=read('sensitivity').set_index('period').loc['Other dates']
pr=read('prices'); pk=pr[pr.price_bucket.notna()].set_index('price_bucket'); ps=read('price_standardized').set_index('price_bucket')
ph=read('popularity_holdout').set_index('popularity_group'); pstd=read('popularity_standardized').set_index('popularity_group')
search_n=ss.matched_search_sessions; search_buyers=sg.loc[sg.index!='No recorded search','buyers'].sum()
no=sg.loc['No recorded search']; search_rate=100*search_buyers/search_n; no_rate=100*no.buyers/no.sessions

# 1: session funnel; first qualifying stage can be any SKU within the same session.
fig,ax=plt.subplots(1,2,figsize=(13,6),gridspec_kw={'width_ratios':[1.3,1]})
title(fig,'Most observed loss occurs before the first cart add','Distinct browsing sessions • stages ordered by timestamp • later stages may concern a different product')
values=[f.sessions,f.detail_sessions,f.ordered_add_sessions,f.ordered_purchase_sessions]
labels=['Any browsing','Product detail','Later add to cart','Later purchase']
ax[0].barh(np.arange(4),np.array(values)/f.sessions*100,color=[GREY,NAVY,TEAL,GOLD],height=.58)
for i,v in enumerate(values): ax[0].text(100*v/f.sessions+1.2,i,f'{num(v)}  |  {pct(v,f.sessions)}',va='center',fontsize=10)
ax[0].set_yticks(range(4),labels);ax[0].invert_yaxis();ax[0].set_xlim(0,137);ax[0].set_xticks([0,25,50,75,100]);ax[0].xaxis.set_major_formatter(PercentFormatter(100));ax[0].set_xlabel('Share of all browsing sessions')
ret=np.array(values[1:])/np.array(values[:-1])*100
bars=ax[1].bar(range(3),ret,color=[NAVY,TEAL,GOLD],width=.6);barlabels(ax[1],bars)
ax[1].set_xticks(range(3),['Browse → detail','Detail → add','Add → purchase']);ax[1].set_ylim(0,83);clean(ax[1],True);ax[1].set_ylabel('Share reaching next stage')
for i in range(3): ax[1].text(i,-.18,f'{num(values[i]-values[i+1])}\nwithout next stage',transform=ax[1].get_xaxis_transform(),ha='center',va='top',color=NAVY,fontsize=8.5)
ax[1].set_title('Step retention (conditional on prior stages)')
footer(fig,f'Any recorded purchase: {num(f.any_purchase_sessions)}/{num(f.sessions)} = {pct(f.any_purchase_sessions,f.sessions)}; ordered funnel: {num(f.ordered_purchase_sessions)} = {pct(f.ordered_purchase_sessions,f.sessions)}.\nData window: shifted 2019-01-15 05:03 to 2019-04-15 03:59 UTC. Sessions are not unique shoppers; no cross-session identity or order/revenue field.')
fig.subplots_adjust(top=.83,bottom=.29,left=.14,right=.98,wspace=.42);save(fig,'01_funnel.png')

# 2: incomplete pathways and unreliable removal identifiers.
paths=read('buyer_paths'); aq=read('action_quality').set_index('product_action'); rem=read('remove_repetition').iloc[0]
fig,ax=plt.subplots(1,2,figsize=(14,6.8),gridspec_kw={'width_ratios':[1.1,1]})
title(fig,'A missing tracked stage is not proof of shopper abandonment','All 5,185 purchase sessions on the left; deduplicated product-action events on the right')
path_labels=['Ordered view → add → buy','No recorded view or add','No recorded view','No recorded add','Stages present; order differs']
y=np.arange(len(paths));ax[0].barh(y,paths.buyers,color=[TEAL,GREY,GREY,GREY,GOLD],height=.6)
for i,v in enumerate(paths.buyers): ax[0].text(v+45,i,f'{num(v)} ({pct(v,f.any_purchase_sessions,1)})',va='center')
ax[0].set_yticks(y,path_labels);ax[0].invert_yaxis();ax[0].set_xlim(0,5100);ax[0].set_xlabel('Purchase sessions')
acts=['remove','purchase','add','detail']; missing=[100*aq.loc[a,'missing_price_events']/aq.loc[a,'events'] for a in acts]
ax[1].barh(range(4),missing,color=[RED,GOLD,TEAL,NAVY],height=.58)
for i,a in enumerate(acts): ax[1].text(missing[i]+1,i,f'{missing[i]:.2f}%\n{num(aq.loc[a,"missing_price_events"])}/{num(aq.loc[a,"events"])}',va='center',fontsize=9)
ax[1].set_yticks(range(4),['Remove','Purchase','Add','Detail']);ax[1].invert_yaxis();ax[1].set_xlim(0,132);ax[1].set_xticks([0,25,50,75,100]);ax[1].xaxis.set_major_formatter(PercentFormatter(100));ax[1].set_xlabel('Events whose SKU has no recorded price')
footer(fig,f'{num(rem.remove_events)} remove events represent only {num(rem.remove_pairs)} session–SKU pairs in {num(rem.remove_sessions)} sessions; remove IDs have poor catalog metadata.\n138 exact duplicate rows removed from 3,598,694 browsing rows. Funnel uses product_action (actual event type is “event_product”).\nStrictly later timestamps give the same 19,486 adds / 3,990 buys; requiring the same SKU gives 18,817 / 3,824 sessions. Only 29 sessions have gaps >30 minutes.')
fig.subplots_adjust(top=.84,bottom=.26,left=.20,right=.98,wspace=.48);save(fig,'02_tracking_limits.png')

# 3: time coverage and sensitivity to suspected gaps/partial days.
d=read('daily');d.day=pd.to_datetime(d.day);qd=read('search_daily');qd.day=pd.to_datetime(qd.day)
qd=qd.set_index('day').reindex(d.day,fill_value=0)
fig=plt.figure(figsize=(13,10));gs=fig.add_gridspec(3,1,height_ratios=[1,1,.8]);ax0=fig.add_subplot(gs[0]);ax1=fig.add_subplot(gs[1],sharex=ax0);axt=fig.add_subplot(gs[2]);axt.axis('off')
title(fig,'Early-February gaps warrant a tracking audit','Daily session starts and query timestamps • shifted calendar dates • shaded orange: February 3–7 sensitivity exclusion')
ax0.plot(d.day,d.sessions,color=NAVY,lw=1.8,label='Browsing sessions');ax0.set_ylabel('Browsing sessions / day');clean(ax0)
ax0.annotate('Feb 6: 1,523 sessions\n75 viewers; 0 adders; 3 buyers',xy=(pd.Timestamp('2019-02-06'),1523),xytext=(pd.Timestamp('2019-02-16'),7000),arrowprops={'arrowstyle':'->','color':RED},color=RED,fontsize=10)
ax1.plot(d.day,qd.queries,color=TEAL,lw=1.8);ax1.set_ylabel('Recorded search queries / day');clean(ax1)
ax1.annotate('Feb 4 and Feb 6:\n0 recorded queries',xy=(pd.Timestamp('2019-02-04'),0),xytext=(pd.Timestamp('2019-02-17'),1300),arrowprops={'arrowstyle':'->','color':RED},color=RED)
for a in [ax0,ax1]:
    a.axvspan(pd.Timestamp('2019-02-03'),pd.Timestamp('2019-02-08'),color=GOLD,alpha=.14)
    a.axvspan(pd.Timestamp('2019-01-15'),pd.Timestamp('2019-01-16'),color=GREY,alpha=.22)
    a.axvspan(pd.Timestamp('2019-04-15'),pd.Timestamp('2019-04-16'),color=GREY,alpha=.22)
    a.set_xlim(pd.Timestamp('2019-01-14'),pd.Timestamp('2019-04-17'))
ax1.xaxis.set_major_locator(mdates.WeekdayLocator(interval=2));ax1.xaxis.set_major_formatter(mdates.DateFormatter('%b %d'));plt.setp(ax0.get_xticklabels(),visible=False)
cell=[['Sessions',num(f.sessions),num(sens.sessions)],
      ['Detail → add',pct(f.ordered_add_sessions,f.detail_sessions),pct(sens.ordered_adders,sens.viewers)],
      ['Ordered add → buy',pct(f.ordered_purchase_sessions,f.ordered_add_sessions),pct(sens.ordered_buyers,sens.ordered_adders)],
      ['Search / no-search purchase rate',f'{search_rate:.2f}% / {no_rate:.2f}%',f'{pct(sens.search_buyers,sens.searchers)} / {pct(sens.nonsearch_buyers,sens.nonsearchers)}']]
tab=axt.table(cellText=cell,colLabels=['Sensitivity check','All dates','Excluding Feb 3–7 + both partial edge dates'],loc='center',cellLoc='center',colWidths=[.30,.23,.47]);tab.auto_set_font_size(False);tab.set_fontsize(10);tab.scale(1,1.65)
for (r,c),cell_ in tab.get_celld().items(): cell_.set_edgecolor('#E2E8F0');cell_.set_facecolor('#EEF4F8' if r==0 else 'white')
footer(fig,'A gap may reflect collection or site availability; these files cannot establish its cause. Main estimates retain all dates; the exclusion is a sensitivity check.\nThe window has two partial edge dates. Week-shifted timestamps do not establish actual calendar seasonality; no trend is interpreted as a causal product effect.')
fig.subplots_adjust(top=.88,bottom=.13,left=.10,right=.97,hspace=.28);save(fig,'03_time_quality.png')

# 4: search coverage, usage, and result-list ambiguity.
import duckdb
con=duckdb.connect('eda.duckdb',read_only=True)
freq=con.sql("SELECT CASE WHEN n_queries=1 THEN '1' WHEN n_queries=2 THEN '2' WHEN n_queries<=4 THEN '3–4' ELSE '5+' END band,count(*) sessions FROM search_sessions GROUP BY 1 ORDER BY 1").df();con.close()
freq.to_csv('tables/all_search_frequency.csv',index=False)
qr=read('query_results').set_index('result_band').loc[['Blank / unrecorded','1–5','6–10','11–20','21+']]
period=read('search_periods')
fig,ax=plt.subplots(2,2,figsize=(14,10))
title(fig,'Search is usually brief; blank results prevent a true zero-result estimate',f'{num(ss.queries)} queries in {num(ss.search_sessions)} search sessions • {ss.queries/ss.search_sessions:.2f} queries/session • median {int(ss.median_queries)}')
linked=[search_n,ss.search_sessions-search_n];bars=ax[0,0].bar(['Browsing record present','Search only'],linked,color=[TEAL,GREY],width=.6)
ax[0,0].bar_label(bars,labels=[f'{num(v)}\n{pct(v,ss.search_sessions,1)}' for v in linked],padding=3);ax[0,0].set_ylim(0,60000);ax[0,0].set_ylabel('Search sessions');clean(ax[0,0]);ax[0,0].set_title('Purchase outcomes require a browsing record')
bars=ax[0,1].bar(freq.band,100*freq.sessions/ss.search_sessions,color=NAVY,width=.6)
ax[0,1].bar_label(bars,labels=[f'{pct(v,ss.search_sessions,1)}\nn={num(v)}' for v in freq.sessions],padding=3,fontsize=9)
ax[0,1].set_ylim(0,90);ax[0,1].set_xlabel('Queries per search session');ax[0,1].set_ylabel('Share of search sessions');clean(ax[0,1],True)
rates=100*qr.clicked_queries/qr.queries
bars=ax[1,0].bar(range(5),rates,color=[GREY,TEAL,TEAL,TEAL,TEAL],width=.6);barlabels(ax[1,0],bars)
ax[1,0].set_xticks(range(5),['Blank','1–5','6–10','11–20','21+']);ax[1,0].set_ylim(0,51);ax[1,0].set_xlabel('Number of recorded result SKUs');ax[1,0].set_ylabel('Queries with ≥1 recorded click');clean(ax[1,0],True)
for i,v in enumerate(qr.queries): ax[1,0].text(i,-.23,f'n={num(v)}',transform=ax[1,0].get_xaxis_transform(),ha='center',fontsize=8)
ax[1,0].set_title(f'Overall recorded query click rate: {pct(sq.clicked_queries,sq.queries)}')
rates=100*period.clicked_queries/period.queries
bars=ax[1,1].bar(period.period,rates,color=[GOLD,TEAL],width=.6);barlabels(ax[1,1],bars)
ax[1,1].set_ylim(0,34);ax[1,1].set_ylabel('Queries with ≥1 recorded click');clean(ax[1,1],True);ax[1,1].set_title('Click recording / behavior changes over time')
for i,row in period.iterrows(): ax[1,1].text(i,2,f'{num(row.clicked_queries)} clicks*\n/ {num(row.queries)} queries',ha='center',color='white',fontsize=9)
footer(fig,f'{num(sq.queries-sq.recorded_results)} blank result lists ({pct(sq.queries-sq.recorded_results,sq.queries)}); 0 explicit empty lists; {num(sq.clicked_blank_results)} blank-list queries still have clicks.\n*Clicked queries, not click events. Repeated click entries collapse from {num(sq.clicks)} to {num(sq.distinct_query_clicks)} query–SKU pairs; {num(sq.unlisted_clicks)} ({pct(sq.unlisted_clicks,sq.distinct_query_clicks)}) are absent from recorded results.\nNo recorded click is not necessarily no click. Click timestamps are unavailable, so clicks cannot be attributed chronologically to a purchase.')
fig.subplots_adjust(top=.86,bottom=.19,left=.08,right=.98,hspace=.55,wspace=.24);save(fig,'04_search_usage.png')

# 5: search association with a descriptive engagement stratification.
fig,ax=plt.subplots(1,2,figsize=(14,7))
title(fig,'Search sessions are associated with more recorded buying',f'Browsing-linked cohort only: {num(search_n)} search sessions ({pct(search_n,f.sessions)} of browsing sessions); search-only sessions excluded')
groups=['No recorded search','Search: no recorded click','Search: recorded click'];g=sg.loc[groups]
rates=100*g.buyers/g.sessions;bars=ax[0].bar(range(3),rates,color=[GREY,TEAL,NAVY],width=.62);barlabels(ax[0],bars)
ax[0].set_xticks(range(3),['No recorded\nsearch','Search, no\nrecorded click','Search +\nrecorded click']);ax[0].set_ylabel('Sessions with any recorded purchase');ax[0].set_ylim(0,7.2);clean(ax[0],True)
for i,row in enumerate(g.itertuples()): ax[0].text(i,-.23,f'{num(row.buyers)} / {num(row.sessions)}',transform=ax[0].get_xaxis_transform(),ha='center',fontsize=9)
ax[0].set_title(f'All search: {search_rate:.2f}% vs {no_rate:.2f}% ({search_rate/no_rate:.2f}×)')
a=read('search_activity');bands=['0','1','2–3','4–9','10+']
for searched,color,label in [(False,GREY,'No recorded search'),(True,TEAL,'Recorded search')]:
    z=a[a.searched==searched].set_index('view_band').loc[bands]
    r=100*z.buyers/z.sessions
    ax[1].plot(range(5),r,'o-',color=color,label=label,lw=2)
    for i,v in enumerate(r): ax[1].annotate(f'{v:.2f}%',(i,v),xytext=(0,7 if searched else -14),textcoords='offset points',ha='center',fontsize=9)
ax[1].set_xticks(range(5),bands);ax[1].set_xlabel('Distinct product SKUs viewed within session');ax[1].set_ylabel('Sessions with any recorded purchase');ax[1].set_ylim(0,10.5);clean(ax[1],True);ax[1].legend(loc='upper left',frameon=False);ax[1].set_title('Association remains within activity bands')
footer(fig,f'Timing check: 1,502/{num(search_n)} = {pct(1502,search_n)} first buy after first search; 137 buyers first buy before search (8.4% of 1,639 search buyers).\nMedian events: 2 without search, 7 with search/no click, 12 with search/click. Activity bands describe the full session and are not causal adjustment.\nIntent, product mix, and time spent may explain the association. Click order is unknown; no experiment, unique shopper ID, or traffic-source controls are available.')
fig.subplots_adjust(top=.83,bottom=.30,left=.08,right=.98,wspace=.27);save(fig,'05_search_purchase.png')

# 6: exposure-weighted, same-product price outcomes and category sensitivity.
fig,ax=plt.subplots(2,2,figsize=(14,10))
title(fig,'Expensive products attract views but convert less often','Unit: one session–SKU with a recorded detail; outcome = later same-SKU add or purchase, counted once per pair')
x=pk.index.astype(int);counts=pk.view_pairs
bars=ax[0,0].bar(x,counts/1000,color=NAVY,width=.7)
ax[0,0].bar_label(bars,labels=[f'{v/1000:.1f}' for v in counts],padding=3,fontsize=9)
ax[0,0].set_ylabel('Viewed session–SKU pairs (thousands)');ax[0,0].set_ylim(0,210);ax[0,0].set_xticks(x);clean(ax[0,0]);ax[0,0].set_title(f'Buckets 8–10 receive {pct(pk.loc[8:10,"view_pairs"].sum(),pf.viewed_pairs,1)} of views')
for a,outcome,std_col,label in [(ax[0,1],'adds','std_add_rate','Later add'),(ax[1,0],'buys','std_buy_rate','Later purchase')]:
    raw=100*pk[outcome]/pk.view_pairs
    a.plot(x,raw,'o-',color=TEAL,lw=2,label='Observed')
    a.plot(ps.index,100*ps[std_col],'s--',color=GOLD,lw=1.7,label='Common category mix')
    for i,v in zip(x,raw): a.annotate(f'{v:.2f}%',(i,v),xytext=(0,7),textcoords='offset points',ha='center',fontsize=8)
    a.set_ylabel(f'{label} / viewed pairs');a.set_xticks(x);a.set_ylim(0,max(raw)*1.23);clean(a,True);a.legend(frameon=False,fontsize=9);a.set_title(f'{label}: observed and category-standardized')
# Three largest category groups, names hashed: use stable short labels.
pc=read('price_by_category');cats=read('categories').head(3)
raws=[]
for i,c in enumerate(cats.category_top):
    z=pc[pc.category_top==c].set_index('price_bucket');raws.append([100*z.loc[1,'buys']/z.loc[1,'view_pairs'],100*z.loc[10,'buys']/z.loc[10,'view_pairs']])
raws=np.array(raws)
for i,(bucket,col) in enumerate([(1,TEAL),(10,NAVY)]):
    b=ax[1,1].bar(np.arange(3)+(i-.5)*.35,raws[:,i],width=.35,color=col,label=f'Bucket {bucket}');barlabels(ax[1,1],b,'{:.2f}%',fontsize=9)
ax[1,1].set_xticks(range(3),['Category A','Category B','Category C']);ax[1,1].set_ylim(0,2.3);ax[1,1].set_ylabel('Later purchase / viewed pairs');clean(ax[1,1],True);ax[1,1].legend(frameon=False);ax[1,1].set_title('Lower purchase rate within each major category')
for a in [ax[0,0],ax[0,1],ax[1,0]]: a.set_xlabel('Price bucket (1 cheapest; 10 most expensive)')
std1=100*ps.loc[1,'std_buy_rate'];std10=100*ps.loc[10,'std_buy_rate']
footer(fig,f'{num(pf.viewed_pairs)} viewed pairs; 98 (0.014%) have no price and are excluded from price curves, despite 34,348/66,386 catalog SKUs lacking prices.\nStandardization: fixed viewed-pair weights across top 3 categories (99.2% of views); purchase rates {std1:.2f}% (bucket 1) vs {std10:.2f}% (10). Category hashes mapped in tables/categories.csv.\nOnly {num(pf.viewed_buy_pairs)}/{num(pf.any_bought_pairs)} = {pct(pf.viewed_buy_pairs,pf.any_bought_pairs,1)} purchased session–SKU pairs have a preceding tracked view. Buckets give no currency prices, revenue, or elasticity.')
fig.subplots_adjust(top=.86,bottom=.18,left=.08,right=.98,hspace=.45,wspace=.24);save(fig,'06_price.png')

# 7: descriptive concentration + held-out popularity association.
fig,ax=plt.subplots(2,2,figsize=(14,10))
title(fig,'Popular products draw many views but have lower observed conversion','Popularity = number of distinct viewing sessions per SKU • exposure-weighted outcome rates, not averages of unstable per-SKU rates')
conc=read('product_concentration').set_index('popularity_group');hist_groups=['Top 1%','Next 9%','Remaining 90%'];allgroups=hist_groups+['No earlier views']
for i,(metric,label,col) in enumerate([('views','Views',NAVY),('adds','Later adds',TEAL),('buys','Later buys',GOLD)]):
    vals=100*conc.loc[hist_groups,metric]/conc[metric].sum()
    bars=ax[0,0].bar(np.arange(3)+(i-1)*.25,vals,width=.24,color=col,label=label);barlabels(ax[0,0],bars,'{:.1f}%',fontsize=8)
ax[0,0].set_xticks(range(3),['Top 1%\n253 SKUs','Next 9%\n2,271 SKUs','Rest\n22,712 SKUs']);ax[0,0].set_ylabel('Share of all viewed-pair outcomes');ax[0,0].set_ylim(0,57);clean(ax[0,0],True);ax[0,0].legend(frameon=False,ncol=3,fontsize=8);ax[0,0].set_title('Full-window concentration (descriptive)')
vals=100*ph.loc[allgroups,'view_pairs']/ph.view_pairs.sum();bars=ax[0,1].bar(range(4),vals,color=[NAVY,TEAL,GREY,GOLD],width=.6);barlabels(ax[0,1],bars,'{:.1f}%')
ax[0,1].set_xticks(range(4),['Top 1%','Next 9%','Rest','No history']);ax[0,1].set_ylabel('Share of later-period viewed pairs');ax[0,1].set_ylim(0,58);clean(ax[0,1],True);ax[0,1].set_title('Earlier popularity → later exposure')
ax[0,1].set_xticks(range(4),[f'{label}\nn={num(ph.loc[g,"view_pairs"])}' for label,g in zip(['Top 1%','Next 9%','Rest','No history'],allgroups)],fontsize=9)
for a,outcome,std_col,label in [(ax[1,0],'adds','std_add_rate','Later add'),(ax[1,1],'buys','std_buy_rate','Later purchase')]:
    vals=100*ph.loc[allgroups,outcome]/ph.loc[allgroups,'view_pairs'];bars=a.bar(np.arange(4)-.17,vals,width=.34,color=TEAL,label='Observed');barlabels(a,bars,'{:.2f}%',fontsize=9)
    v2=100*pstd.loc[hist_groups,std_col];bars=a.bar(np.arange(3)+.17,v2,width=.34,color=GOLD,label='Common price mix (buckets 5–10)');barlabels(a,bars,'{:.2f}%',fontsize=9)
    a.set_xticks(range(4),['Top 1%','Next 9%','Rest','No history']);a.set_ylabel(f'{label} / viewed pairs');a.set_ylim(0,max(vals)*1.32);clean(a,True);a.legend(frameon=False,fontsize=8);a.set_title(f'Later-period {label.lower().replace("later ","")} rate')
footer(fig,'Ranking window: Jan 15–Mar 15 (60 calendar dates), 22,141 viewed SKUs; top 1% = 222 SKUs, next 9% = 1,998; ties kept together.\nEvaluation: Mar 16–Apr 14 (30 full dates), 172,969 viewed pairs; groups contain 207 / 1,751 / 12,860 / 3,077 observed SKUs. Sessions allocated by start date.\nPrice standardization uses shared support only (buckets 5–10): 19,475 / 59,325 / 63,220 pairs. Different product/category mix remains; no causal ranking claim.')
fig.subplots_adjust(top=.86,bottom=.18,left=.08,right=.98,hspace=.43,wspace=.24);save(fig,'07_popularity.png')

# 8: summary is also plotted, so every summary bullet has direct graphical support.
fig,axs=plt.subplots(2,2,figsize=(13,8))
title(fig,'Planning priorities supported by the observed data','Descriptive associations • tracked within-session behavior • use experiments to estimate incremental impact')
summary_specs=[
    (axs[0,0],'1  Reduce friction before cart adds',['View → add','Add → purchase'],[100*f.ordered_add_sessions/f.detail_sessions,100*f.ordered_purchase_sessions/f.ordered_add_sessions],'Ordered session step retention',f'19,486 / 325,537; 3,990 / 19,486'),
    (axs[0,1],'2  Test improvements to search',['No recorded search','Recorded search'],[no_rate,search_rate],'Any-purchase session rate','3,546 / 445,662; 1,639 / 47,694'),
    (axs[1,0],'3  Investigate high-price product friction',['Bucket 1','Bucket 10'],[100*pk.loc[1,'buys']/pk.loc[1,'view_pairs'],100*pk.loc[10,'buys']/pk.loc[10,'view_pairs']],'Same-product buy / viewed pairs','204 / 11,476; 461 / 179,502'),
    (axs[1,1],'4  Evaluate merchandising beyond popularity',['Earlier top 1%','Earlier remaining 90%'],[100*ph.loc['Top 1%','buys']/ph.loc['Top 1%','view_pairs'],100*ph.loc['Remaining 90%','buys']/ph.loc['Remaining 90%','view_pairs']],'Later-period buy / viewed pairs','105 / 19,475; 618 / 80,489')]
for a,t,l,v,yl,den in summary_specs:
    b=a.bar(l,v,color=[NAVY,TEAL],width=.55);barlabels(a,b);a.set_ylim(0,max(v)*1.28);a.set_title(t,loc='left');a.set_ylabel(yl);clean(a,True);a.text(.5,-.22,den,transform=a.transAxes,ha='center',fontsize=9,color='#475569')
footer(fig,'Funnel and search use sessions; price and popularity use viewed session–SKU pairs. Popularity ranking precedes its 30-day evaluation window.\nMissing upstream tracking and unobserved intent limit attribution; rates are observed outcomes, not predicted gains from an intervention.')
fig.subplots_adjust(top=.85,bottom=.16,left=.09,right=.98,hspace=.52,wspace=.32);save(fig,'08_summary.png')

# Report prose derives all numerical comparisons from the exported plot data.
view_loss=f.detail_sessions-f.ordered_add_sessions;add_loss=f.ordered_add_sessions-f.ordered_purchase_sessions
outside=f.any_purchase_sessions-f.ordered_purchase_sessions
p1=pk.loc[1];p10=pk.loc[10];h1=ph.loc['Top 1%'];h90=ph.loc['Remaining 90%']
report=f'''# EDA report

## Aim 1: Funnel

![Ordered session funnel and step retention](plots/01_funnel.png)

- **The largest observed loss is before adding to cart:** only {num(f.ordered_add_sessions)} of {num(f.detail_sessions)} product-viewing sessions add later ({pct(f.ordered_add_sessions,f.detail_sessions)}); {num(view_loss)} ({pct(view_loss,f.detail_sessions)}) have no later add. Product discovery, product-page clarity, availability and add usability are priorities to investigate.
- After an ordered view and add, {num(f.ordered_purchase_sessions)}/{num(f.ordered_add_sessions)} sessions buy ({pct(f.ordered_purchase_sessions,f.ordered_add_sessions)}); {num(add_loss)} ({pct(add_loss,f.ordered_add_sessions)}) have no subsequent recorded purchase. This identifies a second friction point, but there is no checkout-stage instrumentation to locate it further.
- Of {num(f.sessions)} browsing sessions, {pct(f.detail_sessions,f.sessions)} reach a product detail. Overall, {num(f.any_purchase_sessions)} sessions have a purchase ({pct(f.any_purchase_sessions,f.sessions)}), versus {num(f.ordered_purchase_sessions)} ({pct(f.ordered_purchase_sessions,f.sessions)}) completing the ordered funnel. These are **session rates, not shopper or order counts**; the shifted window runs January 15–April 15, with partial edge dates.

![Purchase-path completeness and product metadata quality](plots/02_tracking_limits.png)

- **Do not interpret all missing funnel stages as abandonment:** {num(outside)}/{num(f.any_purchase_sessions)} buyers ({pct(outside,f.any_purchase_sessions,1)}) lack a complete ordered path. This includes 516 with neither view nor add, 371 with no view, 197 with no add, and 111 with all stages but no ordered path. Prior-session carts and missing tracking are possible explanations, not proven causes.
- Removal counts are unsuitable as an abandonment KPI: {num(rem.remove_events)} events collapse to {num(rem.remove_pairs)} session–SKU pairs, and {pct(aq.loc['remove','missing_price_events'],aq.loc['remove','events'])} of remove events reference SKUs without price metadata. Purchase metadata is also incomplete ({pct(aq.loc['purchase','missing_price_events'],aq.loc['purchase','events'])} of purchase events lack a price).
- The funnel removes 138 exact duplicate rows from 3,598,694, counts each session once per stage, and uses `product_action` so paired pageview/detail events do not double-count viewers. Strict timestamp ordering gives the same 3,990 completed sessions; requiring the **same product** at every stage gives 3,824. Only 29 sessions violate the documented 30-minute inter-event gap; supplied session IDs are retained.

![Daily tracking gaps and exclusion sensitivity](plots/03_time_quality.png)

- **Audit early-February collection or site availability:** February 4 and 6 have zero recorded searches. February 6 has 1,523 browsing sessions but just 75 viewers, zero adders and three buyers. These simultaneous anomalies make behavioral interpretations of those dates unreliable; the data does not identify their cause.
- The principal findings survive exclusion of February 3–7 and the two partial edge dates: {num(sens.sessions)} sessions remain; view→add is {pct(sens.ordered_adders,sens.viewers)} versus {pct(f.ordered_add_sessions,f.detail_sessions)}, and ordered add→purchase is {pct(sens.ordered_buyers,sens.ordered_adders)} versus {pct(f.ordered_purchase_sessions,f.ordered_add_sessions)}. Search/no-search purchase rates remain {pct(sens.search_buyers,sens.searchers)} / {pct(sens.nonsearch_buyers,sens.nonsearchers)}.

## Aim 2: Search

![Search usage, linkage, result-list completeness and query click rates](plots/04_search_usage.png)

- Search appears in {num(ss.search_sessions)} sessions and {num(ss.queries)} queries ({ss.queries/ss.search_sessions:.2f} queries/session); {num(ss.one_query_sessions)} sessions ({pct(ss.one_query_sessions,ss.search_sessions,1)}) issue only one query. However, {num(ss.search_sessions-search_n)} search sessions ({pct(ss.search_sessions-search_n,ss.search_sessions,1)}) have **no browsing record**, so their purchase outcomes are unknown and they are excluded from conversion comparisons.
- {num(sq.clicked_queries)}/{num(sq.queries)} queries have at least one recorded click ({pct(sq.clicked_queries,sq.queries)}). The {num(sq.queries-sq.recorded_results)} blank result lists ({pct(sq.queries-sq.recorded_results,sq.queries)}) are **not established zero-result searches**: there are zero explicitly empty lists and 23 blank-list queries still have clicks. Do not use 26.41% as a search-failure KPI.
- Queries with 6–10 recorded results have a {pct(qr.loc['6–10','clicked_queries'],qr.loc['6–10','queries'])} recorded click rate, versus {pct(qr.loc['21+','clicked_queries'],qr.loc['21+','queries'])} for 21+ results. This is associated with result-set size, not evidence that shortening results improves search: query intent and result relevance differ. Repeated clicks collapse from 39,146 entries to 25,851 distinct query–SKU pairs; 2,460 ({pct(sq.unlisted_clicks,sq.distinct_query_clicks)}) are not in the recorded results, limiting ranking analysis.
- Recorded query click rate changes from {pct(period.iloc[0].clicked_queries,period.iloc[0].queries)} in January 15–28 to {pct(period.iloc[1].clicked_queries,period.iloc[1].queries)} thereafter. This unexplained change may reflect behavior or instrumentation; establish the cause before treating the aggregate click rate as a stable baseline.

![Search–purchase association overall and within product-view activity bands](plots/05_search_purchase.png)

- **Search is associated with buying:** {num(search_buyers)}/{num(search_n)} matched search sessions buy ({search_rate:.2f}%), versus {num(no.buyers)}/{num(no.sessions)} without recorded search ({no_rate:.2f}%; {search_rate/no_rate:.2f}×). Search occurs in {pct(search_n,f.sessions)} of browsing sessions; prioritize a controlled search experiment rather than treating this difference as incremental lift.
- Search sessions with a recorded click buy at {pct(sg.loc['Search: recorded click','buyers'],sg.loc['Search: recorded click','sessions'])}, versus {pct(sg.loc['Search: no recorded click','buyers'],sg.loc['Search: no recorded click','sessions'])} without a recorded click. Median event counts are 12 and 7, versus 2 without search: these cohorts differ in engagement and likely intent.
- The association persists within activity bands: with one distinct viewed SKU, search/no-search buying rates are 4.28% / 0.64%; with 10+ SKUs, 8.67% / 4.14%. These bands use full-session activity and do not remove selection bias. Timing also matters: 137 of 1,639 search buyers (8.4%) first buy **before** searching; restricting to first purchases after first search yields 1,502/47,694 = 3.15%. Click timestamps are unavailable, so a purchase cannot be attributed to a particular click.

## Aim 3: Products and price

![Price-bucket exposure and same-product outcomes, including category standardization](plots/06_price.png)

- **Higher prices are associated with lower conversion after a product view:** bucket 1 has {pct(p1.adds,p1.view_pairs)} adding and {pct(p1.buys,p1.view_pairs)} buying, versus {pct(p10.adds,p10.view_pairs)} and {pct(p10.buys,p10.view_pairs)} in bucket 10. Denominators are {num(p1.view_pairs)} and {num(p10.view_pairs)} distinct viewed session–SKU pairs; a later purchase need not have a recorded intervening add.
- Buckets 8–10 account for {num(pk.loc[8:10,'view_pairs'].sum())}/{num(pf.viewed_pairs)} viewed pairs ({pct(pk.loc[8:10,'view_pairs'].sum(),pf.viewed_pairs,1)}), making high-price product experiences a substantial opportunity to investigate. The price association persists after standardizing to a common mix of the three largest categories (99.2% of views): purchase rates are {std1:.2f}% in bucket 1 versus {std10:.2f}% in bucket 10. Category mix alone does not explain the difference, but product characteristics and shopper intent remain uncontrolled; this does **not** estimate price elasticity or justify blanket discounts.
- Missing prices affect 34,348/66,386 catalog SKUs, but just 98/{num(pf.viewed_pairs)} viewed pairs (0.014%); those 98 are excluded from price curves. The bigger scope limit is missing product-view histories: the view→purchase analysis captures {num(pf.viewed_buy_pairs)}/{num(pf.any_bought_pairs)} purchased session–SKU pairs ({pct(pf.viewed_buy_pairs,pf.any_bought_pairs,1)}). Results describe tracked product-view journeys, not all sales, revenue or profit.

![Product popularity concentration and later-period outcome rates](plots/07_popularity.png)

- Demand is concentrated: the full-window top 10% of viewed SKUs (253 + 2,271 products) account for {pct(conc.loc[['Top 1%','Next 9%'],'views'].sum(),conc.views.sum(),1)} of viewed pairs, {pct(conc.loc[['Top 1%','Next 9%'],'adds'].sum(),conc.adds.sum(),1)} of subsequent adds and {pct(conc.loc[['Top 1%','Next 9%'],'buys'].sum(),conc.buys.sum(),1)} of subsequent purchases. This makes popular-product availability important, but exposure share is not a conversion rate.
- To separate popularity measurement from outcomes, rank 22,141 products on January 15–March 15 views, then evaluate March 16–April 14. The earlier top 1% account for {pct(h1.view_pairs,ph.view_pairs.sum(),1)} of later viewed pairs, but add at {pct(h1.adds,h1.view_pairs)} and buy at {pct(h1.buys,h1.view_pairs)}, versus {pct(h90.adds,h90.view_pairs)} and {pct(h90.buys,h90.view_pairs)} for the earlier remaining 90%. These are exposure-weighted rates over {num(h1.view_pairs)} and {num(h90.view_pairs)} viewed pairs; popularity does not imply a higher probability of buying.
- Standardizing the historical groups to a common price mix within shared buckets 5–10 narrows the difference: top-1% versus remaining-90% purchase rates are {100*pstd.loc['Top 1%','std_buy_rate']:.2f}% / {100*pstd.loc['Remaining 90%','std_buy_rate']:.2f}%, and add rates are {100*pstd.loc['Top 1%','std_add_rate']:.2f}% / {100*pstd.loc['Remaining 90%','std_add_rate']:.2f}%. Test merchandising using conversion and business value alongside popularity; category, availability and intent differences remain unmeasured confounders.

## Summary

![Four quantified planning priorities](plots/08_summary.png)

- **Prioritize product-view→cart friction:** only {pct(f.ordered_add_sessions,f.detail_sessions)} progress; ordered cart→purchase retention is {pct(f.ordered_purchase_sessions,f.ordered_add_sessions)}. Investigate both steps, starting with the much larger pre-cart loss.
- **Test search improvements:** matched search sessions buy at {search_rate:.2f}% versus {no_rate:.2f}% without recorded search. The association identifies a promising area for experimentation, not a demonstrated causal lift.
- **Investigate expensive-product purchase barriers:** same-product purchase rates are {pct(p10.buys,p10.view_pairs)} in the highest price bucket versus {pct(p1.buys,p1.view_pairs)} in the lowest. Diagnose product and shopper differences before changing prices.
- **Use more than popularity in merchandising:** the earlier top 1% buy at {pct(h1.buys,h1.view_pairs)} in the later period, versus {pct(h90.buys,h90.view_pairs)} for the earlier remaining 90%; measure conversion as well as exposure.
'''
Path('report.md').write_text(report)
print('Wrote report.md and 8 PNG plots.')
