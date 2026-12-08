import unittest,json,sqlite3,csv,sys
from pathlib import Path
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'tools'))
from check_responses import check

class PackageContractTests(unittest.TestCase):
    def test_csv_sqlite_mirror(self):
        c=sqlite3.connect((R/'data/structured/source.sqlite').resolve().as_uri()+'?mode=ro',uri=True)
        for t in ['assets','contracts','invoices','aliases']:
            with (R/f'data/structured/{t}.csv').open() as f: rows=list(csv.reader(f))[1:]
            actual=[[str(v) for v in r] for r in c.execute('SELECT * FROM '+t)]
            self.assertEqual(actual,rows)
        c.close()
    def test_document_paths(self):
        for d in json.loads((R/'data/document_manifest.json').read_text()):
            self.assertTrue((R/'data'/d['path']).is_file())
    def test_case_ids_unique(self):
        cases=json.loads((R/'eval/public_cases.json').read_text());ids=[x['request']['id'] for x in cases]
        self.assertEqual(len(ids),len(set(ids)))
    def test_checker_rejects_missing_answers(self):
        cases=json.loads((R/'eval/public_cases.json').read_text())
        self.assertTrue(check(cases,[]))
    def test_no_private_names_in_distribution(self):
        forbidden={'hidden_cases.json','PRIVATE_ANSWER_NOTES.md','rubric.json','score_submission.py','PRIVATE_router_hidden.jsonl'}
        self.assertFalse(any(p.name in forbidden for p in R.rglob('*')))

if __name__=='__main__':unittest.main()
