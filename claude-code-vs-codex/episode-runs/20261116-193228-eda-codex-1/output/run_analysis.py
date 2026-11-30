"""Rebuild the complete EDA offline: python run_analysis.py.
All paths are resolved relative to this script. Only data/ is read; all outputs
are written beside this script. The intermediate eda.duckdb is disposable.
"""
from pathlib import Path
import hashlib
import importlib.metadata
import json
import platform
import re
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent

def main():
    started=time.monotonic()
    (ROOT/'logs').mkdir(exist_ok=True)
    manifest={'python':platform.python_version(),
              'packages':{p:importlib.metadata.version(p) for p in ['pandas','numpy','duckdb','matplotlib']},
              'input_sha256':{}}
    for path in sorted((ROOT/'data').glob('*')):
        if path.is_file():
            with path.open('rb') as handle:
                manifest['input_sha256'][str(path.relative_to(ROOT))]=hashlib.file_digest(handle,'sha256').hexdigest()
    for script in ['profile_data.py','build_analysis.py','extend_analysis.py','final_metrics.py','make_report.py']:
        print(f'Running {script}',flush=True)
        log=ROOT/'logs'/f'{Path(script).stem}.log'
        with log.open('w') as out:
            try:
                subprocess.run([sys.executable,str(ROOT/script)],cwd=ROOT,stdout=out,stderr=subprocess.STDOUT,check=True)
            except subprocess.CalledProcessError:
                print(log.read_text(),file=sys.stderr)
                raise
    report=(ROOT/'report.md').read_text()
    headings=re.findall(r'^#{1,2} .+$',report,re.M)
    assert headings==['# EDA report','## Aim 1: Funnel','## Aim 2: Search','## Aim 3: Products and price','## Summary'],headings
    paths=re.findall(r'!\[[^\]]+\]\(([^)]+)\)',report)
    assert len(paths)==8 and all((ROOT/p).is_file() for p in paths)
    for section in report.split('## ')[1:]:
        assert '![' in section and section.index('![')<section.index('\n- ')
    assert all(re.search(r'\d',line) for line in report.splitlines() if line.startswith('- '))
    assert 3<=sum(line.startswith('- ') for line in report.split('## Summary')[1].splitlines())<=5
    manifest['elapsed_seconds']=round(time.monotonic()-started,2)
    manifest['report_sha256']=hashlib.sha256((ROOT/'report.md').read_bytes()).hexdigest()
    manifest['checks']='Data invariant checks and report structure/image/numeric-bullet checks passed.'
    (ROOT/'analysis_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(f'Complete in {manifest["elapsed_seconds"]} seconds: report.md, plots/, tables/, logs/.',flush=True)

if __name__=='__main__':
    main()
