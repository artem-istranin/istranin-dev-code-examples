"""Run every SQL statement of sqlglot's test fixtures through the reviewed optimizer passes.

Runs inside a source tree (cwd), with that tree's sqlglot:  python corpus_probe.py <out.json>
Writes {"<query index>": [result per pipeline]}, where a result is the output SQL or "ERROR: <type>".
Used by diff_mutants.py: upstream and a mutant give the same results unless the mutant changes behaviour.
"""

import glob
import json
import os
import signal
import sys

sys.path.insert(0, os.getcwd())  # the tree's sqlglot and tests, not an installed one

from sqlglot import optimizer, parse_one  # noqa: E402
from sqlglot.optimizer.merge_subqueries import merge_subqueries  # noqa: E402
from sqlglot.optimizer.pushdown_projections import pushdown_projections  # noqa: E402
from sqlglot.optimizer.qualify import qualify  # noqa: E402
from tests.helpers import TPCDS_SCHEMA, TPCH_SCHEMA, _filter_comments  # noqa: E402`

SCHEMA = {
    "x": {"a": "INT", "b": "INT"}, "y": {"b": "INT", "c": "INT"}, "z": {"b": "INT", "c": "INT"},
    "w": {"d": "TEXT", "e": "TEXT"}, "temporal": {"d": "DATE", "t": "DATETIME"},
    "t_bool": {"a": "BOOLEAN", "b": "BOOLEAN"}, "comparisons": {"a": "INT", "b": "INT", "c": "BOOLEAN"},
    "structs": {"one": "STRUCT<a_1 INT, b_1 VARCHAR>"},
    "unpivotable": {"id": "INT", "jan": "INT", "feb": "INT", "north": "INT", "south": "INT"},
    "pivotable": {"id": "INT", "cat": "TEXT", "val": "INT", "kind": "TEXT", "amt": "INT"},
    **TPCH_SCHEMA, **TPCDS_SCHEMA,
}


def corpus() -> list[str]:
    sqls = []
    for path in sorted(glob.glob("tests/fixtures/optimizer/**/*.sql", recursive=True)):
        sqls += [s.strip() for s in _filter_comments(open(path).read()).split(";")]
    sqls += [line.strip() for line in open("tests/fixtures/identity.sql")]
    seen, out = set(), []
    for s in sqls:
        if s and s not in seen and s.upper().startswith(("SELECT", "WITH", "(")):
            seen.add(s)
            out.append(s)
    return out


def qualified(sql):
    return qualify(parse_one(sql), schema=SCHEMA, validate_qualify_columns=False)


PIPELINES = {
    "optimize": lambda sql: optimizer.optimize(sql, schema=SCHEMA),
    "qualify": qualified,
    "pushdown_projections": lambda sql: pushdown_projections(qualified(sql)),
    "merge_subqueries": lambda sql: merge_subqueries(qualified(sql)),
}


class Timeout(Exception):
    pass


def alarm(*_):
    raise Timeout()


def main(out_path: str):
    signal.signal(signal.SIGALRM, alarm)
    results = {}
    for i, sql in enumerate(corpus()):
        row = []
        for name, run in PIPELINES.items():
            signal.alarm(5)
            try:
                row.append(run(sql).sql())
            except Timeout:
                row.append("ERROR: timeout")
            except Exception as e:  # noqa: BLE001 - an error is a result too
                row.append(f"ERROR: {type(e).__name__}")
            finally:
                signal.alarm(0)
        results[i] = row
    json.dump({"pipelines": list(PIPELINES), "sql": corpus(), "results": results}, open(out_path, "w"))


if __name__ == "__main__":
    main(sys.argv[1])
