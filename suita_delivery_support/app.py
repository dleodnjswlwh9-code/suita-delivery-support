from flask import redirect, request, url_for
from kit_planning import clean_input, solve_p1, KitInputError
from p2_kit_optimizer import optimize_p2_kit, HUBS
from google_road_matrix import road_time_matrix, matrix_configuration
from nearby_shelters import NearbyError
from nearby_straight import straight_pairs, road_representative, centroid_representative
from p1_optimizer import P1InputError
from p1_full_constraints import optimize_joint_p1
from p0_kit_optimizer import optimize_p0_kits, p0_problem_signature
from rolling_actual import confirm_round, simulate_through_round, ActualDeliveryError
from excel_reader import read_xlsx_sheets, ExcelReadError, MAX_UPLOAD_BYTES
from flask import Flask, render_template, jsonify, send_file, abort
from datetime import datetime, timezone, timedelta
from pathlib import Path
from functools import lru_cache
import json
import os
import threading
import time
import uuid

app = Flask(__name__)
# P0 is computationally expensive for 100 shelters. Never keep a browser POST
# pending until MILP finishes: a proxy/worker timeout can yield an empty body.
P0_JOBS = {}
P0_JOB_LOCK = threading.RLock()
# Per-process cache: reuse an ALREADY VERIFIED identical P0 result for P2.
# 1 Gunicorn worker is configured; cache disappears safely on redeploy/restart.
P0_RESULT_CACHE = {}

def validate_city_selection(payload):
    """City UI permits only 1–10 unique official shelter records."""
    rows=payload.get('shelters') if isinstance(payload,dict) else None
    if not isinstance(rows,list) or not 1<=len(rows)<=10:
        raise KitInputError('配送対象は1～10か所の避難所を選択してください。')
    roster=json.loads((Path(__file__).parent/'data/allocation_shelters.json').read_text(encoding='utf-8'))
    by_name={r['name']:r for r in roster}
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('name'),str) or row['name'] not in by_name or row['name'] in seen:
            raise KitInputError('対象避難所は標準台帳から重複なく選択してください。')
        fixed=by_name[row['name']]
        try: ok=abs(float(row['lat'])-float(fixed['lat']))<1e-7 and abs(float(row['lng'])-float(fixed['lng']))<1e-7
        except (TypeError,ValueError,KeyError):ok=False
        if not ok:raise KitInputError('避難所の位置が標準台帳と一致しません。')
        seen.add(row['name'])
    points=payload.get('deliveryPoints')
    if points is not None:
        source=json.loads((Path(__file__).parent/'static/suita107_representatives.json').read_text(encoding='utf-8'))
        mapping={name:point for point in source['points'] for name in point['memberNames']}
        if not isinstance(points,list) or len(points)!=len(rows):raise KitInputError('選択した避難所と配送代表点が一致しません。')
        for row,point in zip(rows,points):
            fixed=mapping[row['name']]
            try:ok=abs(float(point['lat'])-float(fixed['lat']))<1e-7 and abs(float(point['lng'])-float(fixed['lng']))<1e-7
            except (TypeError,ValueError,KeyError):ok=False
            if not ok:raise KitInputError('配送代表点が標準データと一致しません。')

def _remember_p0_result(answer):
    if not isinstance(answer,dict) or not answer.get('feasible') or not answer.get('p0InputSignature'):
        return
    with P0_JOB_LOCK:
        now=time.monotonic()
        for key,(created,_) in list(P0_RESULT_CACHE.items()):
            if now-created>1800:P0_RESULT_CACHE.pop(key,None)
        P0_RESULT_CACHE[answer['p0InputSignature']]=(now,answer)
        while len(P0_RESULT_CACHE)>6:
            oldest=min(P0_RESULT_CACHE,key=lambda k:P0_RESULT_CACHE[k][0])
            P0_RESULT_CACHE.pop(oldest,None)

def _cached_p0_for(payload):
    signature=p0_problem_signature(payload)
    with P0_JOB_LOCK:
        entry=P0_RESULT_CACHE.get(signature)
        if entry and time.monotonic()-entry[0]<=1800:return entry[1]
    return None


def _p0_worker(job_id, payload):
    try:
        answer = optimize_p0_kits(payload)
        _remember_p0_result(answer)
        with P0_JOB_LOCK:
            if job_id in P0_JOBS:
                P0_JOBS[job_id].update(status='done', result=answer)
    except Exception as exc:
        app.logger.exception('P0 background computation failed')
        with P0_JOB_LOCK:
            if job_id in P0_JOBS:
                P0_JOBS[job_id].update(status='error', error=('P0計算中にサーバーエラーが発生しました。Renderログを確認してください。'))

