"""Optimize witness queries with a tree's sqlglot and run the result on a tiny database.

Runs inside a source tree (cwd):  python witness_probe.py <in.json> <out.json>
in.json = [{"sql": ..., "pipeline": "optimize" | "qualify" | "pushdown_projections" | "merge_subqueries",
            "ordered": true if row order matters (ORDER BY)}]
out.json = [{"sql": <optimized SQL or ERROR>, "rows": <sorted result rows or ERROR>}]
Used to show that a seeded bug changes what a query returns, not only how the SQL is written.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import corpus_probe  # noqa: E402  (puts the tree's sqlglot on sys.path)
import duckdb  # noqa: E402

# Small tables over the schema the witnesses use: duplicates, NULLs and unmatched join keys on purpose.
DATA = {
    "x": ("a INT, b INT", [(1, 1), (2, 2), (3, 2), (4, None), (5, 9)]),
    "y": ("b INT, c INT", [(1, 10), (2, 20), (2, None), (3, 30), (None, 50)]),
    "z": ("b INT, c INT", [(1, 100), (3, 300), (7, 700)]),
}


def run(sql: str, ordered: bool = False):
    con = duckdb.connect()
    for name, (cols, rows) in DATA.items():
        con.execute(f"CREATE TABLE {name} ({cols})")
        con.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(rows[0]))})", rows)
    try:
        rows = con.execute(sql).fetchall()
        return rows if ordered else sorted(rows, key=repr)
    except Exception as e:  # noqa: BLE001
        return f"ERROR: {type(e).__name__}: {str(e)[:120]}"


def main(inp: str, out: str):
    results = []
    for w in json.loads(Path(inp).read_text()):
        try:
            sql = corpus_probe.PIPELINES[w["pipeline"]](w["sql"]).sql(dialect="duckdb")
        except Exception as e:  # noqa: BLE001
            results.append({"sql": f"ERROR: {type(e).__name__}", "rows": None})
            continue
        results.append({"sql": sql, "rows": run(sql, w.get("ordered", False))})
    Path(out).write_text(json.dumps(results, default=str))


if __name__ == "__main__":
    main(*sys.argv[1:3])
