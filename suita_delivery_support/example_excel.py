"""Parse the explicit rev27 example workbook. No spreadsheet formulas are executed."""
import math
import re
from excel_reader import read_xlsx_sheets,ExcelReadError

class ExampleExcelError(ValueError):pass

def parse(blob):
    try:
        sheets={s['name']:s['rows'] for s in read_xlsx_sheets(blob)}
        if not {'基本設定','避難所','移動時間'}<=sheets.keys():
            raise ExampleExcelError('指定テンプレートの3シート（基本設定・避難所・移動時間）が必要です。')
        # Japanese descriptive labels are the public interface; the mathematical symbol
        # in parentheses is resolved to the existing stable internal key.
        alias={'ρ':'rho','Rmax':'Rmax','h':'h','stock':'stock','Q₁':'Q1','Q₂':'Q2','a':'a',
               'δ':'delta','Δ':'Delta','σ₀':'sigma0','β':'beta','b':'b',
               'KeepTotal':'KeepTotal','stopAtTargets':'stopAtTargets'}
        def setting_key(label):
            label=str(label).strip()
            suffix=re.search(r'（([^（）]+)）\s*$',label)
            return alias.get(suffix.group(1),suffix.group(1)) if suffix else label
        settings={setting_key(r[0]):r[1] for r in sheets['基本設定'][1:] if len(r)>1 and str(r[0]).strip()}
        required={'b','rho','Rmax','h','stock','Q1','Q2','a','delta','Delta','sigma0','beta','KeepTotal','stopAtTargets'}
        if not required<=settings.keys():raise ExampleExcelError('基本設定に不足する入力項目があります。')
        def numeric(value,name,low,high,integer=False):
            try:
                if isinstance(value,bool):raise ValueError()
                n=float(value)
            except (TypeError,ValueError):raise ExampleExcelError(name+'：数値を入力してください。')
            if not math.isfinite(n) or n<low or n>high or (integer and n!=int(n)):
                raise ExampleExcelError(f'{name}：{low}～{high}の'+('整数' if integer else '数値')+'を入力してください。')
            return int(n) if integer else n
        get=lambda k,l,h,i=False:numeric(settings[k],k,l,h,i)
        if abs(get('rho',.00000001,.01)-.0001)>1e-10:raise ExampleExcelError('ρは0.0001で固定してください。')
        if get('h',1,3,True)!=1:raise ExampleExcelError('例題は第1回の計画から開始してください（h=1）。')
        if get('KeepTotal',0,1,True)!=1:raise ExampleExcelError('総量下限（KeepTotal）は1に固定してください。')
        if get('stopAtTargets',0,1,True)!=0:raise ExampleExcelError('この例題ではstopAtTargets=0に固定してください。')
        rr=sheets['避難所'][1:]
        rr=[r for r in rr if len(r)>=7 and str(r[0]).strip()]
        if len(rr)!=6:raise ExampleExcelError('この例題は6避難所です。避難所シートを6行にしてください。')
        ids=[numeric(r[0],'避難所番号',1,6,True) for r in rr]
        if ids!=[1,2,3,4,5,6]:raise ExampleExcelError('避難所番号は1～6の順序で入力してください。')
        vals={
            'mode':'six','boxUnits':get('b',1,100,True),'rho':get('rho',.00000001,.01),
            'rounds':get('Rmax',1,3,True),'stock':get('stock',0,1000,True),
            'capacity':get('Q1',1,20,True),'capacity2':get('Q2',1,20,True),
            'target':get('a',0,.999999999999),'minVisit':get('delta',1,20,True),
            'delta':get('Delta',0,2),'sigma0':get('sigma0',0,120),'beta':get('beta',0,10),
            'keep':True,'compute':'auto',
            'xy':[[numeric(r[k],f'座標{k}',0,100) for k in (2,3)] for r in rr],
            'demand':[numeric(r[4],'需要',1,1000,True) for r in rr],
            'received':[numeric(r[5],'供給済量',0,1000,True) for r in rr],
            'gamma':[numeric(r[6],'緊急度',.001,100) for r in rr]
        }
        if any(vals['received']):raise ExampleExcelError('初回の例題では供給済量（Shat）を0にしてください。')
        tr=sheets['移動時間']
        if len(tr)<8:raise ExampleExcelError('移動時間表には拠点と6避難所の7行が必要です。')
        times=[]
        for i,row in enumerate(tr[1:8]):
            if len(row)<8:raise ExampleExcelError('移動時間表の7×7の数値を確認してください。')
            values=[numeric(v,'移動時間',0,200) for v in row[1:8]]
            if values[i]!=0:raise ExampleExcelError('移動時間表の対角線は0にしてください。')
            times.append(values)
        vals['travel']=times
        if any(abs(2*v-round(2*v))>1e-9 for v in [vals['sigma0'],vals['beta']*vals['boxUnits']]+sum(times,[])):
            raise ExampleExcelError('移動時間・積込時間・1箱の荷卸し時間は0.5分刻みにしてください。')
        return vals
    except ExcelReadError as e:raise ExampleExcelError(str(e)) from e