@app.route('/api/p0-job', methods=['POST'])
def p0_job_start():
    if request.content_length and request.content_length > 250_000:
        return jsonify({'error':'P0の入力データが大きすぎます。'}), 413
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict):
        return jsonify({'error':'P0の入力データを確認してください。'}),400
    try:
        validate_city_selection(payload)
        clean_input(payload)  # fail fast on bad input, before creating a job
    except KitInputError as exc:
        return jsonify({'error':str(exc)}),422
    now=time.monotonic()
    with P0_JOB_LOCK:
        for jid in list(P0_JOBS):
            if P0_JOBS[jid]['status']!='working' and now-P0_JOBS[jid]['created_at']>1800:P0_JOBS.pop(jid,None)
        if sum(j['status']=='working' for j in P0_JOBS.values())>=1:
            return jsonify({'error':'別のP0計算を実行中です。完了後に再計算してください。'}),429
        job_id=uuid.uuid4().hex
        P0_JOBS[job_id]={'status':'working','created_at':now}
    threading.Thread(target=_p0_worker,args=(job_id,payload),daemon=True).start()
    return jsonify({'status':'working','jobId':job_id}),202

@app.route('/api/p0-job/<job_id>', methods=['GET'])
def p0_job_status(job_id):
    with P0_JOB_LOCK:
        job=P0_JOBS.get(job_id)
        if not job:return jsonify({'error':'計算結果を取得できません。サーバーの再起動を確認してください。'}),404
        return jsonify({**{k:v for k,v in job.items() if k not in ('created_at','exampleState','nextState','sharedResult','exampleKey','owner')},'elapsedSeconds':int(time.monotonic()-job['created_at'])})

P2_JOBS = {}
P2_JOB_LOCK = threading.RLock()
from example_jobs import ExampleJobs
EXAMPLE_JOBS = ExampleJobs(P2_JOBS,P2_JOB_LOCK)

def _p2_worker(job_id, payload):
    """MILP may take a long time; never run it in a proxy POST.

    Keep the whole calculation in one background job, not just Google mode.
    State lives inside one Gunicorn process; deploy with one gthread worker.
    """
    def progress(percent):
        with P2_JOB_LOCK:
            if job_id in P2_JOBS:
                P2_JOBS[job_id]['progress'] = int(percent)
    try:
        clean = clean_input(payload)
        cached_p0=_cached_p0_for(payload)
        if payload.get('travelTimeMode', 'osm') == 'google':
            progress(5)
            def matrix_progress(done, total):
                progress(5 + round(50 * done / max(1, total)))
            # Traffic matrix must use P2 representative points, not original
            # shelter coordinates (which remain the P0 fairness inputs).
            point_rows=[dict(row) for row in clean['rows']]
            points=payload.get('deliveryPoints')
            if points is not None:
                if not isinstance(points,list) or len(points)!=len(point_rows):
                    raise KitInputError('施設別の配送代表点データが不正です。')
                for row,dp in zip(point_rows,points):
                    if not isinstance(dp,dict):raise KitInputError('配送代表点データが不正です。')
                    try:latitude=float(dp['lat']);longitude=float(dp['lng'])
                    except (TypeError,ValueError,KeyError):raise KitInputError('配送代表点の座標が不正です。')
                    if not (33<latitude<36 and 134<longitude<138):raise KitInputError('配送代表点は有効な緯度経度で設定してください。')
                    row.update(lat=latitude,lng=longitude)
            nodes=HUBS + point_rows
            unique=[];lookup=[];known={}
            for node in nodes:
                key=(round(float(node['lat']),7),round(float(node['lng']),7))
                if key not in known:
                    known[key]=len(unique);unique.append(node)
                lookup.append(known[key])
            small_mat, note = road_time_matrix(unique, progress_callback=matrix_progress)
            road_mat=[[small_mat[lookup[i]][lookup[j]] for j in range(len(nodes))]
                      for i in range(len(nodes))] if small_mat is not None else None
            if road_mat is None:
                raise KitInputError('Google道路時間を取得できません：' + note)
            progress(60)
            result = optimize_p2_kit(payload, driving_matrix=road_mat,
                         matrix_source='google-routes-traffic-aware', matrix_note=note,
                         p0_result=cached_p0)
        elif payload.get('travelTimeMode','osm')=='osm':
            from suita_road_times import road_times
            progress(10)
            result=optimize_p2_kit(payload,driving_matrix=road_times(payload.get('deliveryPoints')),matrix_source='suita107-osm-20kmh',matrix_note='道路網距離（107代表点・想定速度20 km/h・交通規制未反映）',p0_result=cached_p0)
        else:
            progress(10)
            result = optimize_p2_kit(payload, driving_matrix=None,
                        matrix_source='manhattan-20kmh',
                        matrix_note='格子状距離による概算（想定速度20 km/h）',
                        p0_result=cached_p0)
        _remember_p0_result(result.get('p0'))
        with P2_JOB_LOCK:
            if job_id in P2_JOBS:
                P2_JOBS[job_id].update(status='done', result=result, progress=100)
    except KitInputError as error:
        with P2_JOB_LOCK:
            if job_id in P2_JOBS:
                P2_JOBS[job_id].update(status='error', error=str(error)[:500])
    except Exception:
        app.logger.exception('P2 background computation failed (job %s)', job_id)
        with P2_JOB_LOCK:
            if job_id in P2_JOBS:
                P2_JOBS[job_id].update(status='error',
                      error='P2の計算中に内部エラーが発生しました。Renderログの traceback を確認してください。')

