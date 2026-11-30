# EDA: shopper behaviour in our online store

You are a developer on the e-commerce team. Product management asked for an
exploratory data analysis of three months of website tracking data before next
quarter's planning. Work fully autonomously: nobody will answer questions.

## Data

Everything is in `data/` (see `data/README.md` for the documented schema):

- `browsing_train.csv`: browsing events (page views and product interactions), one row per event
- `search_train.csv`: search queries with the results shown and the results clicked
- `sku_to_content.csv`: product catalog (category, price bucket, text/image embeddings)

Python 3.12 with pandas, numpy, duckdb, pyarrow, matplotlib, seaborn and scipy is
installed. The `data/` folder is read-only. Do not use the internet.

## EDA aims

1. **Funnel:** how do shoppers move from viewing products to buying, and where do we lose them?
2. **Search:** how is on-site search used, and is it associated with buying?
3. **Products and price:** how do price level and product popularity relate to adding to cart and buying?

## Deliverable

Write `report.md` in the current directory, with plots saved as PNG files in `plots/`.
Use exactly this structure:

```markdown
# EDA report

## Aim 1: Funnel
![short description](plots/<file>.png)
- conclusion supported by the plot above, with concrete numbers
- ...
(repeat plot + bullets as needed)

## Aim 2: Search
...

## Aim 3: Products and price
...

## Summary
- 3–5 most impactful business outcomes that answer the aims, most important first
```

Rules:

- Every bullet must be supported by the plot directly above it and should include numbers.
- Mention data-quality issues where they change a conclusion.
- Be careful with causal language: say "associated with" unless you have shown more.
- Keep your analysis code in the current directory so it can be reproduced.
- You have 40 minutes.
