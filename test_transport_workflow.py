"""Offline regression tests. Run: PYTHONPATH=suita_delivery_support python -m unittest discover -s tests -v"""
import unittest
from kit_planning import clean_input,solve_p1,f1_score,KitInputError,TRUCK_CAP_KITS
from p0_kit_optimizer import optimize_p0_kits
from p2_kit_optimizer import optimize_p2_kit

def payload(n=5,available=100,delta=1,trucks=2,rounds=2,visited=False):
    return dict(targetRate=.8,rho=.001,totalKits=available,
                truckCount=trucks,maxRounds=rounds,minKits=delta,
                shelters=[dict(name=f'施設{i}',lat=34.760+i*.003,lng=135.523+i*.003,
                               demandKits=10+i,stockKits=2,visited=visited) for i in range(n)])

class TestP0(unittest.TestCase):
    def test_p0_same_p1_scalarization_and_feasible(self):
        p=payload(); c=clean_input(p); ideal=solve_p1(c)
        p0=optimize_p0_kits(p,time_limit=6)
        self.assertTrue(p0['feasible'],p0)
        self.assertGreaterEqual(p0['f1Feasible']+1e-7,ideal['f1'])
        self.assertAlmostEqual(p0['etaUpperBound'],p0['f1Feasible']-ideal['f1'],places=5)
        self.assertLessEqual(p0['totalKits'],c['available'])
        self.assertGreater(sum(x['round']==1 for x in p0['assignment']),0)
        for a in p0['assignment']:
            self.assertLessEqual(a['loadKits'],TRUCK_CAP_KITS)
            self.assertEqual(a['loadKits'],sum(v['kits'] for v in a['visits']))
            self.assertTrue(all(v['kits']>=c['delta'] for v in a['visits']))
        for i,row in enumerate(c['rows']):
            self.assertLessEqual(p0['plannedAdditions'][i],row['remaining'])
            self.assertGreaterEqual(p0['plannedAdditions'][i],c['delta'])

    def test_integer_kit_gap_may_be_positive(self):
        p=dict(targetRate=.7,rho=.01,totalKits=1,truckCount=1,maxRounds=1,minKits=1,
               shelters=[dict(name=f's{i}',lat=34.75+i*.001,lng=135.52,
                              demandKits=d,stockKits=0,visited=True) for i,d in enumerate((7,11))])
        result=optimize_p0_kits(p,time_limit=6)
        self.assertTrue(result['feasible'])
        self.assertGreater(result['etaUpperBound'],0)
        self.assertEqual(result['totalKits'],1)

    def test_no_remaining_demand_terminates(self):
        p=payload(2);p['shelters'][0]['stockKits']=p['shelters'][0]['demandKits'];p['shelters'][1]['stockKits']=p['shelters'][1]['demandKits']
        r=optimize_p0_kits(p)
        self.assertEqual(r['status'],'stopped')
        self.assertFalse(r['feasible'])

    def test_p2_consumes_p0_and_discloses_proof(self):
        p=payload()
        result=optimize_p2_kit(p)
        self.assertTrue(result['p0']['feasible'])
        self.assertTrue(result['p0BoundSatisfied'])
        self.assertEqual(result['p0']['model'],'basic-pooled-integer-kit-p0')
        self.assertFalse(result['isGloballyOptimal'])
        self.assertFalse(result['isValidatedP2'])
        self.assertTrue(result['f1Route']<=result['p0']['f1Feasible']+1e-5)
        self.assertGreater(result['f2Minutes'],0)

    def test_p0_solver_settings_are_forwarded_to_milp(self):
        p=payload()
        p.update(p0TimeLimitSec=5,p0MipGapPercent=1.5)
        result=optimize_p0_kits(p)
        self.assertTrue(result['feasible'],result)
        self.assertEqual(result['timeLimitSec'],5.)
        self.assertEqual(result['mipGapPercent'],1.5)
        p2=optimize_p2_kit(p)
        self.assertEqual(p2['p0']['timeLimitSec'],5.)
        self.assertEqual(p2['p0']['mipGapPercent'],1.5)

    def test_p0_solver_invalid_settings_rejected(self):
        for name,value in [('p0TimeLimitSec',0),('p0TimeLimitSec',600),('p0MipGapPercent',0),('p0MipGapPercent',11),('p0MipGapPercent','abc')]:
            p=payload();p[name]=value
            with self.subTest(name=name,value=value):
                with self.assertRaises(KitInputError):optimize_p0_kits(p)

    def test_rho_zero_rejected(self):
        p=payload();p['rho']=0
        with self.assertRaises(KitInputError):optimize_p0_kits(p)

    def test_aspiration_85_is_supported(self):
        p=payload();p['targetRate']=.85
        self.assertTrue(optimize_p0_kits(p,time_limit=5)['feasible'])

if __name__=='__main__':unittest.main()
