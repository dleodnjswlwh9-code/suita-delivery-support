"""Optional integration test. Run Flask on port 5055; pip install playwright."""
from playwright.sync_api import sync_playwright
import os
with sync_playwright() as w:
    br=w.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox'])
    pg=br.new_page(viewport={'width':1440,'height':900});errors=[]
    pg.on('pageerror',lambda e: errors.append(str(e)))
    pg.goto('http://127.0.0.1:5055/matlab-comparison',wait_until='domcontentloaded',timeout=60000)
    for removed in ['r55-allocation-policy','r55-policy-note','r54-initial-comparison','r54-replan-comparison','r55-fairness-result']:
        assert pg.locator('#'+removed).count()==0
    assert pg.locator('#r32-priority button').count()==3
    assert pg.locator('#r32-priority button[data-value=urgency]').get_attribute('aria-pressed')=='true'
    assert pg.locator('#r32-target-fixed').input_value()=='60'
    pg.locator('#r32-recalculate').click(timeout=15000)
    pg.locator('#r32-plot [data-plan]').first.wait_for(timeout=180000)
    assert pg.locator('#r32-plot [data-plan]').count()==3
    print('initial candidate count',pg.locator('#r32-plot [data-plan]').count(),flush=True)
    pg.locator('#r37-confirm-first').click()
    pg.wait_for_function("document.querySelector('#r37-confirm-first').textContent.includes('済み')",timeout=30000)
    for h in [2,3]:
        print('priority',h,pg.locator('#r32-next-priority').input_value(),flush=True)
        assert pg.locator('#r32-next-priority').input_value()=='urgency'
        assert pg.locator('#r32-replenishment').input_value()=='3'
        pg.locator('#r32-replan-preview').click()
        pg.locator('#r32-replan-plot [data-plan]').first.wait_for(timeout=180000)
        assert pg.locator('#r32-replan-plot [data-plan]').count()==(6 if h==2 else 7)
        print('stage',h,pg.locator('#r32-replan-summary').inner_text(),flush=True)
        pg.locator('#r37-confirm-next').click()
        if h==2:pg.wait_for_function("document.querySelector('#r37-confirm-next').textContent.includes('第3回')",timeout=30000)
        else:pg.wait_for_function("document.querySelector('#r37-confirm-next').hidden",timeout=30000)
    pg.wait_for_function("document.querySelector('#r39-ex-post').textContent.includes('188.5')",timeout=30000)
    rows=pg.locator('#r43-final-rows tr').all_inner_texts();print('final rows',rows,flush=True)
    print('final metrics',pg.locator('#r39-ex-post').inner_text(),flush=True)
    rows=pg.locator('#r43-final-rows tr').all()
    assert [int(row.locator('td').nth(5).inner_text().replace(',','')) for row in rows]==[12,8,6,6,6,5]
    print('page errors',errors,flush=True)
    assert not errors
    pg.locator('#r43-final-rows').screenshot(path='../browser_final.png')
    br.close()
