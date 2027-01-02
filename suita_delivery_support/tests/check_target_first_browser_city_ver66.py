"""Optional operator UI smoke test; requires Playwright and a running local Flask server."""
import os
from playwright.sync_api import sync_playwright
import sys; sys.path.insert(0,".")
from allocation_fairness import allowed
import sys
with sync_playwright() as w:
    browser=w.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    base=os.environ.get('CITY_URL','http://127.0.0.1:5055')
    for path in ['/','/model-validation','/data','/allocation']:
        page.goto(base+path,wait_until='domcontentloaded')
    sel=lambda x:page.locator('#'+x)
    page.locator('#v34-list input[type=checkbox]').first.wait_for()
    for i in range(6):
        cb=page.locator('#v34-list input[type=checkbox]').nth(i)
        if not cb.is_checked():cb.check()
    sel('current-total-kg').fill('500')
    def plan():
        sel('allocation-run-btn').click()
        sel('allocation-next-route').wait_for(timeout=30000);sel('allocation-next-route').click()
        sel('v65-run').click()
        page.wait_for_function("document.querySelector('#v65-p2-link').getAttribute('aria-disabled')==='false'",timeout=60000)
        sel('v65-p2-link').click()
        page.wait_for_function("!document.querySelector('#p2-start').disabled",timeout=30000)
        sel('p2-start').click()
        sel('candidate-panel').wait_for(timeout=60000)
        res=page.evaluate("JSON.parse(sessionStorage.getItem('p2Result')).result")
        assert res['allocationPolicy']=='target_first' and res['excessConstraintVerified']
        assert res['p2AlgorithmRevision']==107
        print('city UI result',len(res['shelters']),len(res['p2Alternatives']),res['deliveredKits'],flush=True)
        return res
    r=plan()
    sel('city-replan-after-round').select_option('1')
    sel('city-go-replenishment').click()
    sel('city-supp-north').fill('60');sel('city-supp-south').fill('40')
    sel('city-recalculate').click()
    page.wait_for_url('**/allocation',timeout=30000)
    assert sel('v81-rolling-info').is_visible()
    r2=plan()
    assert len(r2['shelters'])==6
    page.goto(base+'/results',wait_until='domcontentloaded')
    sel('rv-shelter-target-rows').locator('tr').first.wait_for(timeout=10000)
    assert sel('rv-shelter-target-rows').locator('tr').count()==6
    print('PASS city browser allocation→P0→P2→replenishment→replan',flush=True)
    assert not errors,errors
    browser.close()