@app.route('/api/p2-job/<job_id>')
def p2_job_status(job_id):
    with P2_JOB_LOCK:
        job=P2_JOBS.get(job_id)
        if not job:return jsonify({'error':'計算状態を取得できません。'}),404
        return jsonify({**{k:v for k,v in job.items() if k not in ('created_at','exampleState','nextState','sharedResult','exampleKey','owner')},'elapsedSeconds':int(time.monotonic()-job['created_at'])})


GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
BASE_DIR = Path(__file__).resolve().parent
# 単一の配分データ形式識別子。配分・配送の各画面で共通利用する。
ALLOCATION_SCHEMA_VERSION = "v34-rev32-selected-shelters"


def japan_date():
    now = datetime.now(timezone(timedelta(hours=9)))
    weekdays = ["月", "火", "水", "木", "金", "土", "日"]
    return f"{now.year}年{now.month}月{now.day}日（{weekdays[now.weekday()]}）"


@app.context_processor
def inject_common():
    return {"today": japan_date(), "allocation_schema_version": ALLOCATION_SCHEMA_VERSION}


@app.route("/")
def home():
    return render_template("home.html", active_page="home")


# 公開用の2ファイルは計算用データから独立して管理する。
# URLのファイル名はホワイトリストで制限し、任意のパスを参照させない。
PUBLIC_DATA_FILES = {
    'shelters': {
        'filename': '避難所データ.xlsx',
        'title': '避難所データ',
        'description': '避難所の名称・位置・収容人数・備蓄量をまとめたデータです。',
    },

}


def public_file_path(key):
    item = PUBLIC_DATA_FILES.get(key)
    if item is None:
        abort(404)
    path = BASE_DIR / 'public_data' / item['filename']
    if not path.is_file():
        abort(404)
    return path


@app.route('/data')
def public_data_page():
    return render_template('data.html', active_page='data', datasets=PUBLIC_DATA_FILES)


