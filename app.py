from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]/'suita_delivery_support'
class TestIntegratedUI(unittest.TestCase):
 def test_navigation(self):
  for name in ('home.html','base.html','transport_example.html','matlab_results.html'):
   self.assertIn('輸送例題',(ROOT/'templates'/name).read_text())
  for name in ('transport_example.js','matlab_results.js','home_hero.webp'):
   self.assertTrue((ROOT/'static'/name).is_file())
 def test_new_modes(self):
  s=(ROOT/'app.py').read_text();self.assertIn("@app.route('/matlab-results')",s);self.assertIn("@app.route('/transport-example')",s)
  s=(ROOT/'templates/transport_example.html').read_text();self.assertIn('id="ex-keep"',s);self.assertIn('id="ex-compute"',s);self.assertIn('配送実績・再計画',s)
if __name__=='__main__':unittest.main()
