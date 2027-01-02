"""Optional actual browser regression (run Flask on 5055 and set CHROMIUM if needed)."""
from playwright.sync_api import sync_playwright
import os
with sync_playwright() as w:
    br=w.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox'])
    pg=br.new_page(viewport={'width':1440,'height':900});errors=[]
    pg.on('pageerror',lambda e:errors.append(str(e)))
    pg.goto(os.environ.get('EXAMPLE_URL','http://127.0.0.1:5055/matlab-comparison'),wait_until='domcontentloaded')
    selector=lambda id:pg.locator('#'+id)
    assert not selector('r32-plot').is_visible()
    for id,val in [('r63-depot-stock','40'),('r63-fleet','2'),('r63-capacity','10'),('r63-rounds','3')]:
        assert selector(id).input_value()==val
    assert pg.locator('#r44-supply-inputs [id^="r44-demand-"][type=number]').count()==6
    for id,val in [('r63-depot-stock','6'),('r63-fleet','1'),('r63-capacity','1'),('r63-rounds','4')]:
        selector(id).fill(val)
    for i in range(1,7):
        selector('r44-demand-'+str(i)).fill('4' if i<=3 else '1')
        selector('r44-stock-'+str(i)).fill('0' if i<=3 else '1')
    if os.environ.get('EXAMPLE_SCREENSHOT'):pg.locator('.r63-input-strip').screenshot(path=os.environ['EXAMPLE_SCREENSHOT']+'-inputs.png')
    pg.locator('#r32-priority button[data-value=time]').click(force=True) if pg.locator('#r32-priority button[data-value=time]').is_visible() else None
    selector('r32-recalculate').click()
    pg.locator('#r32-plot [data-plan]').first.wait_for(timeout=90000)
    pg.locator('#r32-priority button[data-value=time]').click()
    assert '第1～4回' in selector('r63-initial-chart-title').inner_text()
    selector('r37-confirm-first').click()
    pg.wait_for_function("document.querySelector('#r37-confirm-first').textContent.includes('済み')",timeout=30000)
    assert selector('r63-rounds').is_disabled()
    for h,change,existing,new in [(2,'1',1,2),(3,'-1',2,1),(4,'0',1,1)]:
        assert '第'+str(h)+'回' in selector('r44-stage2-title').inner_text()
        assert f'{existing}台' in selector('r32-replan-metrics').inner_text()
        assert f'{5-h}回' in selector('r32-replan-metrics').inner_text()
        selector('r63-vehicle-change').fill(change)
        assert f'変更後：{new}台' in selector('r63-next-fleet').inner_text()
        if h==2 and os.environ.get('EXAMPLE_SCREENSHOT'):selector('r37-replan-controls').screenshot(path=os.environ['EXAMPLE_SCREENSHOT']+'-rolling.png')
        selector('r32-next-priority').select_option('time')
        selector('r32-replan-preview').click()
        pg.locator('#r32-replan-plot [data-plan]').first.wait_for(timeout=90000)
        selector('r37-confirm-next').click()
        selector('r63-fixed-'+str(h)).wait_for(timeout=30000)
        print('confirmed',h,'fleet',new,flush=True)
    selector('r43-final-results').wait_for(timeout=30000)
    assert pg.locator('#r45-final-charts figure').count()==4
    assert len(pg.locator('#r43-final-rows tr').all())==6
    assert '第4回' in selector('r43-final-head').inner_text()
    pg.wait_for_function("document.querySelector('#r39-ex-post').textContent.includes('配送回数上限')",timeout=30000)
    assert not errors,errors
    selector('r37-reset').click()
    assert not selector('r63-rounds').is_disabled()
    assert not selector('r32-plot').is_visible()
    assert pg.locator('#r63-completed-stages section').count()==0
    assert not errors,errors
    print('PASS editable controls, dynamic 4 rounds, +1/-1 fleet, final charts, reset, no JS errors')
    br.close()