@app.route('/data/<key>/download')
def public_data_download(key):
    path = public_file_path(key)
    return send_file(path, as_attachment=True, download_name=path.name,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@lru_cache(maxsize=2)
def cached_public_sheets(key):
    return read_xlsx_sheets(public_file_path(key).read_bytes())


@app.route('/api/public-data/<key>')
def public_data_preview(key):
    public_file_path(key)
    try:
        sheets = cached_public_sheets(key)
    except ExcelReadError:
        app.logger.exception('Public data preview failed')
        return jsonify({'error': 'データを表示できません。Excelファイルをダウンロードしてご確認ください。'}), 500
    return jsonify({'sheets': sheets})


@app.route("/routes")
def routes_page():
    return render_template("routes.html", active_page="routes", api_key=GOOGLE_MAPS_API_KEY)


@app.route("/replenishment")
def replenishment_page():
    return render_template("replenishment.html", active_page="replenishment")

@app.route("/results")
def results_page():
    return render_template("results.html", active_page="results")


@app.route("/allocation")
def allocation():
    # 地域別想定人数・避難所台帳はプログラム内蔵の固定データ（利用者による変更なし）。
    regional = json.loads((BASE_DIR / "data" / "regional_population.json").read_text(encoding="utf-8"))
    # Load the bundled, authoritative 123-shelter roster at page render time.
    # No client-side Excel upload or override. The bundled 123-shelter roster
    # is authoritative; only delivery-confirmed stock changes are carried forward.
    default_roster = json.loads((BASE_DIR / "data" / "allocation_shelters.json").read_text(encoding="utf-8"))
    return render_template("allocation.html", active_page="allocation", api_key=GOOGLE_MAPS_API_KEY,
                           embedded_regions=regional["regions"], embedded_default_shelters=default_roster,
                           embedded_representatives=json.loads((BASE_DIR / "static" / "suita107_representatives.json").read_text(encoding="utf-8")),
                           embedded_hubs=json.loads((BASE_DIR / "data" / "hubs.json").read_text(encoding="utf-8")))


@app.route("/p0")
def p0_page():
    return render_template("p0.html", active_page="p0")

@app.route("/plan")
def plan():
    return redirect(url_for("allocation"), code=302)


@app.route('/api/nearby-straight-pairs',methods=['POST'])
def nearby_straight_pairs():
    if request.content_length and request.content_length>120_000:return jsonify({'error':'送信データが大きすぎます。'}),413
    payload=request.get_json(silent=True) or {}
    try:return jsonify(straight_pairs(payload.get('shelters'),payload.get('maxDistanceMeters',300)))
    except NearbyError as e:return jsonify({'error':str(e)}),422

@app.route('/api/map-diagnostics', methods=['GET'])
def map_diagnostics():
    # Do not return the API key or any portion of it.
    return jsonify({
      'appVersion':'v73-p2-async-units',
      'googleMapsJavaScriptKeyConfigured':bool(GOOGLE_MAPS_API_KEY.strip()),
      'mapsJavaScriptEnvironmentVariable':'GOOGLE_MAPS_API_KEY',
      'googleRoadsServerKeyConfigured':bool((os.environ.get('GOOGLE_ROADS_SERVER_API_KEY') or '').strip()),
      'mapsAuthenticationValidated':False,
      'requiredBrowserApi':'Maps JavaScript API',
      'expectedWebsiteOrigin':request.host_url.rstrip('/'),
      'configurationChecklist':['Google Cloudの同じプロジェクトで請求先を有効化','Maps JavaScript APIを有効化','GOOGLE_MAPS_API_KEYがHTTPリファラー制限のブラウザ用キーであることを確認','現在のRenderサイトを許可リファラーに登録'],
      'note':'Google Maps表示の認証・課金・URL制限はブラウザConsoleとGoogle Cloudで確認してください。'
    })

@app.route('/api/roads-diagnostics',methods=['GET'])
def roads_diagnostics():
    # Public diagnostics deliberately do not reveal API key values or prefixes.
    # Exact Google Cloud project ownership can only be checked by Google when
    # the request runs; the 403 error shows the project that rejected it.
    roads=bool(str(os.environ.get('GOOGLE_ROADS_SERVER_API_KEY') or '').strip())
    return jsonify({
        'appVersion':'v73-p2-async-units',
        'roadsKeyConfigured':roads,
        'keySource':'GOOGLE_ROADS_SERVER_API_KEY' if roads else 'NONE',
        'automaticRoutesKeyFallback':False,
        'renderCommit':str(os.environ.get('RENDER_GIT_COMMIT',''))[:8] or None,
        'message':('Roads API 呼び出しは GOOGLE_ROADS_SERVER_API_KEY のみを使用します。'
                   if roads else 'Render Environment に GOOGLE_ROADS_SERVER_API_KEY を設定してください。'),
    })

@app.route('/api/nearby-representative',methods=['POST'])
def nearby_representative():
    if request.content_length and request.content_length>150_000:return jsonify({'error':'送信データが大きすぎます。'}),413
    payload=request.get_json(silent=True) or {}
    try:return jsonify(centroid_representative(payload.get('members',[]),payload.get('shelters'),payload.get('pairs',[])))
    except NearbyError as e:return jsonify({'error':str(e)}),422
    except Exception:
        app.logger.exception('centroid representative failed')
        return jsonify({'error':'代表点を計算できませんでした。'}),500

@app.route("/api/default-shelters")
def default_shelters():
    path=BASE_DIR / "data" / "allocation_shelters.json"
    return jsonify({"version":"suita-shelters-20261105-v68","shelters":json.loads(path.read_text(encoding="utf-8"))})

@app.route("/api/default-hubs")
def default_hubs():
    hubs=json.loads((BASE_DIR / "data" / "hubs.json").read_text(encoding="utf-8"))
    for hub in hubs:
        if hub.get('lat') is None or hub.get('lng') is None:
            hub['lat']=34.7702
            hub['lng']=135.5361
    return jsonify({"hubs":hubs})

@app.route("/api/parse-excel", methods=["POST"])
def parse_excel():
    file = request.files.get("file")
    if file is None or not file.filename:
        return jsonify({"error": "Excelファイルを選択してください。"}), 400
    if not file.filename.lower().endswith(".xlsx"):
        return jsonify({"error": ".xlsx形式を選択してください。"}), 400
    try:
        sheets = read_xlsx_sheets(file.read(MAX_UPLOAD_BYTES + 1))
    except ExcelReadError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"sheets": sheets})


