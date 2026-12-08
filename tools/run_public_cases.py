"""Optional evaluation scaffold: executes ask per case; no domain implementation."""
import argparse,json,subprocess,tempfile,sys,time
from pathlib import Path
from check_responses import check

def main():
 p=argparse.ArgumentParser();p.add_argument('--artifacts',required=True);p.add_argument('--cases',required=True);p.add_argument('--out',required=True);a=p.parse_args()
 cases=json.loads(Path(a.cases).read_text());responses=[];runs=[]
 for case in cases:
  with tempfile.TemporaryDirectory() as td:
   req=Path(td)/'request.json';res=Path(td)/'response.json';req.write_text(json.dumps(case['request']))
   t=time.perf_counter()
   proc=subprocess.run([sys.executable,'-m','solution.cli','ask','--artifacts',str(Path(a.artifacts).resolve()),'--request',str(req),'--response',str(res)],capture_output=True,text=True,timeout=120)
   elapsed=1000*(time.perf_counter()-t)
   responses.append(json.loads(res.read_text()) if res.exists() else {'id':case['request']['id'],'error':'no response'})
   runs.append({'id':case['request']['id'],'returncode':proc.returncode,'process_wall_ms':elapsed,'stderr':proc.stderr[-2000:]})
 out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
 (out/'responses.json').write_text(json.dumps(responses,indent=2))
 (out/'run_log.json').write_text(json.dumps(runs,indent=2))
 errors=check(cases,responses)
 (out/'contract_check.json').write_text(json.dumps({'errors':errors,'passed':not errors},indent=2))
 print(json.dumps({'cases':len(cases),'contract_errors':len(errors)}))
 raise SystemExit(bool(errors))
if __name__=='__main__':main()
