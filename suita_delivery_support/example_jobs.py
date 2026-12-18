"""Cancelable, deduplicated example jobs; city job exclusion remains intact."""
import json, os, subprocess, sys, threading, time, uuid
from pathlib import Path

class ExampleJobs:
    def __init__(self,jobs,lock):
        self.jobs=jobs;self.lock=lock;self.processes={}
    def start(self,kind,state,owner):
        key=json.dumps([kind,state],sort_keys=True,separators=(',',':'),ensure_ascii=False)
        with self.lock:
            now=time.monotonic()
            for jid,j in list(self.jobs.items()):
                if j['status']!='working' and now-j['created_at']>3600:self.jobs.pop(jid,None)
            for jid,j in self.jobs.items():
                if j.get('exampleKey')==key and j['status']=='done':return {'jobId':jid,'status':'done','cached':True},200
                if j.get('exampleKey')==key and j['status']=='working' and not j.get('cancelRequested') and j.get('owner')==owner:return {'jobId':jid,'status':'working','resumed':True},202
            active=next(((jid,j) for jid,j in self.jobs.items() if j['status']=='working'),None)
            if active:
                jid,j=active
                if j.get('exampleKey') and j.get('owner')==owner:
                    return {'error':'前の例題計算が実行中です 中止してから再計算できます','activeJobId':jid},409
                return {'error':'別の計算が実行中です 完了後に再計算してください'},429
            jid=uuid.uuid4().hex
            self.jobs[jid]=dict(status='working',created_at=now,progress=0,exampleKey=key,owner=owner,cancelRequested=False)
        threading.Thread(target=self._run,args=(jid,kind,state),daemon=True).start()
        return {'jobId':jid,'status':'working'},202
    def _run(self,jid,kind,state):
        proc=None
        try:
            with self.lock:
                j=self.jobs[jid]
                if j['cancelRequested']:
                    j.update(status='cancelled');return
                env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','PYTHONIOENCODING':'utf-8'}
                proc=subprocess.Popen([sys.executable,str(Path(__file__).resolve().parent/'example_job_worker.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',env=env)
                self.processes[jid]=proc
            stdout,stderr=proc.communicate(json.dumps({'kind':kind,'state':state},ensure_ascii=False))
            with self.lock:
                j=self.jobs[jid]
                if j['cancelRequested']:j.update(status='cancelled');return
                if proc.returncode!=0:
                    print('example job failed:',stderr[-4000:],file=sys.stderr,flush=True)
                    j.update(status='error',error='例題の計算に失敗しました サーバーログを確認してください');return
                reply=json.loads(stdout)
                if 'error' in reply:j.update(status='error',error=reply['error'])
                else:j.update(status='done',result=reply['result'],progress=100)
        except Exception as exc:
            print('example job error:',repr(exc),file=sys.stderr,flush=True)
            if proc is not None and proc.poll() is None:
                proc.kill();proc.communicate()
            with self.lock:
                self.jobs[jid].update(status='cancelled' if self.jobs[jid].get('cancelRequested') else 'error',error='例題の計算を終了しました')
        finally:
            with self.lock:self.processes.pop(jid,None)
    def cancel(self,jid,owner):
        with self.lock:
            j=self.jobs.get(jid)
            if not j or not j.get('exampleKey') or j.get('owner')!=owner:return {'error':'計算を確認できません'},404
            if j['status']!='working':return {'status':j['status']},200
            j['cancelRequested']=True
            proc=self.processes.get(jid)
            if proc is not None and proc.poll() is None:
                try:proc.terminate()
                except ProcessLookupError:pass
            return {'status':'working','cancelRequested':True},202