@app.route("/api/p1-optimize-joint", methods=["POST"])
def p1_optimize_joint():
    if request.content_length and request.content_length > 1_000_000:
        return jsonify({"error":"P1の入力データが大きすぎます。"}), 413
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict):
        return jsonify({"error":"P1の入力形式が不正です。"}),400
    try:
        result=optimize_joint_p1(
            payload.get("foodRows"),payload.get("waterRows"),
            payload.get("totalAvailableKg"),
            payload.get("rho"),payload.get("minDeliveryKg"),
            payload.get("remainingTrips"),payload.get("vehicles"),payload.get("targetRate"))
    except P1InputError as error:
        return jsonify({"error":str(error)}),400
    return jsonify(result)


@app.errorhandler(404)
@app.errorhandler(405)
@app.errorhandler(413)
@app.errorhandler(500)
def handle_http_error(exc):
    code=getattr(exc,'code',500)
    messages={404:'指定されたページまたは計算結果が見つかりません。',405:'この操作には対応していません。',413:'入力データが大きすぎます。',500:'サーバー内部でエラーが発生しました。再試行し、解決しない場合は管理者にお問い合わせください。'}
    message=messages.get(code,messages[500])
    if request.path.startswith('/api/'):
        return jsonify({'error':message}),code
    return render_template('error.html',active_page='',code=code,message=message),code

@app.route("/api/p0-kits", methods=["POST"])
@app.route("/api/p0-optimize", methods=["POST"])
def p0_optimize():
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict):
        return jsonify({'error':'P0の入力形式が不正です。'}),400
    try:
        validate_city_selection(payload)
        return jsonify(optimize_p0_kits(payload))
    except KitInputError as error:
        return jsonify({'error':str(error)}),422


@app.route('/api/rolling-simulate', methods=['POST'])
def rolling_simulate():
    """Simulation only: carry forward every scheduled delivery through round N."""
    if request.content_length and request.content_length>1_500_000:
        return jsonify({'error':'輸送計画データが大きすぎます。'}),413
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict) or not isinstance(payload.get('plan'),dict):
        return jsonify({'error':'計画データを確認してください。'}),422
    plan=payload['plan'];round_number=payload.get('round',1)
    try:
        # Preserve the existing first-round compatibility contract.
        if round_number == 1 and type(round_number) is int:
            shelters=plan.get('shelters')
            if not isinstance(shelters,list) or len(shelters)>200:
                raise ActualDeliveryError('避難所の計画データが不正です。')
            permitted=[0]*len(shelters)
            for route in plan.get('routes',[]):
                if route.get('round')!=1:continue
                for stop in route.get('stops',[]):
                    index,kits=stop.get('index'),stop.get('kits')
                    if type(index) is not int or index<0 or index>=len(permitted) or type(kits) is not int or kits<0:
                        raise ActualDeliveryError('計画内の施設番号・配送量を確認してください。')
                    permitted[index]+=kits
            result=confirm_round(plan,1,permitted)
            result['scenarioOnly'] = True
        else:
            result=simulate_through_round(plan,round_number)
        result['scenarioOnly'] = True
        return jsonify(result)
    except (ActualDeliveryError,TypeError,ValueError,KeyError,AttributeError) as exc:
        return jsonify({'error':str(exc)}),422


@app.route('/api/rolling-confirm', methods=['POST'])
def rolling_confirm():
    data=request.get_json(silent=True)
    if not isinstance(data,dict):return jsonify({'error':'実績データを確認してください。'}),400
    try:
        return jsonify(confirm_round(data.get('plan'),data.get('round'),data.get('actualKits'),data.get('actualMinutes')))
    except (ActualDeliveryError,TypeError,ValueError) as exc:
        return jsonify({'error':str(exc)}),422


@app.route("/api/p1-kits", methods=["POST"])
def p1_kits():
    payload = request.get_json(silent=True)
    try:
        validate_city_selection(payload)
        c = clean_input(payload)
        p1 = solve_p1(c)
    except KitInputError as e:
        return jsonify({"error": str(e)}), 422
    return jsonify({"allocations": p1['allocations'], "objectiveF1":p1['f1'],
                    "theta":p1['theta'],"aspirationProposal":p1.get('aspirationProposal'),"activeCount":p1['active'],
                    "mandatoryCount":p1['mandatory'],"model":"single_complete_kit_p1"})


