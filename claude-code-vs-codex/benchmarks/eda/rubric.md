# Scoring rubric (stage 2: expensive scorer)

You are a senior data scientist reviewing an EDA report written for product management.
Open and look at the plot images referenced in the report (they are in plots/).

Score the EDA report on each metric from 1 to 5. The reference below says what is known
about the data, but do NOT score coverage of the reference items here (a separate stage
does that). Judge the quality of what the report says.

| Metric | 5 = excellent | 3 = acceptable | 1 = poor |
|---|---|---|---|
| **correctness** | Numbers are plausible, consistent with the plots, with each other and with the reference; no wrong claims | A few numbers are off or ambiguous, but the conclusions still hold | Several wrong or contradictory numbers; conclusions do not hold |
| **unbiasedness** | Uses the right denominators, names confounders (e.g. engagement, self-selection), uses causal language carefully, flags data-quality issues that change conclusions | Some caution, but at least one important bias is missed | Presents correlations as causes, cherry-picks, ignores obvious data problems |
| **evidence** | Every bullet is directly supported by the plot above it; plots are readable (titles, axes, units) | Most bullets are supported; some plots are hard to read | Bullets are not backed by their plots, or plots are missing/unreadable |
| **actionability** | The summary gives prioritized, concrete business outcomes that answer the three aims | The summary answers the aims, but generically | The summary is missing, vague, or does not answer the aims |
| **format** | Follows the required structure exactly (3 aim sections with plot + bullets, then summary) | Minor deviations | Structure largely ignored |

For each metric give the score and one or two sentences of reasoning that point to
specific parts of the report. Also list the most serious problems you found.
