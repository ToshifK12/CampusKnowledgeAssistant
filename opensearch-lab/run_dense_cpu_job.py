"""Run/resume Experiment C and restore paused lab services after the worker exits."""
import json
import subprocess
from pathlib import Path

LAB=Path(__file__).resolve().parent


def main():
    sparse=json.loads((LAB/'.cache/experiment_b_state.json').read_text())
    import requests
    base='http://127.0.0.1:9200'
    model=requests.get(base+'/_plugins/_ml/models/'+sparse['model_id'],timeout=20)
    model.raise_for_status()
    restore_sparse=model.json().get('model_state')=='DEPLOYED'
    dashboards=subprocess.check_output(['docker','compose','ps','--status','running','--services'],cwd=LAB,text=True).splitlines()
    restore_dashboards='dashboards' in dashboards
    rc=1
    try:
        if restore_sparse:
            r=requests.post(base+'/_plugins/_ml/models/'+sparse['model_id']+'/_undeploy',timeout=90)
            r.raise_for_status()
            print('Temporarily unloaded lab sparse model.',flush=True)
        if restore_dashboards:
            subprocess.run(['docker','compose','stop','dashboards'],cwd=LAB,check=True)
        rc=subprocess.run([str(LAB/'.venv-cpu/bin/python'),str(LAB/'ingest_dense_cpu.py'),'--write'],cwd=LAB).returncode
    finally:
        restoration={}
        if restore_sparse:
            try:
                r=requests.post(base+'/_plugins/_ml/models/'+sparse['model_id']+'/_deploy',timeout=90)
                r.raise_for_status();restoration['sparse_deployment_requested']=True
            except Exception as exc:restoration['sparse_restore_error_type']=type(exc).__name__
        if restore_dashboards:
            try:
                subprocess.run(['docker','compose','start','dashboards'],cwd=LAB,check=True)
                restoration['dashboards_started']=True
            except Exception as exc:restoration['dashboards_restore_error_type']=type(exc).__name__
        (LAB/'.cache/experiment_c_job_exit.json').write_text(json.dumps({'worker_exit_code':rc,'restoration':restoration},indent=2)+'\n')
        print('Worker exit:',rc,'Restoration:',restoration,flush=True)
    raise SystemExit(rc)


if __name__=='__main__':main()