@app.route("/api/p2-kits", methods=["POST"])
def p2_kits():
    """Accept a job quickly to avoid a gateway 502 during the internal P0 MILP.

    For both fixed speed and Google traffic, return 202 and poll /api/p2-job.
    Only one P2 job at a time to avoid Render memory exhaustion.
    """
    if request.content_length and request.content_length > 500_000:
        return jsonify({'error':'入力データが大きすぎます。'}),413
    payload=request.get_json(silent=True)
    if not isinstance(payload,dict):
        return jsonify({'error':'配送入力データを確認してください。'}),400
    try:
        validate_city_selection(payload)
        clean=clean_input(payload)
        if payload.get('roadMode','all')!='all':
            raise KitInputError('緊急交通路優先は現在未実装です。')
        mode=payload.get('travelTimeMode','fixed')
        if mode not in ('google','osm'):
            raise KitInputError('走行時間の計算方式が不正です。')
        if mode=='google':
            config=matrix_configuration(len(clean['rows']))
            if not config['ready']:
                raise KitInputError('Google交通情報モードは利用できません：'+config['reason'])
    except KitInputError as e:
        return jsonify({'error':str(e),'status':'input_or_feasibility_error'}),422
    with P0_JOB_LOCK:
        if any(j['status']=='working' for j in P0_JOBS.values()):
            return jsonify({'error':'P0計算中です。P0の完了後に配送経路を計算してください。'}),429
    now=time.monotonic()
    with P2_JOB_LOCK:
        for jid in list(P2_JOBS):
            if P2_JOBS[jid]['status']!='working' and now-P2_JOBS[jid]['created_at']>3600:
                P2_JOBS.pop(jid,None)
        if any(j['status']=='working' for j in P2_JOBS.values()):
            return jsonify({'error':'別のP2計算が進行中です。完了後に再計算してください。'}),429
        job_id=uuid.uuid4().hex
        P2_JOBS[job_id]={'status':'working','progress':0,'created_at':now}
    threading.Thread(target=_p2_worker,args=(job_id,payload),daemon=True).start()
    return jsonify({'status':'working','jobId':job_id,'progress':0}),202



@app.route('/model-validation')
def model_validation():
    mode=(BASE_DIR/'example_mode.txt').read_text(encoding='utf-8').strip()
    if mode not in ('interactive','reference','comparison'):
        app.logger.error('例題の表示方式が不正です。')
        return render_template('error.html', active_page='examples', code=500, message='例題の設定ファイルを確認してください。'), 500
    return redirect(url_for('matlab_comparison' if mode=='comparison' else ('reference_example' if mode=='reference' else 'interactive_example')))

@app.route('/transport-example')
def interactive_example():
    from example_excel import parse
    # Load the same Excel as the downloadable sample: no duplicated defaults.
    workbook = BASE_DIR / 'static' / 'transport_example_rev32_inputs.xlsx'
    values = parse(workbook.read_bytes())
    return render_template('transport_example.html', active_page='examples', example_defaults=values)

@app.route('/matlab-results')
def reference_example():
    # Legacy result URL points to the current Rev32 comparison instead of a stale Rev27 screen.
    return redirect(url_for('matlab_comparison'), code=302)

@app.route('/matlab-comparison')
def matlab_comparison():
    # Render settings only; results arrive after an explicit calculation request.
    return render_template('matlab_comparison.html', active_page='examples')

