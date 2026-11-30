"""Regression checks for the original city data, not an obsolete solver."""
import json
import unittest
from pathlib import Path
from kit_planning import clean_input, KIT_KG, TRUCK_CAP_KITS, TRUCK_4T_CAP_KITS
ROOT=Path(__file__).resolve().parents[1]/'suita_delivery_support'
class CityDataTests(unittest.TestCase):
    def test_city_data_preserved(self):
        data=json.loads((ROOT/'data/allocation_shelters.json').read_text())
        self.assertEqual(len(data),123)
        self.assertEqual(sum(s['stock'].get('retortRice',0)>0 and s['stock'].get('water500ml',0)>0 for s in data),100)
        self.assertEqual(KIT_KG,4.5)
        self.assertEqual(TRUCK_CAP_KITS,444);self.assertEqual(TRUCK_4T_CAP_KITS,888)
        self.assertIn('value="150"',(ROOT/'templates/plan.html').read_text())
    def test_actual_city_fleet_unaffected(self):
        c=clean_input(dict(targetRate=.8,totalKits=20,truckCount=2,maxRounds=2,minKits=3,
            vehicles=[dict(capacityKg=2000,count=1),dict(capacityKg=4000,count=1)],
            shelters=[dict(name='避難所',lat=34.78,lng=135.53,demandKits=30,stockKits=0)]))
        self.assertEqual([v['capacityKits'] for v in c['fleet']],[444,888]);self.assertEqual(c['delta'],3)
if __name__=='__main__':unittest.main()
