"""Read the local Experiment C job state; no API calls or writes."""
import json
from pathlib import Path

lab=Path(__file__).resolve().parent
progress=lab/'.cache/experiment_c_progress.json'
exit_report=lab/'.cache/experiment_c_job_exit.json'
if progress.exists():
    s=json.loads(progress.read_text())
    print('Status:',s['status'])
    print('Indexed:',s['completed_count'],'/',s['source_count'])
    print('Remaining:',s['remaining_count'])
    print('Generated this run:',s['generated_this_run'],'Reused:',s['reused_this_run'])
    print('Elapsed minutes:',round(s.get('elapsed_seconds',0)/60,1))
else:
    print('Worker is starting; progress state is not available yet.')
if exit_report.exists():print('Worker/restoration report:',json.loads(exit_report.read_text()))
print('Log:',lab/'.cache/experiment_c_run.log')
