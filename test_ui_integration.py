import unittest
from example_workflow import config,solve,advance,shared_input
from reference_results import archive,audit,lookup
from small_exact import solve_exact
G=[.9,1.7,1,.7,.5,1.2]
class TransportTest(unittest.TestCase):
 def test_input_adapter(self):
  s=config({'mode':'six'});p,c,m=shared_input(s);self.assertEqual(c['hubStockKits'],[40,0]);self.assertEqual(m[0][2],6)
  for k,v in [('stock',40.5),('minVisit',1.5),('capacity',10.5),('rounds',2.5),('keep','false')]:
   with self.assertRaises(ValueError):config({'mode':'six',k:v})
 def test_all_archive(self):
  for e in archive():
   c=e['config'];s=config(c);s['round']=c['round'];s['rounds']=c['rounds']
   for row,recv in zip(s['shelters'],c['received']):row['received']=int(recv);row['visited']=recv>0
   audit(s,e['result'])
 def test_matlab_fronts(self):
  for g,n in [([1]*6,2),(G,4)]:
   r=solve(config({'mode':'six','gamma':g}));self.assertEqual(len(r['front']),n);self.assertAlmostEqual(r['p1']['f1'],.1111777778);self.assertAlmostEqual(r['p0']['f1'],.20004);self.assertEqual(r['prime']['total'],40)
   self.assertAlmostEqual(r['front'][0]['f3'],2.6666667 if n==2 else 3.14)
  for delta,n in [(.02,5),(.07,6),(.1,6)]:
   r=solve(config({'mode':'six','gamma':G,'delta':delta}));self.assertEqual(len(r['front']),n)
  r=solve(config({'mode':'six','gamma':G,'delta':.02,'keep':False}));self.assertEqual(r['front'][0]['total'],36);self.assertEqual(r['front'][0]['f2'],98)
  self.assertIsNone(lookup(config({'mode':'six','stock':39})))
 def test_rolling(self):
  for supplement,expected,mins,rounds in [(0,40,124,2),(15,55,175.5,3)]:
   s=config({'mode':'six','gamma':G})
   for j in range(rounds):
    r,raw=solve(s,return_raw=True);p=r['front'][r['recommended']-1];actual={str(t['id']):t['qty'] for rt in p['routes'] if rt['round']==s['round'] for t in rt['stops']}
    s=advance(s,r,dict(id=p['id'],actual=actual,replenishment=supplement if j==0 else 0,minutes=p['roundTimes'][0]),raw)
   self.assertEqual(sum(x['actual'] for x in s['history']),expected);self.assertEqual(sum(x['minutes'] for x in s['history']),mins);self.assertEqual(s['hubs'][0]['stock'],0)
 def test_fresh_four(self):
  s=config({'mode':'four','compute':'fresh'});r=solve_exact(s,seconds=40);audit(s,r);self.assertAlmostEqual(r['p1']['f1'],.280112);self.assertTrue(r['fullFront']);self.assertEqual([x['f2'] for x in r['front']],[64,68,73.5,77.5,78.5,86])
if __name__=='__main__':unittest.main()