@app.route('/api/rev32-example-recalculate',methods=['POST'])
def rev32_example_recalculate():
    """Recompute the example for explicit operator inputs; never reuse a stale preset."""
    if request.content_length and request.content_length > 15_000:
        return jsonify({'error':'入力データが大きすぎます'}),413
    data=request.get_json(silent=True)
    if not isinstance(data,dict):return jsonify({'error':'入力形式を確認してください'}),422
    try:
        from example_workflow import defaults, num
        from rolling_rev32 import vector, reason
        gamma=data.get('gamma'); targets=data.get('targets')
        if not isinstance(gamma,list) or not isinstance(targets,list) or len(gamma)!=6 or len(targets)!=6:
            raise ValueError('避難所ごとの入力値を6件指定してください')
        gamma=[num(v,'緊急度',1,10) for v in gamma]
        targets=[num(v,'目標配分率',0,95)/100 for v in targets]
        delta=num(data.get('delta',.02),'配分の調整幅',0,.5)
        sigma=num(data.get('sigma',5),'立ち寄り作業時間',5,5,True)
        state=defaults('six')
        state['target']=targets[0]  # archive compatibility for common targets
        state['targets']=targets
        state['delta']=delta
        state['sigmaStop']=sigma
        state['compute']='fresh'
        state['strictRepresentative']=data.get('strictRepresentative',True) is True
        demand=vector(data.get('demand',[r['demand'] for r in state['shelters']]),'必要量',1,10000,True)
        initial=vector(data.get('initialStock',[0]*6),'初期備蓄量',0,10000,True)
        if reason(state['hubs'][0]['stock'],initial,demand,2,state['rounds'])=='no_active':
            raise ValueError('全避難所の必要量を充足しているため、追加配送は不要です')
        for row,value,d,stored in zip(state['shelters'],gamma,demand,initial):
            row.update(gamma=value,demand=d,received=stored,visited=bool(stored))
    except (TypeError,ValueError) as exc:
        return jsonify({'error':str(exc)}),422
    owner=data.get('clientId')
    if not isinstance(owner,str) or not 16<=len(owner)<=100:return jsonify({'error':'画面を再読み込みしてください'}),422
    state.pop('compute',None)
    result,code=EXAMPLE_JOBS.start('initial',state,owner)
    return jsonify(result),code


@app.route('/api/rev32-example-replan', methods=['POST'])
def rev32_example_replan():
    """Queue a genuine remaining-round MILP, not a preview-only message."""
    if request.content_length and request.content_length > 18_000:
        return jsonify({'error':'入力が大きすぎます'}),413
    data = request.get_json(silent=True)
    if not isinstance(data,dict):return jsonify({'error':'入力形式を確認してください'}),422
    try:
        from example_replan import build_replan_state
        state,meta=build_replan_state(data)
    except (TypeError,ValueError) as exc:
        return jsonify({'error':str(exc)}),422
    owner=data.get('clientId')
    if not isinstance(owner,str) or not 16<=len(owner)<=100:return jsonify({'error':'画面を再読み込みしてください'}),422
    result,code=EXAMPLE_JOBS.start('rolling',{'model':state,'meta':meta},owner)
    return jsonify(result),code

@app.route('/api/example-settle',methods=['POST'])
def example_settle():
    from rolling_rev32 import settle
    try:
        data=request.get_json(silent=True)
        if not isinstance(data,dict):raise ValueError('入力形式を確認してください')
        return jsonify(settle(data))
    except (ValueError,TypeError,KeyError) as exc:return jsonify({'error':str(exc)}),422

@app.route('/api/example-ex-post',methods=['POST'])
def example_ex_post():
    from rolling_rev32 import ex_post,vector
    try:
        data=request.get_json(silent=True)
        history=data['history'];demand=vector(data['demand'],'需要',1,10000,True);targets=vector(data['targets'],'目標配分率',0,.99999999999);gamma=vector(data['gamma'],'緊急度',1,100)
        if not isinstance(history,list) or len(history)>3:raise ValueError('配送履歴を確認してください')
        for h,r in enumerate(history,1):
            if r['round']!=h:raise ValueError('配送回を確認してください')
            r['qty']=vector(r['qty'],'実配送量',0,10000,True)
            from example_workflow import num
            r['minutes']=num(r['minutes'],'実所要時間',0,100000)
        from example_workflow import num
        initial=vector(data.get('initialStock',[0]*6),'初期備蓄量',0,10000,True)
        return jsonify(ex_post(history,demand,targets,gamma,num(data['stock'],'在庫',0,10000,True),num(data['fleet'],'車両数',1,10,True),initial_stock=initial))
    except (ValueError,TypeError,KeyError) as exc:return jsonify({'error':str(exc)}),422

@app.route('/api/example-job/<job_id>/cancel',methods=['POST'])
def example_job_cancel(job_id):
    data=request.get_json(silent=True) or {}
    result,code=EXAMPLE_JOBS.cancel(job_id,data.get('clientId'))
    return jsonify(result),code

@app.route('/rev27-lab')
def rev27_lab():
    """旧URLの互換リンク。"""
    return redirect(url_for('model_validation'), code=302)

# The small example uses a dedicated rev32 MILP or an explicitly labelled exact-input archive.
@app.route('/api/transport-example/import', methods=['POST'])
def example_excel_import():
    from example_excel import parse, ExampleExcelError
    from example_workflow import config
    f=request.files.get('file')
    if not f or not f.filename.lower().endswith('.xlsx'):
        return jsonify({'error':'指定テンプレートの.xlsxファイルを選択してください。'}),400
    try:
        vals=parse(f.read(2_000_001))
        config(vals)  # evaluate the actual solver adapter's constraints before accepting the file
        return jsonify({'settings':vals})
    except (ExampleExcelError,ValueError) as e:
        return jsonify({'error':str(e)}),422

