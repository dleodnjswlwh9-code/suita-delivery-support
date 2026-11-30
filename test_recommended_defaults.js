import unittest
from kit_planning import clean_input,solve_p1
from p0_kit_optimizer import p0_problem_signature
from p2_kit_optimizer import optimize_p2_kit
from pathlib import Path

class TestPreservedUI(unittest.TestCase):
    def payload(self):
        return dict(targetRate=.5,rho=.0001,totalKits=20,truckCount=2,maxRounds=3,minKits=1,shelters=[dict(name=f'避難所{i+1}',lat=34.76+i*.002,lng=135.52+i*.002,demandKits=20,stockKits=0) for i in range(3)])
    def test_urgency_does_not_change_f1(self):
        data=self.payload(); c=clean_input(data);p1=solve_p1(c);signature=p0_problem_signature(data)
        data['shelters'][1]['urgency']=2
        c2=clean_input(data);self.assertEqual(c2['rows'][1]['urgency'],2);self.assertEqual(p0_problem_signature(data),signature);self.assertAlmostEqual(solve_p1(c2)['f1'],p1['f1'])
    def test_selected_candidates_match_bound_and_volume(self):
        data=self.payload();data['p2DeltaF1']=.02;data['shelters'][1]['urgency']=2
        res=optimize_p2_kit(data);a=res['p2Alternatives'];self.assertTrue(a)
        self.assertEqual(res['candidateId'],res['recommendedId'])
        for q in a:
            self.assertTrue(q['verifiedRouteConstraints']);self.assertTrue(q['p0BoundSatisfied']);self.assertGreaterEqual(q['deliveredKits'],res['p0PrimeRequiredKits']);self.assertEqual(sum(z['deliveredKits'] for z in q['shelters']),q['deliveredKits'])
            self.assertLessEqual(q['f1Route'],res['p0']['f1Feasible']+.02+1e-5)
    def test_old_design_files(self):
        root=Path(__file__).resolve().parents[1]/'suita_delivery_support'
        self.assertTrue((root/'static/home_hero.webp').exists());self.assertNotIn('災害強度（震度）',(root/'templates/plan.html').read_text());self.assertNotIn('緊急交通路を優先（準備中）',(root/'templates/routes.html').read_text())
