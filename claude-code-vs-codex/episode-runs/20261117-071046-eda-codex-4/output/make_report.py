"""Render PNG plots and report.md from the tables produced by analyze.py."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter, FuncFormatter

ROOT = Path(__file__).resolve().parent
BLUE = '#245780'
TEAL = '#138579'
ORANGE = '#CD772C'
RED = '#B44E58'
GREY = '#85949E'
LIGHT = '#E7EDF0'
COLORS = [BLUE, TEAL, ORANGE, GREY]

def read(name):
    return pd.read_csv(ROOT/'tables'/f'{name}.csv')

def n(v):
    return f'{int(v):,}'

def pct(a, b, digits=1):
    return f'{100*a/b:.{digits}f}%'

def setup():
    (ROOT/'plots').mkdir(exist_ok=True)
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,
        'axes.spines.top':False,'axes.spines.right':False,
        'axes.titleweight':'bold','axes.titlesize':11,
        'axes.labelcolor':'#34434D','text.color':'#203440',
        'xtick.color':'#34434D','ytick.color':'#34434D',
        'figure.facecolor':'white','axes.facecolor':'white',
        'savefig.facecolor':'white','axes.axisbelow':True})

def header(fig, title, subtitle):
    fig.text(.04,.965,title,fontsize=18,weight='bold',va='top')
    fig.text(.04,.90,subtitle,fontsize=10.5,va='top',color='#4D606D')

def footer(fig, text):
    fig.text(.04,.025,text,fontsize=9,va='bottom',linespacing=1.5,color='#4D606D')

def save(fig, name):
    fig.savefig(ROOT/'plots'/f'{name}.png',dpi=180,bbox_inches='tight')
    plt.close(fig)

def grid(ax, axis='y'):
    ax.grid(axis=axis,alpha=.20)

def ratebars(ax, labels, rates, counts=None, colors=None, digits=2):
    bars=ax.bar(np.arange(len(labels)), rates, color=colors or COLORS[:len(labels)],width=.62)
    ax.set_xticks(np.arange(len(labels)),labels)
    top=max(rates)*1.35 if max(rates)>0 else 1
    ax.set_ylim(0,top)
    ax.yaxis.set_major_formatter(PercentFormatter(100))
    grid(ax)
    for i,(bar,val) in enumerate(zip(bars,rates)):
        label=f'{val:.{digits}f}%'
        if counts is not None:
            label+='\n'+counts[i]
        ax.text(bar.get_x()+bar.get_width()/2,val+top*.025,label,ha='center',va='bottom',fontsize=9)

def build_report():
    setup()
    q=json.loads((ROOT/'tables'/'quality.json').read_text())
    f=read('funnel'); fs=f.iloc[0]; fp=f.iloc[1]
    pq=read('purchase_path_quality'); ps=pq.iloc[0]; pp=pq.iloc[1]
    metadata=read('metadata_coverage').set_index('product_action')
    sa=read('search_association').set_index('cohort')
    yes=sa.loc['Recorded search']; no=sa.loc['No recorded search']
    sc=read('search_click_association').set_index('has_click')
    sl=read('search_lists')
    qi=read('query_intensity').set_index('query_group').loc[['1','2','3–5','6+']]
    so=read('search_overlap').set_index('browsing_observed')
    search_n=int(so.search_sessions.sum()); query_n=q['search_rows']
    clicked=int(sl.loc[sl.has_click,'queries'].sum())
    blank_results=int(sl.loc[~sl.results_present,'queries'].sum())
    clicked_results=int(sl.loc[sl.results_present & sl.has_click,'queries'].sum())
    price=read('price'); known=price[price.price_bucket.notna()].copy()
    price_n=int(known.viewed_pairs.sum())
    low=known.iloc[0]; high=known.iloc[-1]
    pb=read('price_bands').set_index('price_band')
    std=read('price_standardized').set_index('price_band')
    std_n=int(std.viewed_pairs.sum()); cats=int(std.categories.iloc[0])
    pop=read('popularity')
    pop['group']=pop.popularity.replace({'Top 1%':'Historical top 10%','Next 9%':'Historical top 10%',
        'Next 40%':'Next 40%','Bottom 50%':'Bottom 50%','Unseen in first half':'Previously unseen'})
    pop=pop.groupby('group')[['viewed_pairs','added_pairs','bought_pairs','high_price_pairs']].sum().loc[
        ['Historical top 10%','Next 40%','Bottom 50%','Previously unseen']]
    top=pop.iloc[0]; bottom=pop.iloc[2]
    pop_n=int(pop.viewed_pairs.sum()); pop_b=int(pop.bought_pairs.sum())
    pop.to_csv(ROOT/'tables'/'popularity_plot_groups.csv')

    # 1. Session and same-SKU paths, counting each unit once at each stage.
    fig,axes=plt.subplots(1,2,figsize=(13,6.4))
    fig.subplots_adjust(left=.14,right=.97,top=.78,bottom=.27,wspace=.40)
    header(fig,'Product views rarely progress to a recorded cart add',
           'Nested, timestamp-ordered paths within a session; an add and purchase may occur on different products in the left panel.')
    for ax,values,labels,den,title in [
        (axes[0],[fs.total,fs.viewed,fs.added,fs.bought],['Browsing session','Product detail','Later add','Later purchase'],fs.total,'Any-product session path'),
        (axes[1],[fp.viewed,fp.added,fp.bought],['Product detail','Same-SKU later add','Same-SKU later purchase'],fp.viewed,'Same-product session path')]:
        rates=np.array(values)/den*100
        ax.barh(np.arange(len(values)),rates,color=[GREY,BLUE,TEAL,ORANGE][-len(values):],height=.62)
        ax.invert_yaxis();ax.set_yticks(np.arange(len(values)),labels);ax.set_xlim(0,135)
        ax.set_xticks([0,25,50,75,100]);ax.xaxis.set_major_formatter(PercentFormatter(100))
        ax.set_xlabel('Share of first stage');ax.set_title(title,pad=15);grid(ax,'x')
        for i,(v,r) in enumerate(zip(values,rates)):
            ax.text(r+2,i,f'{n(v)}  ({r:.2f}%)',va='center',fontsize=9)
    footer(fig,
        f'Session step rates: detail → add {pct(fs.added,fs.viewed)}; add → purchase {pct(fs.bought,fs.added)}. Same-SKU step rates: {pct(fp.added,fp.viewed,2)} and {pct(fp.bought,fp.added)}.\n'
        f'Any purchase, irrespective of prior stages: {n(fs.any_buy)}/{n(fs.total)} sessions ({pct(fs.any_buy,fs.total,2)}). Raw rows {n(q["browsing_rows"])}; {n(q["browsing_duplicates"])} exact duplicates removed.\n'
        f'Observed shifted UTC dates: 15 Jan–15 Apr 2019 ({q["observed_calendar_days"]} calendar dates; boundary dates partial). Only detail actions count as product views; pageviews are not added.\n'
        'Timestamp ties are eligible; requiring strictly later stages gives the same session counts. Sessions are not unique shoppers, and purchase events are not order counts.')
    save(fig,'funnel')

    # 2. Tracking incompleteness that materially changes funnel interpretation.
    fig,axes=plt.subplots(1,2,figsize=(13,6.4))
    fig.subplots_adjust(left=.08,right=.97,top=.77,bottom=.23,wspace=.50)
    header(fig,'Missing prior steps and product attributes limit attribution',
           'All recorded purchases are retained; a missing stage is not evidence that the shopper skipped that action.')
    x=np.arange(3); w=.34
    for j,(row,color,label) in enumerate([(ps,BLUE,'Purchasing sessions'),(pp,TEAL,'Purchased session-SKU pairs')]):
        vals=[row.no_add,row.no_detail,row.no_full_path]; rates=np.array(vals)/row.buyers*100
        bars=axes[0].bar(x+(j-.5)*w,rates,width=w,color=color,label=label)
        for bar,value,rate in zip(bars,vals,rates):
            axes[0].text(bar.get_x()+w/2,rate+.7,f'{rate:.1f}%\n{n(value)}',ha='center',fontsize=8.5)
    axes[0].set_xticks(x,['No add\nanywhere','No detail\nanywhere','No full\nordered path'])
    axes[0].set_ylim(0,48);axes[0].yaxis.set_major_formatter(PercentFormatter(100));grid(axes[0])
    axes[0].set_title('Purchases without observed prior steps');axes[0].legend(frameon=False,fontsize=8.5,loc='upper left')
    vals=[q['catalog_missing_price']]+[int(metadata.loc[a,'missing_price']) for a in ['detail','add','purchase','remove']]
    dens=[q['catalog_skus']]+[int(metadata.loc[a,'events']) for a in ['detail','add','purchase','remove']]
    labels=['Catalog SKUs','Detail events','Add events','Purchase events','Remove events']
    rates=np.array(vals)/dens*100
    axes[1].barh(np.arange(5),rates,color=[GREY,BLUE,BLUE,ORANGE,RED]);axes[1].invert_yaxis()
    axes[1].set_yticks(np.arange(5),labels);axes[1].set_xlim(0,137);axes[1].set_xticks([0,25,50,75,100])
    axes[1].xaxis.set_major_formatter(PercentFormatter(100));grid(axes[1],'x');axes[1].set_title('Missing price bucket')
    for i,(v,d,r) in enumerate(zip(vals,dens,rates)):
        axes[1].text(r+2,i,f'{r:.3f}%\n{n(v)}/{n(d)}',va='center',fontsize=8.5)
    footer(fig,
        f'Left denominators: {n(ps.buyers)} purchasing sessions and {n(pp.buyers)} purchased session-SKU pairs; missing-stage categories overlap.\n'
        f'All product-event SKUs join the catalog (0 unmatched), but attributes can be absent. {n(q["sessions_with_gap_over_30min"])} sessions have a browsing-event gap >30 minutes; supplied session IDs are retained.\n'
        'No checkout/payment events, order IDs, quantities, or shopper IDs are supplied. Cart removals can repeat; their raw count is not an abandoned-cart count.')
    save(fig,'tracking_quality')

    # 3. Search adoption, query intensity and response logging.
    fig,axes=plt.subplots(1,3,figsize=(14,6.8))
    fig.subplots_adjust(left=.07,right=.98,top=.76,bottom=.30,wspace=.44)
    header(fig,'Search is usually a one-query visit; blank lists need auditing',
           f'{n(search_n)} search sessions / {n(q["union_sessions"])} sessions in either file = {pct(search_n,q["union_sessions"])} adoption; {n(query_n)} queries = {query_n/search_n:.2f} per search session.')
    response_labels=['Results +\nrecorded click','Results +\nno click list','Blank result\nlist']
    response_counts=[clicked_results,int(sl.loc[sl.results_present & ~sl.has_click,'queries'].sum()),blank_results]
    ratebars(axes[0],response_labels,np.array(response_counts)/query_n*100,[n(v) for v in response_counts],digits=1)
    axes[0].set_title('Query-record coverage');axes[0].set_ylabel('Share of all queries')
    ratebars(axes[1],qi.index.tolist(),qi.sessions/search_n*100,[n(v) for v in qi.sessions],digits=1)
    axes[1].set_title('Queries per search session');axes[1].set_xlabel('Number of queries');axes[1].set_ylabel('Share of search sessions')
    overlap=[int(so.loc[True,'search_sessions']),int(so.loc[False,'search_sessions'])]
    ratebars(axes[2],['Browsing\nobserved','Search\nonly'],np.array(overlap)/search_n*100,[n(v) for v in overlap],digits=1)
    axes[2].set_title('Search-to-browsing join');axes[2].set_ylabel('Share of search sessions')
    footer(fig,
        f'Recorded clicks: {n(clicked)}/{n(query_n)} query records ({pct(clicked,query_n)}), including 23 with a blank result list. No explicit empty [] result or click lists occur.\n'
        f'Among {n(clicked_results)} queries with both lists, {n(q["queries_click_outside_results"])} ({pct(q["queries_click_outside_results"],clicked_results)}) contain a clicked SKU outside the result list.\n'
        f'Click lists contain {n(q["click_entries"])} entries but only {n(q["unique_query_sku_clicks"])} unique query-SKU combinations ({n(q["search_duplicate_click_entries"])} repeated entries). Query-level click presence avoids repeat inflation.\n'
        'Blank result lists can mean no results or incomplete logging; blank click lists mean no recorded clicks. Neither establishes a verified search failure.')
    save(fig,'search_usage')

    # 4. Descriptive association with denominators and temporal sensitivity.
    sw=read('search_weekly');sw['rate']=sw.buyers/sw.sessions*100
    weeks=sw.pivot(index='week_start',columns='searched',values='rate').iloc[1:-1]
    ratios=weeks[True]/weeks[False]
    fig,axes=plt.subplots(1,3,figsize=(14,6.3))
    fig.subplots_adjust(left=.06,right=.98,top=.76,bottom=.26,wspace=.40)
    header(fig,'Recorded search is associated with higher session purchase rates',
           'Comparison restricted to sessions with browsing records; search-only sessions have unknown purchase outcomes.')
    ratebars(axes[0],['No recorded\nsearch','Recorded\nsearch'],[no.buyers/no.sessions*100,yes.buyers/yes.sessions*100],
             [f'{n(no.buyers)}/{n(no.sessions)}',f'{n(yes.buyers)}/{n(yes.sessions)}'])
    axes[0].set_title('Any recorded purchase');axes[0].set_ylabel('Purchasing sessions / cohort sessions')
    ratebars(axes[1],['No recorded\nclick','≥1 recorded\nclick'],[sc.loc[False,'buyers']/sc.loc[False,'sessions']*100,sc.loc[True,'buyers']/sc.loc[True,'sessions']*100],
             [f'{n(sc.loc[False,"buyers"])}/{n(sc.loc[False,"sessions"])}',f'{n(sc.loc[True,"buyers"])}/{n(sc.loc[True,"sessions"])}'])
    axes[1].set_title('Within recorded-search sessions')
    for searched,label,color in [(True,'Recorded search',TEAL),(False,'No recorded search',BLUE)]:
        axes[2].plot(range(2,14),weeks[searched],marker='o',ms=4,label=label,color=color)
    axes[2].set_ylim(0,5);axes[2].set_xticks([2,4,6,8,10,12,13]);axes[2].yaxis.set_major_formatter(PercentFormatter(100));grid(axes[2])
    axes[2].set_xlabel('Observed week (complete weeks only)');axes[2].set_title('Association persists across 12 weeks');axes[2].legend(frameon=False,fontsize=8.5)
    footer(fig,
        f'Search occurs in {n(yes.sessions)}/{n(fs.total)} browsing sessions ({pct(yes.sessions,fs.total,2)}) and {n(yes.buyers)}/{n(fs.any_buy)} buying sessions ({pct(yes.buyers,fs.any_buy)}).\n'
        f'First purchase is at/after first search in {n(yes.first_buy_after_search)} sessions ({pct(yes.first_buy_after_search,yes.sessions,2)} of search sessions); {n(yes.first_buy_before_search)} search buyers purchased before searching.\n'
        f'Crude purchase-rate ratio: {(yes.buyers/yes.sessions)/(no.buyers/no.sessions):.2f}×; complete-week ratios: {ratios.min():.2f}–{ratios.max():.2f}×. Full weeks are shifted UTC Monday–Sunday; partial boundary weeks omitted.\n'
        'Intent, traffic source, repeat shoppers and session opportunity are uncontrolled. Click timestamps are unavailable. These are associations, not search or click effects.')
    save(fig,'search_purchase')

    # 5. Same-SKU exposure denominators, not purchase-event share by price.
    fig,axes=plt.subplots(1,3,figsize=(14,6.3))
    fig.subplots_adjust(left=.065,right=.98,top=.76,bottom=.25,wspace=.34)
    header(fig,'Higher price buckets attract most views but convert less often',
           'Each denominator is a distinct session-SKU pair with a detail view; outcomes must occur at/after that view for the same SKU.')
    xs=known.price_bucket.astype(int)
    axes[0].bar(xs,known.viewed_pairs/1000,color=BLUE)
    axes[0].set_title('Viewed session-SKU pairs');axes[0].set_ylabel('Thousands of viewed pairs');grid(axes[0])
    for x,v in zip(xs,known.viewed_pairs):axes[0].text(x,v/1000+3,f'{v/1000:.1f}',ha='center',fontsize=8)
    axes[0].set_ylim(0,210)
    for ax,col,title,color in [(axes[1],'added_pairs','Later add / viewed pairs',TEAL),(axes[2],'bought_pairs','Later purchase / viewed pairs',ORANGE)]:
        vals=known[col]/known.viewed_pairs*100
        ax.plot(xs,vals,marker='o',color=color);ax.set_ylim(0,vals.max()*1.2)
        ax.yaxis.set_major_formatter(PercentFormatter(100));ax.set_title(title);grid(ax)
        for x,y in zip(xs,vals):ax.annotate(f'{y:.2f}',(x,y),xytext=(0,8),textcoords='offset points',ha='center',fontsize=8)
    for ax in axes:ax.set_xticks(range(1,11));ax.set_xlabel('Price bucket (1 cheapest; 10 highest)')
    footer(fig,
        f'Priced denominator: {n(price_n)} viewed pairs; {n(price.loc[price.price_bucket.isna(),"viewed_pairs"].sum())} unknown-price pairs excluded. Buckets 1–3: {n(pb.loc["1–3","n"])} views; 8–10: {n(pb.loc["8–10","n"])}.\n'
        f'Bucket 1: {n(low.added_pairs)} adds and {n(low.bought_pairs)} purchases / {n(low.viewed_pairs)} views. Bucket 10: {n(high.added_pairs)} adds and {n(high.bought_pairs)} purchases / {n(high.viewed_pairs)} views.\n'
        f'These are viewed-product outcomes; {n(pp.no_detail)}/{n(pp.buyers)} purchased pairs lack any detail view. Also {n(metadata.loc["purchase","missing_price"])}/{n(metadata.loc["purchase","events"])} purchase events lack price.\n'
        'Purchase after view does not require a recorded add. Ordinal price buckets are not currency amounts; this is neither price elasticity nor a revenue analysis.')
    save(fig,'price')

    # 6. Category standardization, common support explicit.
    fig,axes=plt.subplots(1,2,figsize=(12.5,5.9))
    fig.subplots_adjust(left=.08,right=.96,top=.76,bottom=.24,wspace=.30)
    header(fig,'The price gradient persists with a common category mix',
           f'Sensitivity check: {cats} full category-hierarchy hashes with ≥100 viewed pairs in each price band; common category weights across bands.')
    for ax,count_col,std_col,title in [(axes[0],'adds','standardized_add_rate','Later add / viewed pairs'),(axes[1],'buys','standardized_buy_rate','Later purchase / viewed pairs')]:
        crude=pb[count_col]/pb.n*100; adjusted=std[std_col]*100
        ax.plot(range(3),crude,marker='o',color=GREY,label='Crude: all priced views')
        ax.plot(range(3),adjusted,marker='o',color=TEAL,label='Common category mix')
        for i,v in enumerate(crude):
            offset=12 if v>=adjusted.iloc[i] else -18
            ax.annotate(f'{v:.2f}%',(i,v),xytext=(0,offset),textcoords='offset points',ha='center',color='#5F6F79',fontsize=9)
        for i,v in enumerate(adjusted):
            offset=12 if v>crude.iloc[i] else -18
            ax.annotate(f'{v:.2f}%',(i,v),xytext=(0,offset),textcoords='offset points',ha='center',color=TEAL,fontsize=9)
        ax.set_xticks(range(3),pb.index);ax.set_xlabel('Price bucket band');ax.set_xlim(-.25,2.25);ax.set_ylim(0,max(crude.max(),adjusted.max())*1.2)
        ax.yaxis.set_major_formatter(PercentFormatter(100));grid(ax);ax.set_title(title);ax.legend(frameon=False,fontsize=9,loc='upper right')
    footer(fig,
        f'Common-support sample: {n(std_n)}/{n(price_n)} priced viewed pairs ({pct(std_n,price_n)}); band denominators {n(std.loc["1–3","viewed_pairs"])}, {n(std.loc["4–7","viewed_pairs"])}, {n(std.loc["8–10","viewed_pairs"])}.\n'
        'For each band, category-specific rates are weighted by each category’s share of all common-support views, pooled across the three bands.\n'
        'Crude and standardized lines also differ in sample coverage. Residual differences in products, shoppers, stock and merchandising remain; this is not a pricing experiment.')
    save(fig,'price_categories')

    # 7. Predictive ranking avoids defining popularity using the outcome period.
    fig,axes=plt.subplots(2,2,figsize=(13,9))
    fig.subplots_adjust(left=.07,right=.97,top=.83,bottom=.18,wspace=.26,hspace=.48)
    header(fig,'Historical popularity predicts reach, not higher conversion',
           'Rank SKUs by first-period distinct viewing sessions; measure later-period outcomes using fixed ranks. No purchase counts enter the ranking.')
    labels=['Historical\ntop 10%','Next 40%','Bottom 50%','Previously\nunseen']; x=np.arange(4)
    ax=axes[0,0]
    for offset,vals,label,color in [(-.18,pop.viewed_pairs/pop_n*100,'Share of later views',BLUE),(.18,pop.bought_pairs/pop_b*100,'Share of later viewed-pair purchases',TEAL)]:
        ax.bar(x+offset,vals,width=.35,color=color,label=label)
        for xx,v in zip(x+offset,vals):ax.text(xx,v+.8,f'{v:.1f}%',ha='center',fontsize=8)
    ax.set_xticks(x,labels);ax.set_ylim(0,62);ax.yaxis.set_major_formatter(PercentFormatter(100));grid(ax)
    ax.set_title('Concentration in later-period outcomes');ax.legend(frameon=False,fontsize=8,loc='upper right')
    ratebars(axes[0,1],labels,pop.added_pairs/pop.viewed_pairs*100,[f'{n(a)}/{n(v)}' for a,v in zip(pop.added_pairs,pop.viewed_pairs)],digits=2)
    axes[0,1].set_title('Later add / viewed pairs')
    ratebars(axes[1,0],labels,pop.bought_pairs/pop.viewed_pairs*100,[f'{n(b)}/{n(v)}' for b,v in zip(pop.bought_pairs,pop.viewed_pairs)],digits=2)
    axes[1,0].set_title('Later purchase / viewed pairs')
    ratebars(axes[1,1],labels,pop.high_price_pairs/pop.viewed_pairs*100,[n(v) for v in pop.high_price_pairs],digits=1)
    axes[1,1].set_title('Price mix: views in buckets 8–10')
    footer(fig,
        f'Rank period: shifted 15 Jan–28 Feb 2019; evaluation: sessions starting 1 Mar–15 Apr. {q["ranking_boundary_sessions_excluded"]} sessions crossing the split excluded from ranks.\n'
        f'{n(q["ranking_skus"])} historically viewed SKUs; top 10% = 2,033 SKUs. Later period: {n(pop_n)} viewed pairs and {n(pop_b)} subsequent same-SKU purchased pairs.\n'
        'Rank ties are broken deterministically by SKU hash; percentile groups are based on SKU counts. Previously unseen products have no first-period detail view.\n'
        'Conversion is conditional on a later detail view. Exposure, price and product mix differ across groups; this does not identify the effect of promoting a product.')
    save(fig,'popularity')

    # 8. Repeat the key evidence in Summary so every bullet has an adjacent plot.
    fig,axes=plt.subplots(2,2,figsize=(12.5,8.6))
    fig.subplots_adjust(left=.08,right=.96,top=.82,bottom=.18,hspace=.60,wspace=.35)
    header(fig,'Planning priorities supported by observed behaviour',
           'Descriptive evidence for experiments and measurement improvements; the charts do not estimate causal lift.')
    ratebars(axes[0,0],['View → add','Add → purchase'],[fs.added/fs.viewed*100,fs.bought/fs.added*100],
             [f'{n(fs.added)}/{n(fs.viewed)}',f'{n(fs.bought)}/{n(fs.added)}'],digits=1)
    axes[0,0].set_title('1. Improve progression through the funnel')
    ratebars(axes[0,1],['No recorded search','Recorded search'],[no.buyers/no.sessions*100,yes.buyers/yes.sessions*100],
             [f'{n(no.buyers)}/{n(no.sessions)}',f'{n(yes.buyers)}/{n(yes.sessions)}'])
    axes[0,1].set_title('2. Test search improvements: purchase rate')
    ratebars(axes[1,0],['Price buckets 1–3','Price buckets 8–10'],[std.loc['1–3','standardized_buy_rate']*100,std.loc['8–10','standardized_buy_rate']*100],digits=2)
    axes[1,0].set_title('3. Explore affordable-product discovery\nPurchase rate at a common category mix')
    ratebars(axes[1,1],['Historical top 10%','Bottom 50%'],[top.bought_pairs/top.viewed_pairs*100,bottom.bought_pairs/bottom.viewed_pairs*100],
             [f'{n(top.bought_pairs)}/{n(top.viewed_pairs)}',f'{n(bottom.bought_pairs)}/{n(bottom.viewed_pairs)}'])
    axes[1,1].set_title('4. Test discovery beyond best-viewed products\nLater-period same-SKU purchase rate')
    footer(fig,
        f'Funnel caveat: {n(ps.no_full_path)}/{n(ps.buyers)} purchase sessions ({pct(ps.no_full_path,ps.buyers)}) lack a complete recorded path. Search: {n(yes.first_buy_after_search)}/{n(yes.sessions)} ({pct(yes.first_buy_after_search,yes.sessions,2)}) first purchase at/after search.\n'
        f'Price standardization covers {cats} categories and {n(std_n)} viewed pairs ({pct(std_n,price_n)} of priced views).\n'
        f'Historical top 10% captures {pct(top.viewed_pairs,pop_n)} of later views; high-price view shares: top 10% {pct(top.high_price_pairs,top.viewed_pairs)}, bottom 50% {pct(bottom.high_price_pairs,bottom.viewed_pairs)}.\n'
        'Reproduce offline: python analyze.py. Source files: data/*.csv; calculation tables: tables/; plotting/report code: make_report.py. All rates are descriptive.')
    save(fig,'summary')

    # Numeric narrative uses the same tables as the figures.
    report=f'''# EDA report

## Aim 1: Funnel

![Ordered session and same-product funnels](plots/funnel.png)

- Of **{n(fs.total)} browsing sessions**, {n(fs.viewed)} ({pct(fs.viewed,fs.total)}) contain a product detail and {n(fs.any_buy)} ({pct(fs.any_buy,fs.total,2)}) contain a purchase. Counts describe sessions, not unique shoppers or orders. The window spans {q['observed_calendar_days']} shifted UTC calendar dates, with partial boundary dates; it cannot establish real-world seasonality.
- The largest observed drop is **detail → add**: only {n(fs.added)}/{n(fs.viewed)} ({pct(fs.added,fs.viewed)}) sessions have a later add, leaving {n(fs.viewed-fs.added)} ({pct(fs.viewed-fs.added,fs.viewed)}) without that next recorded step. Of those progressing to an add, {n(fs.bought)} ({pct(fs.bought,fs.added)}) subsequently purchase; {n(fs.added-fs.bought)} ({pct(fs.added-fs.bought,fs.added)}) do not record a later purchase in the session. Product-to-cart progression is the largest opportunity to investigate, but these are observed gaps, not verified abandonment.
- Requiring the **same SKU** gives {n(fp.added)}/{n(fp.viewed)} ({pct(fp.added,fp.viewed,2)}) viewed session-product pairs progressing to add, then {n(fp.bought)}/{n(fp.added)} ({pct(fp.bought,fp.added)}) to purchase. The session funnel permits different products across stages. Only detail actions define product views; {q['browsing_duplicates']} exact duplicate rows are removed, and strictly later timestamps produce the same session funnel.

![Missing funnel steps and catalog price coverage](plots/tracking_quality.png)

- **{n(ps.no_full_path)}/{n(ps.buyers)} purchasing sessions ({pct(ps.no_full_path,ps.buyers)}) lack a complete recorded detail → add → purchase path**. {n(ps.no_add)} ({pct(ps.no_add,ps.buyers)}) have no add anywhere and {n(ps.no_detail)} ({pct(ps.no_detail,ps.buyers)}) have no detail; these groups overlap. Same-product gaps are larger: {n(pp.no_detail)}/{n(pp.buyers)} purchased pairs ({pct(pp.no_detail,pp.buyers)}) have no detail. Earlier-session carts and incomplete tracking are possible explanations; checkout/payment losses cannot be isolated with these fields.
- Catalog joins have **0 unmatched product-event SKUs**, but prices are absent for {n(q['catalog_missing_price'])}/{n(q['catalog_skus'])} catalog SKUs ({pct(q['catalog_missing_price'],q['catalog_skus'])}), including {n(metadata.loc['purchase','missing_price'])}/{n(metadata.loc['purchase','events'])} purchase events ({pct(metadata.loc['purchase','missing_price'],metadata.loc['purchase','events'])}). Missing price affects only {pct(metadata.loc['detail','missing_price'],metadata.loc['detail','events'],3)} of detail events but {pct(metadata.loc['remove','missing_price'],metadata.loc['remove','events'],2)} of removes. Price results therefore describe observed viewed products; raw remove counts cannot reliably measure cart abandonment by price.

## Aim 2: Search

![Search adoption, query intensity, and logging coverage](plots/search_usage.png)

- Search appears in **{n(search_n)}/{n(q['union_sessions'])} sessions observed in either file ({pct(search_n,q['union_sessions'])})**. Its {n(query_n)} queries average {query_n/search_n:.2f} per search session; {n(qi.loc['1','sessions'])} ({pct(qi.loc['1','sessions'],search_n)}) search sessions issue only 1 query.
- **{n(clicked)}/{n(query_n)} query records ({pct(clicked,query_n)}) contain a clicked SKU**. Result lists are blank for {n(blank_results)} queries ({pct(blank_results,query_n)}), while 0 explicit empty lists occur. Blank does not distinguish zero results from missing tracking, so this is a recorded-click rate, and no defensible zero-results rate can be calculated.
- **{n(so.loc[False,'search_sessions'])}/{n(search_n)} search sessions ({pct(so.loc[False,'search_sessions'],search_n)}) have no browsing records**. Purchase comparisons below use the {n(so.loc[True,'search_sessions'])} matched search sessions; search-only outcomes remain unknown, rather than being coded as non-purchases.
- List consistency limits ranking diagnostics: {n(q['queries_click_outside_results'])}/{n(clicked_results)} queries with both lists ({pct(q['queries_click_outside_results'],clicked_results)}) contain a click outside the returned list. There are also {n(q['search_duplicate_click_entries'])} repeated clicked-SKU entries among {n(q['click_entries'])} entries. Using query-level click presence avoids repeat inflation; attributing clicks to result positions would need better logging.

![Purchase association with search and recorded clicks](plots/search_purchase.png)

- **Recorded-search sessions purchase at {pct(yes.buyers,yes.sessions,2)} ({n(yes.buyers)}/{n(yes.sessions)}), versus {pct(no.buyers,no.sessions,2)} ({n(no.buyers)}/{n(no.sessions)}) without recorded search: {(yes.buyers/yes.sessions)/(no.buyers/no.sessions):.2f}× the rate.** Search accounts for {pct(yes.sessions,fs.total,2)} of browsing sessions but {pct(yes.buyers,fs.any_buy)} of purchasing sessions. The association persists across all 12 complete weeks, with weekly rate ratios {ratios.min():.2f}–{ratios.max():.2f}×.
- Temporal ordering weakens a simple attribution claim: {n(yes.first_buy_before_search)}/{n(yes.buyers)} search buyers ({pct(yes.first_buy_before_search,yes.buyers)}) first purchase **before** their first search. Restricting the outcome to first purchase at/after first search leaves {n(yes.first_buy_after_search)}/{n(yes.sessions)} sessions ({pct(yes.first_buy_after_search,yes.sessions,2)}). Higher purchase intent and more opportunity to search remain alternative explanations.
- Within matched search sessions, those with recorded clicks purchase at {pct(sc.loc[True,'buyers'],sc.loc[True,'sessions'],2)} ({n(sc.loc[True,'buyers'])}/{n(sc.loc[True,'sessions'])}), versus {pct(sc.loc[False,'buyers'],sc.loc[False,'sessions'],2)} ({n(sc.loc[False,'buyers'])}/{n(sc.loc[False,'sessions'])}) without recorded clicks. This supports testing search usability and relevance; it does not show that clicking causes purchase, particularly without click timestamps.

## Aim 3: Products and price

![Viewed-product exposure and conversion by price bucket](plots/price.png)

- **Price buckets 8–10 receive {n(pb.loc['8–10','n'])}/{n(price_n)} priced viewed pairs ({pct(pb.loc['8–10','n'],price_n)})**, versus {n(pb.loc['1–3','n'])} ({pct(pb.loc['1–3','n'],price_n)}) in buckets 1–3. Rates use distinct session-SKU detail views, so repeated pageviews do not inflate exposure; 98 viewed pairs with unknown price are excluded.
- Lower price is associated with higher conversion: bucket 1 has **{pct(low.added_pairs,low.viewed_pairs,2)} add** ({n(low.added_pairs)}/{n(low.viewed_pairs)}) and **{pct(low.bought_pairs,low.viewed_pairs,2)} purchase** ({n(low.bought_pairs)}/{n(low.viewed_pairs)}) rates; bucket 10 has **{pct(high.added_pairs,high.viewed_pairs,2)} add** ({n(high.added_pairs)}/{n(high.viewed_pairs)}) and **{pct(high.bought_pairs,high.viewed_pairs,2)} purchase** ({n(high.bought_pairs)}/{n(high.viewed_pairs)}) rates. Outcomes require the same SKU at/after the view; purchase does not require an observed add. Buckets are ordinal, so this does not estimate revenue or price elasticity.
- Generalization is limited: {n(pp.no_detail)}/{n(pp.buyers)} purchased session-SKU pairs ({pct(pp.no_detail,pp.buyers)}) have no observed detail, and {n(metadata.loc['purchase','missing_price'])}/{n(metadata.loc['purchase','events'])} purchase events ({pct(metadata.loc['purchase','missing_price'],metadata.loc['purchase','events'])}) lack price. The curves describe conversion of tracked views, not the price distribution of all purchases.

![Price conversion standardized to a common category mix](plots/price_categories.png)

- The relationship persists in **{cats} comparable category hierarchies**, covering {n(std_n)}/{n(price_n)} priced viewed pairs ({pct(std_n,price_n)}). Reweighting each price band to the same category mix gives add rates of **{std.loc['1–3','standardized_add_rate']*100:.2f}%** in buckets 1–3 versus **{std.loc['8–10','standardized_add_rate']*100:.2f}%** in 8–10, and purchase rates of **{std.loc['1–3','standardized_buy_rate']*100:.2f}% versus {std.loc['8–10','standardized_buy_rate']*100:.2f}%**. Each included category has at least 100 viewed pairs in each of the 3 bands.
- The crude all-priced purchase rates are {pct(pb.loc['1–3','buys'],pb.loc['1–3','n'],2)} versus {pct(pb.loc['8–10','buys'],pb.loc['8–10','n'],2)}. The standardized comparison covers only {pct(std_n,price_n)} of views and retains differences in shoppers, products and availability; it supports testing affordable-product discovery, not concluding that reducing prices would increase conversion.

![Later outcomes by popularity measured in the earlier period](plots/popularity.png)

- Ranking {n(q['ranking_skus'])} SKUs by distinct viewing sessions before 1 March and evaluating sessions from 1 March onward, the **historical top 10% of SKUs (2,033 products)** receive {n(top.viewed_pairs)}/{n(pop_n)} later viewed pairs ({pct(top.viewed_pairs,pop_n)}) and {n(top.bought_pairs)}/{n(pop_b)} viewed-pair purchases ({pct(top.bought_pairs,pop_b)}). Popularity is fixed before evaluation; 12 sessions crossing the split are excluded from ranking, and dates are shifted.
- Popularity is **not associated with higher per-view conversion** in this comparison: the top 10% has {pct(top.added_pairs,top.viewed_pairs,2)} add and {pct(top.bought_pairs,top.viewed_pairs,2)} purchase rates ({n(top.bought_pairs)}/{n(top.viewed_pairs)} purchases), versus {pct(bottom.added_pairs,bottom.viewed_pairs,2)} and {pct(bottom.bought_pairs,bottom.viewed_pairs,2)} for the historical bottom 50% ({n(bottom.bought_pairs)}/{n(bottom.viewed_pairs)} purchases). Less-viewed products warrant discovery tests alongside popular products.
- Price mix is a plausible contributor: buckets 8–10 make up {pct(top.high_price_pairs,top.viewed_pairs)} of top-10% later views versus {pct(bottom.high_price_pairs,bottom.viewed_pairs)} for the bottom 50%. These groups have different exposure and product mixes; the {pct(bottom.bought_pairs,bottom.viewed_pairs,2)} bottom-half purchase rate is conditional on receiving a later view, not evidence that promoting every low-popularity SKU will work.

## Summary

![Business priorities and the numerical evidence behind them](plots/summary.png)

- **Prioritize product-to-cart experiments and repair funnel measurement:** only {pct(fs.added,fs.viewed)} of viewing sessions progress to add, then {pct(fs.bought,fs.added)} to purchase. However, {pct(ps.no_full_path,ps.buyers)} of purchasing sessions lack a complete recorded path, so validate tracking before sizing recoverable losses.
- **Test search usability and relevance:** recorded-search sessions purchase at {pct(yes.buyers,yes.sessions,2)} versus {pct(no.buyers,no.sessions,2)} without recorded search ({(yes.buyers/yes.sessions)/(no.buyers/no.sessions):.2f}×). First purchase at/after search occurs in {pct(yes.first_buy_after_search,yes.sessions,2)} of search sessions; higher intent could explain the association, so evaluate changes experimentally.
- **Test affordable-product discovery:** at a common category mix, purchase rates are {std.loc['1–3','standardized_buy_rate']*100:.2f}% in buckets 1–3 versus {std.loc['8–10','standardized_buy_rate']*100:.2f}% in 8–10. This comparison covers {cats} categories and {pct(std_n,price_n)} of priced views; it is not evidence for a blanket price cut.
- **Balance popularity with conversion in discovery tests:** the historical top 10% captures {pct(top.viewed_pairs,pop_n)} of later views but purchases at {pct(top.bought_pairs,top.viewed_pairs,2)} per view versus {pct(bottom.bought_pairs,bottom.viewed_pairs,2)} for the bottom 50%. Their high-price view shares differ ({pct(top.high_price_pairs,top.viewed_pairs)} versus {pct(bottom.high_price_pairs,bottom.viewed_pairs)}), so account for product and price mix when evaluating recommendations.
'''
    (ROOT/'report.md').write_text(report)
    print('Wrote report.md and 8 PNG plots.',flush=True)

if __name__=='__main__':
    build_report()
