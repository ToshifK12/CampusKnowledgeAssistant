"""Prepare local Experiment C query vectors, restore lab services, then evaluate."""
import json
import os
import subprocess

from ingest_openai_sample import LAB,request,wait_task


def main():
    sparse=json.loads((LAB/'.cache/experiment_b_state.json').read_text())
    model=request('GET','/_plugins/_ml/models/'+sparse['model_id'])
    restore_sparse=model.get('model_state')=='DEPLOYED'
    running=subprocess.check_output(['docker','compose','ps','--status','running','--services'],cwd=LAB,text=True).splitlines()
    restore_dashboards='dashboards' in running
    env=os.environ.copy();env['TMPDIR']=str(LAB/'tmp/pip');env['HF_HUB_DISABLE_PROGRESS_BARS']='1'
    rc=1
    try:
        if restore_sparse:request('POST','/_plugins/_ml/models/'+sparse['model_id']+'/_undeploy')
        if restore_dashboards:subprocess.run(['docker','compose','stop','dashboards'],cwd=LAB,check=True)
        rc=subprocess.run([str(LAB/'.venv-cpu/bin/python'),str(LAB/'prepare_dense_cpu_queries.py')],cwd=LAB,env=env).returncode
    finally:
        if restore_sparse:
            deployment=request('POST','/_plugins/_ml/models/'+sparse['model_id']+'/_deploy')
            if 'task_id' in deployment:wait_task(deployment['task_id'])
        if restore_dashboards:subprocess.run(['docker','compose','start','dashboards'],cwd=LAB,check=True)
        print('Previously running lab services restored.',flush=True)
    if rc:raise SystemExit('CPU query preparation failed; no evaluation run.')
    raise SystemExit(subprocess.run([str(LAB/'.venv/bin/python'),str(LAB/'eval_dense_cpu.py')],cwd=LAB).returncode)


if __name__=='__main__':main()
