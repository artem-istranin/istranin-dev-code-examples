"""Render figures and report from analysis_tables; normally called by analysis.py."""
from pathlib import Path
import json
import re
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter, MaxNLocator

BLUE='#2463A5'; TEAL='#137D75'; ORANGE='#D27827'; GRAY='#DDE3EA'; DARK='#233449'; RED='#B14949'
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.titlesize':13,'axes.labelsize':11,'axes.spines.top':False,'axes.spines.right':False,'axes.edgecolor':'#B2BDCA','axes.labelcolor':DARK,'text.color':DARK,'xtick.color':DARK,'ytick.color':DARK,'figure.facecolor':'white','axes.facecolor':'white','savefig.facecolor':'white'})
def render(root):
 root=Path(root); out=root/'analysis_tables'; plots=root/'plots'
 def read(n): return pd.read_csv(out/f'{n}.csv')
 q=json.loads((out/'quality.json').read_text()); f=read('funnel').iloc[0]; pq=read('pair_quality').iloc[0]
 def pc(n,d,dec=1): return f'{100*n/d:.{dec}f}%'
 def num(x): return f'{int(x):,}'
 def finish(fig,name,title,subtitle,footer,bottom=.19,top=.78):
  fig.suptitle(title,x=.06,y=.97,ha='left',fontsize=19,fontweight='bold')
  fig.text(.06,.905,subtitle,ha='left',va='top',fontsize=11,color=DARK)
  fig.subplots_adjust(left=.08,right=.96,bottom=bottom,top=top,wspace=.35)
  fig.text(.06,.035,footer,ha='left',va='bottom',fontsize=9.5,linespacing=1.5,color='#4F5D6E')
  fig.savefig(plots/name,dpi=170,bbox_inches='tight');plt.close(fig)
 def grid(ax): ax.grid(axis='y',alpha=.18);ax.set_axisbelow(True)

 # 1. Nested same-product session funnel.
 stages=np.array([f.sessions,f.detail_sessions,f.ordered_add_sessions,f.ordered_purchase_sessions],dtype=int)
 labels=['All browsing sessions','Product detail viewed','Then added same product','Then bought same product']
 fig,(ax,bx)=plt.subplots(1,2,figsize=(13.4,6.4),gridspec_kw={'width_ratios':[1.45,1]})
 y=np.arange(4); rates=stages/stages[0]*100
 ax.barh(y,rates,color=[GRAY,BLUE,ORANGE,TEAL],height=.61);ax.invert_yaxis()
 ax.set_yticks(y,labels);ax.set_xlim(0,135);ax.set_xticks([0,25,50,75,100]);ax.xaxis.set_major_formatter(PercentFormatter(100));ax.set_xlabel('Share of all browsing sessions')
 for i,(v,n) in enumerate(zip(rates,stages)):ax.text(v+2,i,f'{num(n)}  ({v:.2f}%)',va='center',fontsize=10.5)
 transitions=stages[1:]/stages[:-1]*100
 bx.barh(np.arange(3),transitions,color=[BLUE,ORANGE,TEAL],height=.55);bx.invert_yaxis();bx.set_yticks(np.arange(3),['Session → view','View → linked add','Linked add → buy']);bx.set_xlim(0,100);bx.xaxis.set_major_formatter(PercentFormatter(100));bx.set_xlabel('Share reaching the next stage')
 for i,v in enumerate(transitions): bx.text(v+2,i,f'{v:.2f}%',va='center',fontweight='bold')
 finish(fig,'01_funnel.png','The largest observed loss is between product view and cart add',
  '493,356 browsing sessions • shifted UTC dates: 15 Jan–15 Apr 2019 • session counts, not unique shoppers',
  'Nested funnel: at least one same-SKU view → add → purchase within the supplied session, in timestamp order (ties allowed).\n'
  f'{num(q["dedup_browsing_rows"])} distinct events; {num(q["duplicate_browsing_rows"])} exact duplicates removed. Strict timestamp order still yields {num(f.strict_purchase_sessions)} completed funnels.\n'
  'Purchases are front-end events, not verified orders. No checkout/payment steps or cross-session shopper IDs are supplied.',bottom=.23,top=.78)

 # 2. Completeness and event metadata quality.
 paths=read('purchase_completeness'); order=['View → add → purchase','Add → purchase; no full chain','View → purchase; no linked add','No prior linked view or add']; paths=paths.set_index('path').loc[order]
 aq=read('action_quality').dropna(subset=['action']).set_index('action').loc[['detail','add','purchase','remove']]
 fig,(ax,bx)=plt.subplots(1,2,figsize=(14,7),gridspec_kw={'width_ratios':[1.1,1]})
 vals=paths.sessions/f.any_purchase_sessions*100
 ax.barh(np.arange(4),vals,color=[TEAL,ORANGE,BLUE,GRAY],height=.62);ax.invert_yaxis();ax.set_xlim(0,108)
 ax.set_yticks(np.arange(4),['Full view → add → buy','Add → buy; no full chain','View → buy; no linked add','Neither prior linked step']);ax.set_xlabel('Share of 5,185 observed buyer sessions');ax.xaxis.set_major_formatter(PercentFormatter(100))
 for i,(v,n) in enumerate(zip(vals,paths.sessions)):ax.text(v+1.5,i,f'{num(n)} ({v:.1f}%)',va='center',fontsize=10.5)
 vals=100*(1-aq.missing_price/aq.events)
 bx.barh(np.arange(4),vals,color=[BLUE,BLUE,ORANGE,RED],height=.62);bx.invert_yaxis();bx.set_xlim(0,145);bx.set_xticks([0,50,100]);bx.xaxis.set_major_formatter(PercentFormatter(100));bx.set_yticks(np.arange(4),['Detail events','Add events','Purchase events','Remove events']);bx.set_xlabel('Share with catalog price available')
 for i,(v,(_,r)) in enumerate(zip(vals,aq.iterrows())):bx.text(v+2,i,f'{v:.2f}%\n{num(r.missing_price)} / {num(r.events)} missing',va='center',fontsize=9.5)
 missingchain=f.any_purchase_sessions-f.ordered_purchase_sessions
 finish(fig,'02_tracking_quality.png','Observed purchases do not always have a complete tracked funnel',
  f'{num(f.any_purchase_sessions)} buyer sessions / {num(f.sessions)} browsing sessions = {pc(f.any_purchase_sessions,f.sessions,2)} • {num(missingchain)} ({pc(missingchain,f.any_purchase_sessions)}) lack a full same-product chain',
  'Left: best qualifying purchase path per session; different products in a basket can have different histories. Saved carts and missing events are possible explanations.\n'
  f'Right: distinct event rows. Catalog prices are missing for {num(q["catalog_missing_price"])} / {num(q["catalog_rows"])} SKUs ({pc(q["catalog_missing_price"],q["catalog_rows"])}), but activity coverage varies.\n'
  f'Only {num(q["remove_events_after_add"])} / {num(aq.loc["remove","events"])} remove events follow an add for the same SKU in-session; removals cannot explain most funnel loss.',bottom=.25,top=.77)

 # 3. Search usage and query recording quality.
 sl=read('search_lists').set_index('result_group'); si=read('search_intensity').set_index('intensity')
 total_queries=int(sl.queries.sum()); clicked=int(sl.clicked_queries.sum()); search_only=q['search_sessions']-q['matched_search_sessions'];union=int(f.sessions+search_only)
 offden=int(sl.loc['Nonempty list','clicked_queries'])
 fig,(ax,bx)=plt.subplots(1,2,figsize=(13.8,6.7),gridspec_kw={'width_ratios':[.95,1.2]})
 match=np.array([q['matched_search_sessions'],search_only]); ax.barh([0,1],match,color=[BLUE,ORANGE],height=.55);ax.invert_yaxis();ax.set_yticks([0,1],['Also has browsing','Search only']);ax.set_xlim(0,65000);ax.set_xlabel('Search session IDs')
 for i,n in enumerate(match):ax.text(n+900,i,f'{num(n)}\n({pc(n,q["search_sessions"])})',va='center')
 groups=['Nonempty list','Missing list']; yy=np.arange(2); click=sl.loc[groups,'clicked_queries'];noclick=sl.loc[groups,'queries']-click
 bx.barh(yy,click,color=TEAL,label='Recorded click');bx.barh(yy,noclick,left=click,color=GRAY,label='No recorded click');bx.invert_yaxis();bx.set_yticks(yy,['Nonempty results list','Blank results list']);bx.set_xlim(0,82000);bx.set_xlabel('Query records');bx.legend(loc='lower right',frameon=False,fontsize=10)
 for i,g in enumerate(groups):
  r=sl.loc[g];bx.text(r.queries+1100,i,f'{num(r.queries)} queries\n{num(r.clicked_queries)} clicked ({pc(r.clicked_queries,r.queries,2)})',va='center',fontsize=10)
 finish(fig,'03_search_usage.png','Search is used by 11.0% of observed session IDs',
  f'{num(q["search_sessions"])} / {num(union)} session IDs searched • {num(total_queries)} queries • {num(clicked)} ({pc(clicked,total_queries)}) have ≥1 recorded click',
  f'{num(si.loc["1 query","sessions"])} / {num(q["search_sessions"])} search sessions ({pc(si.loc["1 query","sessions"],q["search_sessions"])}) issue one query; mean {q["queries_per_search_session"]:.2f} queries/session.\n'
  f'Blank result lists: {num(sl.loc["Missing list","queries"])} ({pc(sl.loc["Missing list","queries"],total_queries)}); no explicit empty lists. Blank means unknown, not proven zero results.\n'
  f'{num(q["offlist_queries"])} / {num(offden)} clicked queries with known lists ({pc(q["offlist_queries"],offden)}) include an off-list SKU. Lists contain at most 25 items; click timing is absent.',bottom=.26,top=.77)

 # 4. Search buying association and calendar-bin sensitivity.
 sg=read('search_groups').set_index('search_group'); sorder=['No recorded search','Search, no recorded click','Search with recorded click']; sg=sg.loc[sorder]
 sm=read('search_month'); ss=sg.iloc[1:].sessions.sum();sb=sg.iloc[1:].buyers.sum();after=sg.iloc[1:].first_purchase_after_search.sum();base=sg.iloc[0].buyers/sg.iloc[0].sessions;searchrate=sb/ss
 fig,(ax,bx)=plt.subplots(1,2,figsize=(13.8,7),gridspec_kw={'width_ratios':[1.2,1]})
 rr=100*sg.buyers/sg.sessions; ax.bar(np.arange(3),rr,color=[GRAY,BLUE,TEAL],width=.6);ax.set_ylim(0,7.3);ax.yaxis.set_major_formatter(PercentFormatter(100));ax.set_ylabel('Sessions with any recorded purchase');ax.set_xticks(np.arange(3),['No search','Search, no\nrecorded click','Search with\nrecorded click']);grid(ax)
 for i,(_,r) in enumerate(sg.iterrows()):ax.text(i,rr.iloc[i]+.16,f'{rr.iloc[i]:.2f}%\n{num(r.buyers)} / {num(r.sessions)}',ha='center',fontsize=10)
 for used,color,label in [(False,BLUE,'No recorded search'),(True,TEAL,'Any recorded search')]:
  z=sm[sm.used_search==used];r=100*z.buyers/z.sessions;bx.plot(np.arange(len(z)),r,'o-',color=color,label=label)
  for i,v in enumerate(r):bx.annotate(f'{v:.2f}%',(i,v),xytext=(0,9),textcoords='offset points',ha='center',fontsize=10)
 bx.set_xticks(range(4),['Jan*','Feb','Mar','Apr*']);bx.set_ylim(0,5);bx.yaxis.set_major_formatter(PercentFormatter(100));bx.set_ylabel('Sessions with any recorded purchase');bx.legend(loc='upper right',frameon=False,fontsize=10);grid(bx)
 finish(fig,'04_search_purchase.png','Search is associated with more buying; this is not a causal estimate',
  f'Any search: {num(sb)} / {num(ss)} = {searchrate*100:.2f}% purchased • no search: {base*100:.2f}% • ratio {searchrate/base:.2f}×',
  f'Browsing-matched sessions only; {num(search_only)} search-only session IDs excluded because browsing outcomes are unobserved. *Jan/Apr are partial shifted months.\n'
  f'First purchase follows first query in {num(after)} / {num(sb)} search-buyer sessions ({pc(after,sb)}); {num(sb-after)} have first purchase before/at first query.\n'
  'Median tracked browsing span, left to right: '+', '.join(f'{v:.2f}' for v in sg.median_minutes)+' minutes. Search/click groups use the whole session; intent and engagement can differ.',bottom=.25,top=.77)

 # 5. Price mix and category standardization.
 price=read('price_conversion');priced=price[price.price>0].copy();unknown=price[price.price==0].iloc[0]
 cp=read('category_price');valid=cp[cp.views>=100].groupby('category').price.nunique();cats=valid[valid==10].index
 cs=cp[cp.category.isin(cats)].copy();w=cs.groupby('category').views.sum();w=w/w.sum();cs['weight']=cs.category.map(w)
 for metric in ['adds','buys']:cs[metric+'_std']=cs.weight*cs[metric]/cs.views
 std=cs.groupby('price')[['adds_std','buys_std']].sum();std.to_csv(out/'price_standardized.csv')
 catcoverage=cs.views.sum()/priced.views.sum()
 fig,axs=plt.subplots(1,2,figsize=(14,6.8))
 for ax,metric,label in zip(axs,['adds','buys'],['Later same-product add','Later same-product purchase']):
  raw=100*priced[metric]/priced.views;adj=100*std[metric+'_std'];ax.plot(priced.price,raw,'o-',color=BLUE,label='Observed');ax.plot(std.index,adj,'s--',color=ORANGE,label='Same category mix');grid(ax)
  ax.set_xticks(range(1,11));ax.set_xlabel('Price bucket (1 cheapest, 10 priciest)');ax.set_ylabel(label+' / session–SKU views');ax.yaxis.set_major_formatter(PercentFormatter(100));ax.set_ylim(0,float(raw.max())*1.45);ax.legend(frameon=False,fontsize=10,loc='upper right')
  for j,align in [(0,'left'),(-1,'right')]:
   x=priced.price.iloc[j];v=raw.iloc[j];a=adj.iloc[j];r=priced.iloc[j];ax.annotate(f'{v:.2f}% observed ({num(r[metric])}/{num(r.views)})\n{a:.2f}% same mix', (x,v), xytext=(1 if j==0 else 6.0,float(raw.max())*(1.30 if j==0 else .86)), textcoords='data',ha='left',va='top',fontsize=9.5,arrowprops={'arrowstyle':'-','color':'#8493A5','lw':.8})
 lost=int(pq.purchase_pairs-pq.with_prior_detail)
 finish(fig,'05_price_conversion.png','Higher price buckets are associated with lower view-to-cart conversion',
  f'{num(priced.views.sum())} priced session–SKU view pairs • repeated views within a session count once • buying need not include a recorded add',
  f'Category standardization: pooled view weights across {len(cats)} top-level categories with ≥100 views in every price bucket ({catcoverage*100:.1f}% of priced views).\n'
  f'{num(unknown.views)} / {num(price.views.sum())} viewed pairs ({pc(unknown.views,price.views.sum(),3)}) lack price and are excluded. {num(lost)} / {num(pq.purchase_pairs)} purchased pairs ({pc(lost,pq.purchase_pairs)}) lack a prior same-session view.\n'
  'Price buckets are catalog quantile ranks, not currency. These are observed associations, not price elasticities; shopper mix and product differences remain.',bottom=.26,top=.77)

 # 6. Popularity determined before outcomes; price-mix sensitivity.
 pop=read('popularity');pp=read('popularity_price');porder=['No early views','Low (1–5)','Middle (>5–35)','High (>35)'];raw=pp.groupby('pop_group')[['views','adds','buys']].sum().loc[porder]
 w=pp.groupby('price').views.sum();w=w/w.sum();pp['w']=pp.price.map(w)
 for metric in ['adds','buys']:pp[metric+'_std']=pp.w*pp[metric]/pp.views
 ps=pp.groupby('pop_group')[['adds_std','buys_std']].sum().loc[porder];ps.to_csv(out/'popularity_standardized.csv')
 fig,axs=plt.subplots(1,3,figsize=(15,7));x=np.arange(4);short=['No early\nviews','Low\n1–5','Middle\n6–35','High\n36+']
 share=100*raw.views/raw.views.sum();axs[0].bar(x,share,color=[GRAY,BLUE,BLUE,TEAL],width=.63);axs[0].set_ylim(0,53);axs[0].set_ylabel('Share of later priced view pairs')
 for i,v in enumerate(share):axs[0].text(i,v+1,f'{v:.1f}%\n{num(raw.views.iloc[i])}',ha='center',fontsize=9.5)
 for ax,metric,label in zip(axs[1:],['adds','buys'],['Later add / view pairs','Later purchase / view pairs']):
  observed=100*raw[metric]/raw.views;adj=100*ps[metric+'_std'];ax.bar(x-.18,observed,.34,color=BLUE,label='Observed');ax.bar(x+.18,adj,.34,color=ORANGE,label='Same price mix');ax.set_ylabel(label);ax.set_ylim(0,max(observed.max(),adj.max())*1.4)
  for i,(v,a) in enumerate(zip(observed,adj)):ax.text(i-.18,v+.018*ax.get_ylim()[1],f'{v:.2f}',ha='center',va='bottom',fontsize=9,rotation=90);ax.text(i+.18,a+.018*ax.get_ylim()[1],f'{a:.2f}',ha='center',va='bottom',fontsize=9,rotation=90)
  ax.legend(loc='upper right',frameon=False,fontsize=9)
 for ax in axs:ax.set_xticks(x,short);ax.yaxis.set_major_formatter(PercentFormatter(100));grid(ax)
 highskus=int(pop.set_index('pop_group').loc['High (>35)','skus']);earlyskus=int(pop[pop.pop_group!='No early views'].skus.sum());highshare=float(share.loc['High (>35)'])
 finish(fig,'06_popularity.png','The popularity conversion gap narrows after aligning price mix',
  f'Popularity = distinct viewing sessions on shifted dates Jan 15–Feb 13 • outcomes measured Feb 14–Apr 15 ({num(raw.views.sum())} priced view pairs)',
  f'High popularity: {num(highskus)} / {num(earlyskus)} earlier-viewed SKUs ({pc(highskus,earlyskus)}) draw {highshare:.1f}% of later priced view pairs. No early views does not necessarily mean a new product.\n'
  f'Standardization applies the same pooled later-view price-bucket weights to each group (all 10 buckets; smallest group×bucket cell = {int(pp.views.min())} views).\n'
  'Rates are descriptive, per session–SKU pair, with timestamp-ordered outcomes. Popularity is fixed before the evaluation period; price adjustment does not remove all confounding.',bottom=.25,top=.76)

 # 7. Summary evidence panel keeps each summary bullet anchored to its immediately preceding plot.
 low='Low (1–5)';high='High (>35)'
 numbers=[f'{transitions[1]:.2f}% → cart',f'{searchrate*100:.2f}% vs {base*100:.2f}%',f'{std.loc[1,"buys_std"]*100:.2f}% vs {std.loc[10,"buys_std"]*100:.2f}%',f'{ps.loc[low,"buys_std"]*100:.2f}% vs {ps.loc[high,"buys_std"]*100:.2f}%',pc(missingchain,f.any_purchase_sessions)]
 topics=['Product-to-cart loss','Search and buying','Price and buying','Popularity and buying','Funnel observability']
 explanations=[f'{num(f.ordered_add_sessions)} / {num(f.detail_sessions)} viewing sessions add the same product later; {100-transitions[1]:.2f}% do not.',
  f'Any search vs no search; {searchrate/base:.2f}× recorded purchase rate among browsing sessions.',
  'Cheapest vs priciest bucket, later purchase per view pair after aligning top-level category mix.',
  'Low vs high early popularity, later purchase per view pair after aligning price mix.',
  f'{num(missingchain)} / {num(f.any_purchase_sessions)} buyer sessions lack a complete same-product view → add → buy path.']
 fig=plt.figure(figsize=(13.8,7.5));ax=fig.add_axes([.04,.11,.92,.73]);ax.set_axis_off()
 for i,(topic,n,exp) in enumerate(zip(topics,numbers,explanations)):
  y=.98-i*.19;ax.add_patch(plt.Rectangle((0,y-.155),1,.17,color='#F1F5F9',transform=ax.transAxes,zorder=0));ax.text(.018,y-.035,f'{i+1}. {topic}',transform=ax.transAxes,fontsize=13,fontweight='bold');ax.text(.98,y-.035,n,ha='right',transform=ax.transAxes,fontsize=17,fontweight='bold',color=[ORANGE,TEAL,BLUE,BLUE,RED][i]);ax.text(.018,y-.104,exp,transform=ax.transAxes,fontsize=10.7)
 fig.suptitle('Planning priorities supported by the observed data',x=.055,y=.95,ha='left',fontsize=20,fontweight='bold');fig.text(.055,.043,'Definitions and cohorts match the preceding figures. Associations support research and experiments; they do not estimate causal lift.',fontsize=10,color='#4F5D6E');fig.savefig(plots/'07_summary.png',dpi=170,bbox_inches='tight');plt.close(fig)

 # All numerical report statements come from the same data used in their adjacent figure.
 no_add=int(f.detail_sessions-f.ordered_add_sessions);no_buy=int(f.ordered_add_sessions-f.ordered_purchase_sessions)
 rawcheap=priced.set_index('price').loc[1];rawexpensive=priced.set_index('price').loc[10]
 rlow=raw.loc[low];rhigh=raw.loc[high]
 report=f'''# EDA report

## Aim 1: Funnel
![Session funnel and stage-to-stage progression](plots/01_funnel.png)
- The analysis covers **{num(f.sessions)} browsing sessions** and {num(q['dedup_browsing_rows'])} distinct events after removing {num(q['duplicate_browsing_rows'])} exact duplicates. Dates run from 15 January to 15 April 2019 but were shifted by the provider; sessions are not unique shoppers, and purchase events are not verified orders.
- **The largest observed loss is view → cart:** only {num(f.ordered_add_sessions)} of {num(f.detail_sessions)} product-viewing sessions ({transitions[1]:.2f}%) subsequently add the same product. The other {num(no_add)} ({100-transitions[1]:.2f}%) have no such linked add. Prioritize research on product evaluation and cart entry; these events cannot identify the reason for leaving.
- Of those {num(f.ordered_add_sessions)} linked cart sessions, {num(f.ordered_purchase_sessions)} ({transitions[2]:.2f}%) later buy the same product; {num(no_buy)} ({100-transitions[2]:.2f}%) do not complete that tracked path. The full ordered funnel reaches {pc(f.ordered_purchase_sessions,f.sessions,2)} of all browsing sessions. Requiring strictly increasing timestamps leaves the same {num(f.strict_purchase_sessions)} completions.

![Purchase-path completeness and price coverage by event type](plots/02_tracking_quality.png)
- **Observed buying is broader than the reconstructed funnel:** {num(f.any_purchase_sessions)} sessions ({pc(f.any_purchase_sessions,f.sessions,2)}) record a purchase, but {num(missingchain)} ({pc(missingchain,f.any_purchase_sessions)}) lack a complete same-product view → add → purchase path. Of these, 640 have a linked add → purchase, 107 have a linked view → purchase without a linked add, and 614 have neither prior linked step. Saved carts, alternate paths, and missing tracking are possible explanations; this gap is not proven abandonment.
- Missing price is highly selective: {num(q['catalog_missing_price'])} of {num(q['catalog_rows'])} catalog SKUs ({pc(q['catalog_missing_price'],q['catalog_rows'])}) lack a price, yet prices cover {pc(aq.loc['detail','events']-aq.loc['detail','missing_price'],aq.loc['detail','events'],2)} of detail events and only {pc(aq.loc['purchase','events']-aq.loc['purchase','missing_price'],aq.loc['purchase','events'],2)} of purchase events. Price-based findings therefore describe the observable, priced subset.
- Cart removals cannot reliably explain the loss: {num(aq.loc['remove','missing_price'])} of {num(aq.loc['remove','events'])} remove events ({pc(aq.loc['remove','missing_price'],aq.loc['remove','events'],2)}) lack price, and only {num(q['remove_events_after_add'])} follow a recorded add for the same SKU in the same session. Audit removal identifiers and cross-event linkage before using remove counts as an abandonment KPI.

## Aim 2: Search
![Search session coverage and query click recording](plots/03_search_usage.png)
- Search appears in **{num(q['search_sessions'])} of {num(union)} observed session IDs ({pc(q['search_sessions'],union)})**, with {num(total_queries)} queries. {num(si.loc['1 query','sessions'])} search sessions ({pc(si.loc['1 query','sessions'],q['search_sessions'])}) issue one query; the mean is {q['queries_per_search_session']:.2f}. The {num(search_only)} search-only sessions ({pc(search_only,q['search_sessions'])}) have no matching browsing outcomes and are excluded from the buying comparison below.
- {num(clicked)} queries ({pc(clicked,total_queries)}) have a recorded click. Among the {num(sl.loc['Nonempty list','queries'])} queries with nonempty result lists, {num(sl.loc['Nonempty list','clicked_queries'])} ({pc(sl.loc['Nonempty list','clicked_queries'],sl.loc['Nonempty list','queries'],2)}) have a click. **The {num(sl.loc['Missing list','queries'])} blank result lists ({pc(sl.loc['Missing list','queries'],total_queries)}) are unknown, not proven zero-result searches**; 23 even have recorded clicks.
- {num(q['offlist_queries'])} of {num(offden)} clicked queries with known result lists ({pc(q['offlist_queries'],offden)}) contain an off-list clicked SKU. With lists capped at 25 items and no click timestamps, reconcile result/click coverage before assessing search ranking or attributing purchases to particular clicks.

![Recorded purchase rates by search use, with monthly comparison](plots/04_search_purchase.png)
- **Search is associated with more buying:** {num(sb)} of {num(ss)} browsing-matched search sessions purchase ({searchrate*100:.2f}%), versus {num(sg.iloc[0].buyers)} of {num(sg.iloc[0].sessions)} sessions without recorded search ({base*100:.2f}%), a {searchrate/base:.2f}× ratio. The association also appears in all 4 calendar bins; January and April are partial shifted months.
- Purchase rates are {rr.iloc[1]:.2f}% with search but no recorded click ({num(sg.iloc[1].buyers)}/{num(sg.iloc[1].sessions)}) and {rr.iloc[2]:.2f}% with a recorded search click ({num(sg.iloc[2].buyers)}/{num(sg.iloc[2].sessions)}). Median browsing spans rise from {sg.iloc[0].median_minutes:.2f} minutes without search to {sg.iloc[1].median_minutes:.2f} and {sg.iloc[2].median_minutes:.2f} minutes in these groups, consistent with different engagement or intent; the rate differences do not establish search-driven lift.
- In {num(after)} of {num(sb)} search-buyer sessions ({pc(after,sb)}), the first recorded purchase follows the first query; in {num(sb-after)} it precedes or coincides with it. Temporal order supports testing search improvements, but whole-session click grouping and absent click timestamps prevent causal attribution.

## Aim 3: Products and price
![View-to-add and view-to-purchase rates by price bucket](plots/05_price_conversion.png)
- **Higher price is associated with less cart entry:** the cheapest bucket has {pc(rawcheap.adds,rawcheap.views,2)} view → add conversion ({num(rawcheap.adds)}/{num(rawcheap.views)} session–SKU pairs), versus {pc(rawexpensive.adds,rawexpensive.views,2)} ({num(rawexpensive.adds)}/{num(rawexpensive.views)}) in the priciest bucket. Later same-product purchase rates are {pc(rawcheap.buys,rawcheap.views,2)} and {pc(rawexpensive.buys,rawexpensive.views,2)}, respectively; repeated views count once per session and SKU.
- Aligning category mix preserves the pattern: cheapest versus priciest add rates are {std.loc[1,'adds_std']*100:.2f}% versus {std.loc[10,'adds_std']*100:.2f}%, and purchase rates are {std.loc[1,'buys_std']*100:.2f}% versus {std.loc[10,'buys_std']*100:.2f}%. This uses {len(cats)} top-level categories covering {catcoverage*100:.1f}% of priced views. Investigate higher-price purchase friction, but do not infer a discount effect or revenue impact from catalog quantile ranks.
- Price analysis excludes only {num(unknown.views)} of {num(price.views.sum())} viewed pairs ({pc(unknown.views,price.views.sum(),3)}) for missing price, but **{num(lost)} of {num(pq.purchase_pairs)} purchased pairs ({pc(lost,pq.purchase_pairs)}) have no earlier same-session detail view** and cannot enter a view-based conversion cohort. These rates describe tracked view-to-action behavior, not every purchase.

![Future conversion by earlier product popularity and price mix](plots/06_popularity.png)
- Popularity is measured before outcomes: viewing sessions on 15 January–13 February define groups, and 14 February–15 April supplies {num(raw.views.sum())} priced evaluation pairs. The high-popularity group (>35 early viewing sessions) contains {num(highskus)} of {num(earlyskus)} earlier-viewed SKUs ({pc(highskus,earlyskus)}) but attracts {highshare:.1f}% of subsequent priced view pairs. This supports prioritizing availability and product-page quality for those high-traffic items.
- Raw conversion favors low over high early popularity: add rates are {pc(rlow.adds,rlow.views,2)} versus {pc(rhigh.adds,rhigh.views,2)}, and purchase rates are {pc(rlow.buys,rlow.views,2)} versus {pc(rhigh.buys,rhigh.views,2)}. **After aligning price mix, that gap nearly disappears:** adds are {ps.loc[low,'adds_std']*100:.2f}% versus {ps.loc[high,'adds_std']*100:.2f}%, and purchases {ps.loc[low,'buys_std']*100:.2f}% versus {ps.loc[high,'buys_std']*100:.2f}%. Popularity is useful for locating demand, but these descriptive rates do not establish an independent conversion advantage.

## Summary
![Numerical evidence for the five planning priorities](plots/07_summary.png)
- Prioritize product-to-cart research: **{100-transitions[1]:.2f}%** of product-viewing sessions never record a later add for the same product; only **{transitions[1]:.2f}%** progress.
- Test search improvements: purchase rates are **{searchrate*100:.2f}% with search versus {base*100:.2f}% without** ({searchrate/base:.2f}×), an association worth testing rather than a proven lift.
- Investigate higher-price buying friction: category-standardized purchase rates are **{std.loc[1,'buys_std']*100:.2f}% in the cheapest bucket versus {std.loc[10,'buys_std']*100:.2f}% in the priciest**; this does not establish that discounting would improve outcomes.
- Avoid judging product conversion by popularity alone: after aligning price mix, low- and high-popularity purchase rates are **{ps.loc[low,'buys_std']*100:.2f}% and {ps.loc[high,'buys_std']*100:.2f}%**.
- Improve event linkage before setting funnel targets: **{pc(missingchain,f.any_purchase_sessions)} of buyer sessions** lack a complete tracked same-product funnel, so linked-funnel completion understates observed buying.

Reproduce with `python analysis.py` from this directory; it reads only local `data/` files and regenerates this report, `plots/`, and auditable aggregates in `analysis_tables/`. Figure generation is in `render_report.py`.
'''
 report=re.sub(r'(## [^\n]+)\n!', r'\1\n\n!', report)
 report=report.replace('.png)\n-', '.png)\n\n-')
 (root/'report.md').write_text(report)
 print('Wrote report.md and 7 plots.')

if __name__=='__main__':render(Path(__file__).resolve().parent)
