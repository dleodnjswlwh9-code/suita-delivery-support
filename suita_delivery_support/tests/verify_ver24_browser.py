"""Browser integration against real numerical functions via local intercepted HTTP, without Flask or Google."""
from pathlib import Path
import json,sys,traceback
from jinja2 import Environment,FileSystemLoader
from playwright.sync_api import sync_playwright
from urllib.parse import urlparse
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R))
from kit_planning import clean_input,solve_p1
from p0_kit_optimizer import optimize_p0_kits
from p2_kit_optimizer import optimize_p2_kit
from reference_results import for_display
from example_excel import parse
E=Environment(loader=FileSystemLoader(R/'templates'));urls={'home':'/','model_validation':'/model-validation','allocation':'/allocation','p0_page':'/p0','plan':'/plan','routes_page':'/routes','replenishment_page':'/replenishment','results_page':'/results','public_data_page':'/data'}
E.globals['url_for']=lambda n,**kw:'/static/'+kw['filename'] if 'filename' in kw else urls.get(n,'/'+n)
def read(p):return json.loads((R/p).read_text())
params=dict(api_key='',allocation_schema_version='v105-rev32-sigmaS5-all123-representatives107',embedded_regions=read('data/regional_population.json')['regions'],embedded_default_shelters=read('data/allocation_shelters.json'),embedded_representatives=read('static/suita107_representatives.json'),embedded_hubs=read('data/hubs.json'),datasets={},cases=for_display(),example_defaults=parse((R/'static/transport_example_rev32_inputs.xlsx').read_bytes()))
names={'/':'home','/allocation':'allocation','/p0':'p0','/routes':'routes','/results':'results','/replenishment':'replenishment','/model-validation':'matlab_comparison','/transport-example':'transport_example','/data':'data'}
state={};errors=[];console=[];dialogs=[]
def api(path, payload):
 try:
  if path=='/api/p1-kits':
   o=solve_p1(clean_input(payload));return [200,dict(allocations=o['allocations'],objectiveF1=o['f1'],theta=o['theta'],activeCount=o['active'],mandatoryCount=o['mandatory'])]
  if path=='/api/p0-job':
   state['p0']=optimize_p0_kits(payload);return [202,{'jobId':'a'*32,'status':'working'}]
  if path.startswith('/api/p0-job/'):
   return [200,{'status':'done','result':state['p0']}]
  if path=='/api/p2-kits':
   print('P2 input',len(payload['shelters']),payload['totalKits'],flush=True);state['p2']=optimize_p2_kit(payload,p0_result=state['p0']);return [202,{'jobId':'b'*32,'status':'working'}]
  if path.startswith('/api/p2-job/'):
   return [200,{'status':'done','result':state['p2']}]
  if path=='/api/default-hubs':return [200,{'hubs':params['embedded_hubs']}]
  if path=='/api/default-shelters':return [200,{'shelters':params['embedded_default_shelters']}]
  return [404,{'error':'test harness endpoint unavailable'}]
 except Exception as e:
  traceback.print_exc();return [422,{'error':str(e)}]
import re
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox']);store={}
 def openpage(n,width=1680):
  page=b.new_page(viewport={'width':width,'height':1000});page.set_default_timeout(45000);page.on('pageerror',lambda e:errors.append(str(e)));page.on('console',lambda m:console.append(m.text) if m.type=='error' else None);page.on('dialog',lambda d:(dialogs.append(d.message),d.dismiss()));page.expose_function('testApi',api)
  h=E.get_template(n+'.html').render(active_page='examples' if n in ('matlab_comparison','transport_example') else n,**params)
  h=re.sub(r'<link\b[^>]*>','',h)
  def inline(m):
   f=R/m.group(1).lstrip('/');return '<script>'+f.read_text().replace('</script','<\\/script')+'</script>' if f.is_file() else ''
  h=re.sub(r'<script[^>]*src="(/static/[^"?]+)(?:\?[^" ]*)?"[^>]*>\s*</script>',inline,h)
  h=h.replace('<head>','<head><script>const store='+json.dumps(store)+';Object.defineProperty(window,"sessionStorage",{value:{getItem:k=>store[k]??null,setItem:(k,v)=>{store[k]=String(v)},removeItem:k=>delete store[k]}});window.fetch=async(url,opts)=>{const [status,data]=await testApi(String(url),opts?.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(data),{status,headers:{"Content-Type":"application/json"}})};</script>')
  # Avoid browser location policy in the isolated harness. Navigation targets are checked explicitly below.
  h=h.replace("location.replace(flow[", "void(flow[") if False else h
  page.set_content(h,wait_until='domcontentloaded');return page
 def closepage(page):
  store.update(page.evaluate('store'));page.close()
 page=openpage('home');closepage(page);store['suitaProgressMax']='3'
 page=openpage('allocation');print('allocation',page.locator('#representative-count').inner_text(),page.locator('#v24-truck-count').inner_text(),errors,flush=True)
 assert page.evaluate("JSON.parse(sessionStorage.getItem('nearbyDeliveryPlan')).groups.length")==107
 assert not page.locator('.sidebar a[href="/plan"]').count()
 page.click('#allocation-run-btn');page.wait_for_function("sessionStorage.getItem('allocationPlan')!==null");print('allocation PASS',flush=True)
 assert page.locator('#allocation-next-route').get_attribute('href')=='/p0';closepage(page)
 page=openpage('p0');page.fill('#v65-time','10');page.click('#v65-run');page.wait_for_function("JSON.parse(sessionStorage.getItem('p0Result')||'null')?.result?.feasible===true");print('P0 PASS',page.locator('#v65-p0-status').inner_text(),flush=True)
 assert page.locator('#v65-p2-link').get_attribute('href')=='/routes';closepage(page)
 page=openpage('routes');print('routes ready',page.locator('#p2-start').is_enabled(),page.locator('#p2-info').inner_text(),errors,flush=True)
 assert page.locator('#p2-start').is_enabled();page.click('#p2-start');page.wait_for_function("sessionStorage.getItem('p2Result')!==null");print('P2 PASS',page.locator('#p2-info').inner_text(),page.locator('#p2-kits').inner_text(),flush=True)
 assert state['p2']['deliveredKits']==4000 and state['p2']['verifiedRouteConstraints'] and state['p2']['p0BoundSatisfied'] and state['p2']['deliveryPointCount']==107
 closepage(page)
 for i in range(2):
  page=openpage('routes');page.wait_for_function("document.getElementById('p2-kits').textContent.includes('4,000')");page.locator('#city-replan-after-round').select_option('1');page.locator('#candidate-select').select_option(index=0);print('reload and candidate/round select PASS',i+1,flush=True);closepage(page)
 assert not errors,errors;assert not dialogs,dialogs;print('PASS',state['p2']['f2Minutes'],state['p2']['p2CandidateCount'],'console',console,flush=True)
 b.close()
