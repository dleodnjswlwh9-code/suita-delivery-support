"""Optional integration test. Run Flask on port 5055; pip install playwright."""
from playwright.sync_api import sync_playwright
import os
with sync_playwright() as w:
    br=w.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox'])
    pg=br.new_page(viewport={'width':1440,'height':900});errors=[]
    pg.on('pageerror',lambda e: errors.append(str(e)))
    pg.goto('http://127.0.0.1:5055/matlab-comparison',wait_until='domcontentloaded',timeout=60000)
    assert pg.locator('#r55-allocation-policy button[data-value=target_first]').get_attribute('aria-pressed')=='true'
    pg.locator('#r55-allocation-policy button[data-value=rev32]').click()
    assert '従来' in pg.locator('#r55-policy-note').inner_text()
    pg.locator('#r55-allocation-policy button[data-value=target_first]').click()
    pg.locator('#r32-recalculate').click(timeout=15000)
    pg.locator('#r54-initial-comparison tbody tr').first.wait_for(timeout=180000)
    print('initial',pg.locator('#r54-initial-comparison tbody tr.r54-selected').inner_text(),flush=True)
    assert '推奨' in pg.locator('#r54-initial-comparison tbody tr.r54-selected').inner_text()
    pg.locator('#r37-confirm-first').click()
    pg.wait_for_function("document.querySelector('#r37-confirm-first').textContent.includes('済み')",timeout=30000)
    for h in [2,3]:
        print('priority',h,pg.locator('#r32-next-priority').input_value(),flush=True)
        assert pg.locator('#r32-next-priority').input_value()=='urgency'
        pg.locator('#r32-replenishment').fill('3')
        pg.locator('#r32-replan-preview').click()
        pg.locator('#r54-replan-comparison tbody tr.r54-selected').wait_for(timeout=180000)
        print('stage',h,pg.locator('#r54-replan-comparison tbody tr.r54-selected').inner_text(),flush=True)
        pg.locator('#r37-confirm-next').click()
        if h==2:pg.wait_for_function("document.querySelector('#r37-confirm-next').textContent.includes('第3回')",timeout=30000)
        else:pg.wait_for_function("document.querySelector('#r37-confirm-next').hidden",timeout=30000)
    pg.wait_for_function("document.querySelector('#r39-ex-post').textContent.includes('160')",timeout=30000)
    rows=pg.locator('#r43-final-rows tr').all_inner_texts();print('final rows',rows,flush=True)
    print('final metrics',pg.locator('#r39-ex-post').inner_text(),flush=True)
    print('fairness result',pg.locator('#r55-fairness-result').inner_text(),flush=True)
    assert '超える供給：0箱' in pg.locator('#r55-fairness-result').inner_text()
    print('page errors',errors,flush=True)
    assert not errors
    pg.locator('#r43-final-rows').screenshot(path='../browser_final.png')
    br.close()
