"""Read-only package inventory; stdlib, does not clean/solve the task."""
import json, sqlite3
from pathlib import Path
root = Path(__file__).resolve().parents[1]
print(json.dumps(json.loads((root/'data/dataset_stats.json').read_text()), indent=2))
con = sqlite3.connect((root/'data/structured/source.sqlite').resolve().as_uri()+'?mode=ro', uri=True)
for table in ['assets','contracts','invoices','aliases']:
    print(table, con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0])
con.close()
