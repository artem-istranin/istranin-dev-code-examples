"""Build the dataset the agents see: data/eda-sample (10% of sessions + data README).

Run once:  uv run python benchmarks/eda/prepare_data.py
Smaller:   uv run python benchmarks/eda/prepare_data.py 1 data/eda-probe-sample   (1% of sessions)

Raw data: Coveo SIGIR eCom 2021 data challenge (sign-up and terms at
https://www.coveo.com/en/ailabs/sigir-ecom-data-challenge), unzipped into
data/SIGIR-ecom-data-challenge/.

We sample *sessions*, not rows, so every journey stays complete.
Search events are kept for the same sessions; the product catalog is kept in full.
"""

import shutil
import sys
from pathlib import Path

import duckdb

from agent_eval.config import DATA

RAW = DATA / "SIGIR-ecom-data-challenge" / "train"
SAMPLE = DATA / "eda-sample"
SAMPLE_PERCENT = 10


def prepare(raw: Path = RAW, out: Path = SAMPLE, percent: int = SAMPLE_PERCENT) -> None:
    out.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    keep = f"hash(session_id_hash) % 100 < {percent}"  # deterministic: same sessions on every run
    for name in ["browsing_train", "search_train"]:
        con.sql(f"""
            copy (select * from read_csv('{raw}/{name}.csv', header=true, all_varchar=true) where {keep})
            to '{out}/{name}.csv' (header true)
        """)
    shutil.copy(raw / "sku_to_content.csv", out / "sku_to_content.csv")
    shutil.copy(Path(__file__).parent / "data_readme.md", out / "README.md")
    for f in sorted(out.glob("*.csv")):
        rows = con.sql(f"select count(*) from read_csv('{f}', header=true)").fetchall()[0][0]
        print(f"{f.name}: {rows:,} rows")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        prepare(percent=int(sys.argv[1]), out=Path(sys.argv[2]))
    else:
        prepare()