@app.route('/api/transport-example/plan', methods=['POST'])
def transport_example_start():
    from example_workflow import config, solve
    if request.content_length and request.content_length>100_000:return jsonify({'error':'入力データが大きすぎます。'}),413
    data=request.get_json(silent=True)
    if not isinstance(data,dict):return jsonify({'error':'入力形式が不正です。'}),422
    try:
        previous=None
        if data.get('previousJob'):
            with P2_JOB_LOCK:
                prev=P2_JOBS.get(data['previousJob'])
                if not prev or not prev.get('nextState'):raise ValueError('配送実績の記録がありません。初期化してください。')
                previous=prev['nextState']
        state=config(data,previous)
    except ValueError as e:return jsonify({'error':str(e)}),422
    except (TypeError,KeyError):return jsonify({'error':'入力項目を確認してください。'}),422
    with P2_JOB_LOCK:
        now=time.monotonic()
        for jid in list(P2_JOBS):
            if P2_JOBS[jid]['status']!='working' and now-P2_JOBS[jid]['created_at']>3600:P2_JOBS.pop(jid,None)
        if any(j['status']=='working' for j in P2_JOBS.values()):return jsonify({'error':'別の計算が進行中です。'}),429
        job_id=uuid.uuid4().hex
        P2_JOBS[job_id]={'status':'working','created_at':now,'progress':0,'exampleState':state}
    def work():
        try:
            result,raw=solve(state,return_raw=True)
            with P2_JOB_LOCK:P2_JOBS[job_id].update(status='done',result=result,sharedResult=raw,progress=100)
        except (ValueError, TimeoutError) as exc:
            app.logger.warning('例題の計算を終了しました：%s',exc)
            message=str(exc) if any('ぁ'<=ch<='龯' for ch in str(exc)) else '指定条件の計算を完了できませんでした。入力条件を確認してください。'
            with P2_JOB_LOCK:P2_JOBS[job_id].update(status='error',error=message[:300])
        except Exception:
            app.logger.exception('例題の計算中に内部エラーが発生しました。')
            with P2_JOB_LOCK:P2_JOBS[job_id].update(status='error',error='計算中に内部エラーが発生しました。管理者にお問い合わせください。')
    threading.Thread(target=work,daemon=True).start()
    return jsonify({'jobId':job_id,'status':'working'}),202

@app.route('/api/transport-example/advance',methods=['POST'])
def example_advance():
    from example_workflow import advance
    if request.content_length and request.content_length>100_000:return jsonify({'error':'入力データが大きすぎます。'}),413
    body=request.get_json(silent=True)
    if not isinstance(body,dict):return jsonify({'error':'入力形式が不正です。'}),422
    if not isinstance(body.get('jobId'),str) or 'id' not in body:return jsonify({'error':'計算結果と選択した計画を確認してください。'}),422
    try:
        with P2_JOB_LOCK:
            job=P2_JOBS.get(body['jobId'])
            if not job or job['status']!='done' or 'exampleState' not in job:raise ValueError('例題の計算結果がありません。')
            if job.get('nextState') is not None:raise ValueError('この配送回は確定済みです。')
            state=advance(job['exampleState'],job['result'],body,job['sharedResult'])
            job['nextState']=state
        return jsonify(state)
    except ValueError as e:return jsonify({'error':str(e)}),422
    except (TypeError,KeyError):return jsonify({'error':'入力項目を確認してください。'}),422

@app.route('/api/transport-example/replenish',methods=['POST'])
def example_replenish():
    from example_workflow import replenish
    if request.content_length and request.content_length>100_000:return jsonify({'error':'入力データが大きすぎます。'}),413
    body=request.get_json(silent=True)
    if not isinstance(body,dict) or not isinstance(body.get('jobId'),str):return jsonify({'error':'配送実績を確認してください。'}),422
    try:
        with P2_JOB_LOCK:
            job=P2_JOBS.get(body['jobId'])
            if not job or job.get('nextState') is None:raise ValueError('確定済みの配送実績がありません。')
            if job.get('replenishmentFinalized'):raise ValueError('追加補給は反映済みです。')
            changed=replenish(job['nextState'],body)
            job['nextState']=changed
            job['replenishmentFinalized']=True
        return jsonify(changed)
    except ValueError as e:return jsonify({'error':str(e)}),422
    except (TypeError,KeyError):return jsonify({'error':'入力項目を確認してください。'}),422


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
