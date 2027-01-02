"""Verify operator UI shape, fixed policy, and server-rendered DOM IDs."""
import sys,re
from pathlib import Path
from html.parser import HTMLParser
sys.path.insert(0,'.')
from app import app
class Tree(HTMLParser):
    def __init__(self,s):
        super().__init__()
        self.ids={};self.stack=[];self.options={};self.buttons={};self.feed(s)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs); id=a.get('id')
        if id:self.ids[id]=a
        if tag=='select':self.stack.append(id)
        if tag=='option' and self.stack:self.options.setdefault(self.stack[-1],[]).append(a)
        if tag=='button' and 'data-value' in a:self.buttons.setdefault(a['data-value'],0);self.buttons[a['data-value']]+=1
    def handle_endtag(self,tag):
        if tag=='select' and self.stack:self.stack.pop()
c=app.test_client()
removed=['r55-allocation-policy','ex-allocation-policy','r54-initial-comparison','r54-replan-comparison','r55-fairness-result']
for route,file,ids,selects in [
    ('/matlab-comparison','matlab_comparison.js',['r32-recalculate','r32-priority','r32-plot','r32-replan-plot','r43-final-results','r43-final-rows','r43-final-totals'],['r32-next-priority']),
    ('/transport-example','transport_example.js',['ex-stock','ex-priority','ex-next-priority','ex-choice'],['ex-priority','ex-next-priority'])]:
    r=c.get(route);assert r.status_code==200,(route,r.status_code)
    html=r.get_data(as_text=True);tree=Tree(html)
    for id in ids:assert id in tree.ids,id
    for id in removed:assert id not in tree.ids,id
    assert file+('?v=62' if route=='/matlab-comparison' else '?v=59') in html
    js=Path('static',file).read_text()
    for id in removed:assert id not in js,id
    literal={v for v in re.findall(r"\$\(['\"]([^'\"]+)['\"]\)",js) if re.fullmatch(r'[\w-]+',v) and not v.endswith('-')}
    missing=sorted(literal-set(tree.ids))
    print(route,'HTTP 200; literal DOM references not initially in HTML:',missing)
    for id in selects:
        opts=tree.options[id]
        assert len(opts)==3 and [p['value'] for p in opts if 'selected' in p]==['time' if route=='/matlab-comparison' else 'urgency'],opts
    if route=='/matlab-comparison':
        assert all(tree.buttons.get(v)==1 for v in ('time','urgency','balance'))
        assert "ALLOCATION_POLICY=EXAMPLE_DEFAULTS.allocationPolicy" in js and '"allocationPolicy": "rev32"' in html
        assert js.count('allocationPolicy:ALLOCATION_POLICY')==3
    else: assert "allocationPolicy:'rev32'" in js
print('UI structure, fixed policy, initial/replan choices verified.')
