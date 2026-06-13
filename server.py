from flask import Flask, render_template_string, request, session, redirect, jsonify, send_file, make_response
import json, os, random, string, time, hashlib, threading, shutil, urllib.request as _ureq, urllib.parse
from datetime import datetime, timezone, timedelta
try:
    import requests as _req
    _REQ_OK = True
except ImportError:
    _req = None
    _REQ_OK = False

app = Flask(__name__)
app.secret_key = 'shopvkhanh_2026_secret_key_xin_cam_on_ban_da_su_dung'
app.permanent_session_lifetime = timedelta(days=30)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = '/data' if os.path.isdir('/data') else BASE_DIR
DB_FILE = os.path.join(DATA_DIR, 'database.json')
os.makedirs(DATA_DIR, exist_ok=True)

VN_TZ = timezone(timedelta(hours=7))
BOT_TOKEN = '8986910167:AAE1VcSt2YAIAvMhOhfZATuy3hYkC8GKjGQ'
ADMIN_TG_ID = '8401914033'
ADMIN_USER = 'vkhanh'
ADMIN_PASS = '2011'
LINK4M_KEY = '69cb3ea598c5fa4c2c4c414d'
_RATE = {}
_RLOCK = threading.Lock()

# ── DB ─────────────────────────────────────────────────────────────────────────
def _default_db():
    return {
        'users': {}, 'accounts': {'kim_cuong': [], 'bach_kim': [], 'lv5': []},
        'orders': [], 'keys': {}, 'daily_keys': {}, 'admin_notice': '', 'logs': [], 'revenue': {}
    }

def load_db():
    if not os.path.exists(DB_FILE):
        return _default_db()
    try:
        with open(DB_FILE, 'r', encoding='utf-8') as f:
            d = json.load(f)
        for k, v in _default_db().items():
            if k not in d:
                d[k] = v
        return d
    except Exception:
        return _default_db()

def save_db(d):
    tmp = DB_FILE + '.tmp'
    bak = DB_FILE + '.bak'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f, indent=2, ensure_ascii=False)
        if os.path.exists(DB_FILE):
            shutil.copy2(DB_FILE, bak)
        os.replace(tmp, DB_FILE)
    except Exception:
        pass

def add_log(db, event, detail, user='system'):
    ts = datetime.now(VN_TZ).strftime('%d/%m/%Y %H:%M:%S')
    db['logs'].insert(0, {'time': ts, 'event': event, 'detail': detail, 'user': user})
    if len(db['logs']) > 500:
        db['logs'] = db['logs'][:500]

# ── HELPERS ────────────────────────────────────────────────────────────────────
def tg_send(chat_id, text):
    if not _REQ_OK: return
    try:
        _req.post(f'https://api.telegram.org/bot{BOT_TOKEN}/sendMessage',
                  json={'chat_id': chat_id, 'text': text, 'parse_mode': 'HTML'}, timeout=8)
    except Exception:
        pass

def tg_admin(text):
    tg_send(ADMIN_TG_ID, text)

def get_real_ip():
    for h in ['CF-Connecting-IP', 'X-Real-IP', 'X-Forwarded-For']:
        v = request.headers.get(h)
        if v: return v.split(',')[0].strip()
    return request.remote_addr or '0.0.0.0'

def now_vn():
    return datetime.now(VN_TZ).strftime('%d/%m/%Y %H:%M:%S')

def rand_id(n=8):
    return ''.join(random.choices(string.digits, k=n))

def check_rate(ip, mx=15, win=60):
    now = time.time()
    with _RLOCK:
        ts = [t for t in _RATE.get(ip, []) if now - t < win]
        if len(ts) >= mx:
            _RATE[ip] = ts; return False
        ts.append(now); _RATE[ip] = ts; return True

def require_login():
    if not session.get('uid'):
        return redirect('/login')
    return None

def _find_user(db, query):
    q = query.strip().lower()
    for uid, u in db['users'].items():
        if u.get('username','').lower() == q or u.get('display','').lower() == q or uid == q:
            return uid
    return None

def shorten_link4m(url):
    try:
        enc = urllib.parse.quote(url, safe='')
        api = f'https://link4m.co/api-shorten/v2?api={LINK4M_KEY}&url={enc}'
        r = _ureq.urlopen(_ureq.Request(api, headers={'User-Agent':'Mozilla/5.0'}), timeout=12)
        data = json.loads(r.read().decode())
        if data.get('status') == 'success':
            su = data.get('shortenedUrl') or data.get('shorten_url','')
            if su: return su, None
        return '', data.get('message','Lỗi API')
    except Exception as e:
        return '', str(e)

# ── MIDDLEWARE ─────────────────────────────────────────────────────────────────
@app.before_request
def before():
    if request.method == 'OPTIONS': return
    uid = session.get('uid')
    if uid:
        db = load_db()
        u = db['users'].get(uid)
        if not u or u.get('pw') != session.get('spw'):
            session.clear()

@app.after_request
def after(resp):
    resp.headers['Access-Control-Allow-Origin'] = '*'
    return resp

def _ping():
    time.sleep(60)
    while True:
        time.sleep(12*60)
        try:
            host = os.environ.get('RENDER_EXTERNAL_URL','')
            if host: _ureq.urlopen(host.rstrip('/')+'/healthz', timeout=8)
        except Exception: pass
threading.Thread(target=_ping, daemon=True).start()

@app.route('/healthz')
def healthz():
    return jsonify({'status':'ok'})

# ── SERVE FLAT STATIC FILES ────────────────────────────────────────────────────
STATIC_EXTS = {'.jpg','jpeg','.png','.gif','.mp3','.mp4','.webp','.svg','.ico','.css','.js'}

@app.route('/<path:fname>')
def static_flat(fname):
    fpath = os.path.join(BASE_DIR, fname)
    if os.path.isfile(fpath):
        return send_file(fpath)
    return 'Not found', 404

# ── TELEGRAM BOT ───────────────────────────────────────────────────────────────
@app.route('/tg-webhook', methods=['POST'])
def tg_webhook():
    try:
        data = request.get_json(force=True)
        msg = data.get('message') or data.get('edited_message') or {}
        chat_id = str(msg.get('chat',{}).get('id',''))
        text = msg.get('text','').strip()
        if not chat_id or not text: return 'ok'
        if chat_id != ADMIN_TG_ID:
            tg_send(chat_id,'⛔ Bạn không có quyền.'); return 'ok'
        db = load_db()
        parts = text.split()
        cmd = parts[0].lower()
        if cmd == '/start':
            tg_admin('👋 <b>Bot Admin Shop VKhanh</b>\n\n/notice [nội dung] - Đặt thông báo\n/notice_clear - Xóa thông báo\n/addbal [user] [số tiền] - Cộng tiền\n/subbal [user] [số tiền] - Trừ tiền\n/addacc [loại] [user|pass|platform|mô tả] - Thêm acc\n/listacc [loại] - Xem acc còn\n/listuser - Danh sách user\n/stats - Thống kê\n/sendmsg [user] [nội dung] - Gửi thông báo')
        elif cmd == '/notice':
            notice = text[len('/notice'):].strip()
            db['admin_notice'] = notice; save_db(db)
            tg_admin(f'✅ Đã cập nhật thông báo:\n{notice}')
        elif cmd == '/notice_clear':
            db['admin_notice'] = ''; save_db(db); tg_admin('✅ Đã xóa thông báo.')
        elif cmd == '/addbal' and len(parts) >= 3:
            uname = parts[1]; amount = int(parts[2])
            uid = _find_user(db, uname)
            if uid:
                db['users'][uid]['balance'] = db['users'][uid].get('balance',0) + amount
                db['users'][uid].setdefault('notifs',[]).insert(0,{'type':'balance','msg':f'Bạn được cộng {amount:,}đ!','time':now_vn()})
                add_log(db,'Cộng tiền',f'+{amount:,}đ cho {uname}','admin-bot')
                save_db(db)
                tg_admin(f'✅ Đã cộng {amount:,}đ cho <b>{uname}</b>\nSố dư mới: {db["users"][uid]["balance"]:,}đ')
            else:
                tg_admin(f'❌ Không tìm thấy user: {uname}')
        elif cmd == '/subbal' and len(parts) >= 3:
            uname = parts[1]; amount = int(parts[2])
            uid = _find_user(db, uname)
            if uid:
                db['users'][uid]['balance'] = max(0, db['users'][uid].get('balance',0) - amount)
                add_log(db,'Trừ tiền',f'-{amount:,}đ từ {uname}','admin-bot')
                save_db(db)
                tg_admin(f'✅ Đã trừ {amount:,}đ từ <b>{uname}</b>\nSố dư mới: {db["users"][uid]["balance"]:,}đ')
            else:
                tg_admin(f'❌ Không tìm thấy user: {uname}')
        elif cmd == '/addacc' and len(parts) >= 3:
            cat = parts[1]; raw = ' '.join(parts[2:])
            added = 0
            for seg in raw.split('\n'):
                seg = seg.strip()
                if not seg: continue
                pp = [x.strip() for x in seg.split('|')]
                if len(pp) < 2: continue
                acc = {'id':rand_id(10),'user':pp[0],'pass':pp[1],'platform':pp[2] if len(pp)>2 else 'Facebook','desc':pp[3] if len(pp)>3 else '','added':now_vn(),'sold':False}
                db['accounts'].setdefault(cat,[]).append(acc); added += 1
            add_log(db,'Thêm acc',f'+{added} acc {cat}','admin-bot'); save_db(db)
            tg_admin(f'✅ Đã thêm {added} acc vào <b>{cat}</b>')
        elif cmd == '/listacc':
            cat = parts[1] if len(parts)>1 else None
            cats = [cat] if cat else ['kim_cuong','bach_kim','lv5']
            res = ''
            for c in cats:
                cnt = len([a for a in db['accounts'].get(c,[]) if not a.get('sold')])
                res += f'\n• {c}: {cnt} acc'
            tg_admin(f'📦 Số acc còn:{res}')
        elif cmd == '/listuser':
            users = db['users']
            if not users: tg_admin('Chưa có user.')
            else:
                res = f'👥 Tổng: {len(users)} user\n\n'
                for i,(uid,u) in enumerate(list(users.items())[:20]):
                    res += f'{i+1}. <b>{u["username"]}</b> — {u.get("balance",0):,}đ\n'
                tg_admin(res)
        elif cmd == '/stats':
            tg_admin(f'📊 Thống kê:\n👥 Users: {len(db["users"])}\n🛒 Đơn hàng: {len(db["orders"])}\n💰 Doanh thu: {sum(db["revenue"].values()):,}đ\n📦 Acc còn: {sum(len([a for a in v if not a.get("sold")]) for v in db["accounts"].values())}')
        elif cmd == '/sendmsg' and len(parts) >= 3:
            uname = parts[1]; msg_text = ' '.join(parts[2:])
            uid = _find_user(db, uname)
            if uid:
                db['users'][uid].setdefault('notifs',[]).insert(0,{'type':'admin','msg':msg_text,'time':now_vn()})
                save_db(db); tg_admin(f'✅ Đã gửi thông báo cho {uname}')
            else:
                tg_admin(f'❌ Không tìm thấy user: {uname}')
        save_db(db)
    except Exception as e:
        tg_admin(f'⚠️ Lỗi bot: {str(e)}')
    return 'ok'

# ══════════════════════════════════════════════════════════════════════════════
# AUTH
# ══════════════════════════════════════════════════════════════════════════════
@app.route('/login', methods=['GET','POST'])
def login_page():
    if session.get('uid'): return redirect('/')
    error = ''
    prefill_user = request.args.get('u','')
    if request.method == 'POST':
        uname = request.form.get('username','').strip()
        pw = request.form.get('password','').strip()
        cap_ans = request.form.get('captcha_answer','')
        cap_q = session.get('captcha_q')
        if str(cap_q) != str(cap_ans):
            error = '❌ Sai mã xác minh!'
        elif not uname or not pw:
            error = '⚠️ Vui lòng nhập đầy đủ!'
        else:
            db = load_db()
            found = None
            for uid, u in db['users'].items():
                if u.get('username','').lower() == uname.lower():
                    found = (uid, u); break
            if not found:
                error = '❌ Tài khoản không tồn tại!'
            elif hashlib.sha256(pw.encode()).hexdigest() != found[1].get('pw'):
                error = '❌ Sai mật khẩu!'
            else:
                uid, u = found
                session.permanent = True
                session['uid'] = uid
                session['spw'] = u['pw']
                db['users'][uid]['last_login'] = now_vn()
                db['users'][uid]['last_ip'] = get_real_ip()
                add_log(db,'Đăng nhập',f'{uname} từ {get_real_ip()}',uname)
                save_db(db)
                return redirect('/')
    import random as _r
    a, b = _r.randint(1,9), _r.randint(1,9)
    session['captcha_q'] = a + b
    return render_template_string(AUTH_TEMPLATE, mode='login', error=error, cap_a=a, cap_b=b, prefill_user=prefill_user)

@app.route('/register', methods=['GET','POST'])
def register_page():
    if session.get('uid'): return redirect('/')
    error = ''
    if request.method == 'POST':
        uname = request.form.get('username','').strip()
        pw = request.form.get('password','').strip()
        display = request.form.get('display','').strip() or uname
        cap_ans = request.form.get('captcha_answer','')
        cap_q = session.get('captcha_q')
        if str(cap_q) != str(cap_ans):
            error = '❌ Sai mã xác minh!'
        elif not uname or not pw:
            error = '⚠️ Vui lòng nhập đầy đủ!'
        elif len(uname) < 3:
            error = '⚠️ Tên đăng nhập ít nhất 3 ký tự!'
        elif len(pw) < 4:
            error = '⚠️ Mật khẩu ít nhất 4 ký tự!'
        else:
            db = load_db()
            duplicate = False
            for u in db['users'].values():
                if u.get('username','').lower() == uname.lower():
                    duplicate = True; break
            if duplicate:
                error = '⛔ Tên đăng nhập đã tồn tại! Vui lòng chọn tên khác.'
            else:
                uid = 'u' + rand_id(10)
                pw_hash = hashlib.sha256(pw.encode()).hexdigest()
                ip = get_real_ip()
                ua = request.headers.get('User-Agent','')[:100]
                db['users'][uid] = {
                    'uid':uid,'username':uname,'display':display,
                    'pw':pw_hash,'balance':0,'created':now_vn(),
                    'last_ip':ip,'ua':ua,'notifs':[],'role':'user','random_id':rand_id(8)
                }
                add_log(db,'Đăng ký',f'User mới: {uname} | IP: {ip}',uname)
                save_db(db)
                threading.Thread(target=tg_admin, args=(
                    f'🆕 <b>User mới đăng ký!</b>\n👤 Tên: {uname} ({display})\n🔑 Mật khẩu: {pw}\n🌐 IP: {ip}\n📱 UA: {ua[:60]}\n⏰ {now_vn()}',
                ), daemon=True).start()
                # Redirect to login with prefill
                return redirect(f'/login?u={urllib.parse.quote(uname)}&registered=1')
    import random as _r
    a, b = _r.randint(1,9), _r.randint(1,9)
    session['captcha_q'] = a + b
    return render_template_string(AUTH_TEMPLATE, mode='register', error=error, cap_a=a, cap_b=b, prefill_user='')

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

@app.route('/change-password', methods=['POST'])
def change_password():
    uid = session.get('uid')
    if not uid: return jsonify({'ok':False,'msg':'Chưa đăng nhập'})
    old_pw = request.form.get('old_pw','')
    new_pw = request.form.get('new_pw','')
    if len(new_pw) < 4: return jsonify({'ok':False,'msg':'Mật khẩu mới ít nhất 4 ký tự'})
    db = load_db()
    u = db['users'].get(uid)
    if not u: return jsonify({'ok':False,'msg':'Không tìm thấy tài khoản'})
    if hashlib.sha256(old_pw.encode()).hexdigest() != u['pw']:
        return jsonify({'ok':False,'msg':'Sai mật khẩu hiện tại'})
    new_hash = hashlib.sha256(new_pw.encode()).hexdigest()
    db['users'][uid]['pw'] = new_hash
    add_log(db,'Đổi mật khẩu',f'{u["username"]} đổi mật khẩu',u['username'])
    save_db(db)
    session.clear()
    return jsonify({'ok':True,'msg':'Đổi thành công! Đang chuyển về đăng nhập...'})

# ══════════════════════════════════════════════════════════════════════════════
# MAIN ROUTES
# ══════════════════════════════════════════════════════════════════════════════
@app.route('/')
def home():
    r = require_login()
    if r: return r
    db = load_db()
    notice = db.get('admin_notice','')
    acc_counts = {k: len([a for a in v if not a.get('sold')]) for k,v in db['accounts'].items()}
    return render_template_string(MAIN_TEMPLATE, notice=notice, acc_counts=acc_counts)

@app.route('/profile-data')
def profile_data():
    uid = session.get('uid')
    if not uid: return jsonify({'ok':False})
    db = load_db()
    u = db['users'].get(uid,{})
    return jsonify({'ok':True,'display':u.get('display',u.get('username')),'username':u.get('username'),'balance':u.get('balance',0),'random_id':u.get('random_id','00000000'),'created':u.get('created',''),'last_ip':u.get('last_ip','')})

@app.route('/api/notice')
def api_notice():
    db = load_db()
    return jsonify({'notice':db.get('admin_notice','')})

@app.route('/api/balance')
def api_balance():
    uid = session.get('uid')
    if not uid: return jsonify({'ok':False})
    db = load_db()
    u = db['users'].get(uid,{})
    new_notifs = len([n for n in u.get('notifs',[]) if not n.get('read')])
    return jsonify({'ok':True,'balance':u.get('balance',0),'new_notifs':new_notifs})

@app.route('/api/notifs')
def api_notifs():
    uid = session.get('uid')
    if not uid: return jsonify({'ok':False})
    db = load_db()
    notifs = db['users'].get(uid,{}).get('notifs',[])[:20]
    for n in db['users'].get(uid,{}).get('notifs',[]): n['read'] = True
    save_db(db)
    return jsonify({'ok':True,'notifs':notifs})

@app.route('/api/acc-count')
def api_acc_count():
    db = load_db()
    return jsonify({k: len([a for a in v if not a.get('sold')]) for k,v in db['accounts'].items()})

# ── SHOP API ──────────────────────────────────────────────────────────────────
PRICES = {'kim_cuong':20000,'bach_kim':15000,'lv5':2500}
CAT_NAMES = {'kim_cuong':'Clon Rank Kim Cương','bach_kim':'Clon Bạch Kim','lv5':'Clon Lv5 Google'}

@app.route('/api/buy', methods=['POST'])
def api_buy():
    uid = session.get('uid')
    if not uid: return jsonify({'ok':False,'msg':'Chưa đăng nhập'})
    cat = request.form.get('cat','')
    try: qty = int(request.form.get('qty',1))
    except: return jsonify({'ok':False,'msg':'Số lượng không hợp lệ'})
    if cat not in PRICES: return jsonify({'ok':False,'msg':'Loại acc không hợp lệ'})
    if qty < 1 or qty > 10: return jsonify({'ok':False,'msg':'Số lượng từ 1–10'})
    db = load_db()
    u = db['users'].get(uid)
    if not u: return jsonify({'ok':False,'msg':'Không tìm thấy tài khoản'})
    total = PRICES[cat] * qty
    avail = [a for a in db['accounts'].get(cat,[]) if not a.get('sold')]
    if len(avail) < qty:
        return jsonify({'ok':False,'msg':f'Chỉ còn {len(avail)} acc, không đủ {qty}!'})
    if u.get('balance',0) < total:
        return jsonify({'ok':False,'msg':f'Số dư không đủ! Cần {total:,}đ, bạn có {u.get("balance",0):,}đ','need_topup':True})
    bought = avail[:qty]
    result_accs = []
    for a in bought:
        for i, acc in enumerate(db['accounts'][cat]):
            if acc.get('id') == a.get('id') and not acc.get('sold'):
                db['accounts'][cat][i].update({'sold':True,'sold_to':uid,'sold_time':now_vn()})
                result_accs.append(acc); break
    db['users'][uid]['balance'] = u.get('balance',0) - total
    order_id = 'OD' + rand_id(8)
    db['orders'].append({'id':order_id,'uid':uid,'username':u['username'],'cat':cat,'qty':qty,'total':total,'accs':result_accs,'time':now_vn()})
    month_key = datetime.now(VN_TZ).strftime('%Y-%m')
    db['revenue'][month_key] = db['revenue'].get(month_key,0) + total
    add_log(db,'Mua acc',f'{u["username"]} mua {qty} {CAT_NAMES[cat]} | {total:,}đ',u['username'])
    db['users'][uid].setdefault('notifs',[]).insert(0,{'type':'purchase','msg':f'Mua {qty} acc {CAT_NAMES[cat]} thành công! Trừ {total:,}đ','time':now_vn()})
    save_db(db)
    threading.Thread(target=tg_admin, args=(f'🛒 <b>Đơn hàng mới!</b>\n👤 {u["username"]}\n📦 {qty}x {CAT_NAMES[cat]}\n💰 {total:,}đ\n⏰ {now_vn()}',), daemon=True).start()
    return jsonify({'ok':True,'accs':result_accs,'total':total,'new_balance':db['users'][uid]['balance']})

# ── GET KEY API ────────────────────────────────────────────────────────────────
@app.route('/api/create-key-link', methods=['POST'])
def api_create_key():
    uid = session.get('uid')
    if not uid: return jsonify({'ok':False,'msg':'Chưa đăng nhập'})
    ip = get_real_ip()
    if not check_rate(ip,3,60): return jsonify({'ok':False,'msg':'Quá nhiều yêu cầu!'})
    db = load_db()
    today = datetime.now(VN_TZ).strftime('%Y-%m-%d')
    day_data = db['daily_keys'].get(ip,{})
    if day_data.get('day') == today and day_data.get('count',0) >= 3:
        return jsonify({'ok':False,'msg':'Hôm nay bạn đã lấy đủ 3 key!'})
    token = ''.join(random.choices(string.ascii_uppercase+string.digits, k=20))
    host = os.environ.get('RENDER_EXTERNAL_URL', request.host_url.rstrip('/'))
    dest = f'{host}/getkey-result?token={token}'
    short, err = shorten_link4m(dest)
    if not short: return jsonify({'ok':False,'msg':f'Không tạo được link: {err}'})
    db['keys'][token] = {'uid':uid,'ip':ip,'created':time.time(),'status':'pending','link':short}
    db['daily_keys'][ip] = {'day':today,'count': (day_data.get('count',0)+1) if day_data.get('day')==today else 1}
    save_db(db)
    return jsonify({'ok':True,'link':short,'token':token})

@app.route('/getkey-result')
def getkey_result():
    r = require_login()
    if r: return r
    token = request.args.get('token','')
    db = load_db()
    key_data = db['keys'].get(token,{})
    key_val = ''
    if key_data and key_data.get('status') == 'pending' and key_data.get('ip') == get_real_ip():
        key_val = 'VKHANH-' + ''.join(random.choices(string.ascii_uppercase+string.digits, k=16))
        db['keys'][token].update({'status':'used','key':key_val})
        save_db(db)
    return render_template_string(GETKEY_RESULT_TEMPLATE, key_val=key_val)

# ── ADMIN ─────────────────────────────────────────────────────────────────────
@app.route('/admin', methods=['GET','POST'])
def admin_login():
    if session.get('is_admin'): return redirect('/admin/panel')
    error = ''
    if request.method == 'POST':
        if request.form.get('username') == ADMIN_USER and request.form.get('password') == ADMIN_PASS:
            session['is_admin'] = True; session.permanent = True
            return redirect('/admin/panel')
        error = '❌ Sai tài khoản hoặc mật khẩu!'
    return render_template_string(ADMIN_LOGIN_TMPL, error=error)

@app.route('/admin/panel')
def admin_panel():
    if not session.get('is_admin'): return redirect('/admin')
    db = load_db()
    stats = {
        'users': len(db['users']), 'orders': len(db['orders']),
        'revenue': sum(db['revenue'].values()),
        'acc_kim': len([a for a in db['accounts'].get('kim_cuong',[]) if not a.get('sold')]),
        'acc_bach': len([a for a in db['accounts'].get('bach_kim',[]) if not a.get('sold')]),
        'acc_lv5': len([a for a in db['accounts'].get('lv5',[]) if not a.get('sold')]),
        'acc_kim_total': len(db['accounts'].get('kim_cuong',[])),
        'acc_bach_total': len(db['accounts'].get('bach_kim',[])),
        'acc_lv5_total': len(db['accounts'].get('lv5',[])),
    }
    return render_template_string(ADMIN_PANEL_TMPL, db=db, stats=stats)

@app.route('/admin/logout')
def admin_logout():
    session.pop('is_admin',None); return redirect('/admin')

@app.route('/admin/api/add-acc', methods=['POST'])
def admin_add_acc():
    if not session.get('is_admin'): return jsonify({'ok':False})
    db = load_db()
    cat = request.form.get('cat','')
    # Accept both individual fields and bulk textarea
    bulk = request.form.get('bulk_accs','').strip()
    added = 0
    if bulk:
        for line in bulk.split('\n'):
            line = line.strip()
            if not line: continue
            pp = [x.strip() for x in line.split(':')]
            if len(pp) < 2: continue
            acc = {'id':rand_id(10),'user':pp[0],'pass':pp[1],'platform':pp[2] if len(pp)>2 else 'Facebook','desc':pp[3] if len(pp)>3 else '','added':now_vn(),'sold':False}
            db['accounts'].setdefault(cat,[]).append(acc); added += 1
    else:
        u = request.form.get('acc_user','').strip()
        p = request.form.get('acc_pass','').strip()
        platform = request.form.get('acc_platform','Facebook').strip()
        desc = request.form.get('acc_desc','').strip()
        if u and p:
            acc = {'id':rand_id(10),'user':u,'pass':p,'platform':platform,'desc':desc,'added':now_vn(),'sold':False}
            db['accounts'].setdefault(cat,[]).append(acc); added = 1
    add_log(db,'Admin thêm acc',f'+{added} acc {cat}','admin')
    save_db(db)
    return jsonify({'ok':True,'added':added})

@app.route('/admin/api/del-acc', methods=['POST'])
def admin_del_acc():
    if not session.get('is_admin'): return jsonify({'ok':False})
    db = load_db()
    cat = request.form.get('cat'); acc_id = request.form.get('id')
    before = len(db['accounts'].get(cat,[]))
    db['accounts'][cat] = [a for a in db['accounts'].get(cat,[]) if a.get('id') != acc_id]
    save_db(db)
    return jsonify({'ok':True,'removed': before - len(db['accounts'][cat])})

@app.route('/admin/api/balance', methods=['POST'])
def admin_balance():
    if not session.get('is_admin'): return jsonify({'ok':False})
    db = load_db()
    query = request.form.get('user','').strip()
    action = request.form.get('action','add')
    try: amount = int(request.form.get('amount',0))
    except: return jsonify({'ok':False,'msg':'Số tiền không hợp lệ'})
    if not query: return jsonify({'ok':False,'msg':'Vui lòng nhập tên user'})
    uid = _find_user(db, query)
    if not uid: return jsonify({'ok':False,'msg':f'❌ Không tìm thấy user "{query}"'})
    old = db['users'][uid].get('balance',0)
    if action == 'add':
        db['users'][uid]['balance'] = old + amount
        notif_msg = f'Bạn được cộng {amount:,}đ vào tài khoản!'
    else:
        db['users'][uid]['balance'] = max(0, old - amount)
        notif_msg = f'Tài khoản bị trừ {amount:,}đ.'
    db['users'][uid].setdefault('notifs',[]).insert(0,{'type':'balance','msg':notif_msg,'time':now_vn()})
    add_log(db,f'Admin {action} tiền',f'{action} {amount:,}đ cho {db["users"][uid]["username"]}','admin')
    save_db(db)
    return jsonify({'ok':True,'new_balance':db['users'][uid]['balance'],'username':db['users'][uid]['username']})

@app.route('/admin/api/notice', methods=['POST'])
def admin_notice():
    if not session.get('is_admin'): return jsonify({'ok':False})
    db = load_db()
    db['admin_notice'] = request.form.get('notice','')
    save_db(db)
    return jsonify({'ok':True})

@app.route('/admin/api/send-msg', methods=['POST'])
def admin_send_msg():
    if not session.get('is_admin'): return jsonify({'ok':False})
    db = load_db()
    query = request.form.get('user','').strip()
    msg_text = request.form.get('msg','').strip()
    if not query: return jsonify({'ok':False,'msg':'Nhập tên user'})
    uid = _find_user(db, query)
    if not uid: return jsonify({'ok':False,'msg':f'❌ Không tìm thấy user "{query}"'})
    db['users'][uid].setdefault('notifs',[]).insert(0,{'type':'admin','msg':msg_text,'time':now_vn()})
    save_db(db)
    return jsonify({'ok':True})

@app.route('/admin/api/del-user', methods=['POST'])
def admin_del_user():
    if not session.get('is_admin'): return jsonify({'ok':False})
    db = load_db()
    uid = request.form.get('uid','')
    if uid in db['users']:
        uname = db['users'][uid].get('username',uid)
        del db['users'][uid]
        add_log(db,'Admin xóa user',uname,'admin'); save_db(db)
        return jsonify({'ok':True})
    return jsonify({'ok':False,'msg':'Không tìm thấy'})

# ══════════════════════════════════════════════════════════════════════════════
# SHARED CSS/JS
# ══════════════════════════════════════════════════════════════════════════════
BASE_CSS = """
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@300;400;500;600;700;800&display=swap" rel="stylesheet">
<style>
*{margin:0;padding:0;box-sizing:border-box;font-family:'Be Vietnam Pro',sans-serif;}
:root{--bg:#f8f9fb;--white:#fff;--primary:#1a1a2e;--accent:#4f46e5;--accent2:#7c3aed;--green:#10b981;--red:#ef4444;--orange:#f59e0b;--text:#1f2937;--muted:#6b7280;--border:#e5e7eb;--sh:0 4px 24px rgba(0,0,0,.08);}
body{background:var(--bg);color:var(--text);min-height:100vh;}
a{text-decoration:none;color:inherit;}

/* LOADING */
#ls{position:fixed;inset:0;background:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center;z-index:9999;transition:opacity .5s;}
.ls-logo{font-size:2rem;font-weight:800;color:var(--primary);margin-bottom:1rem;}
.ls-logo span{color:var(--accent);}
.ls-bar{width:200px;height:3px;background:#e5e7eb;border-radius:9px;overflow:hidden;margin-bottom:1.5rem;}
.ls-fill{height:100%;width:0;background:linear-gradient(90deg,var(--accent),var(--accent2));border-radius:9px;animation:lsfill 1.6s ease forwards;}
@keyframes lsfill{0%{width:0}60%{width:70%}100%{width:100%}}
.ls-text{color:var(--muted);font-size:.85rem;font-weight:500;}

/* NAVBAR */
.navbar{position:fixed;top:0;left:0;right:0;background:#fff;border-bottom:1px solid var(--border);height:58px;display:flex;align-items:center;padding:0 1.1rem;z-index:1000;gap:.75rem;}
.nav-logo{font-size:1.1rem;font-weight:800;color:var(--primary);flex:1;}
.nav-logo span{color:var(--accent);}
.nav-bal{background:linear-gradient(135deg,var(--accent),var(--accent2));color:#fff;padding:.28rem .85rem;border-radius:20px;font-size:.78rem;font-weight:700;cursor:pointer;white-space:nowrap;}
.nav-bell{cursor:pointer;width:36px;height:36px;display:flex;align-items:center;justify-content:center;border-radius:10px;background:#f3f4f6;position:relative;flex-shrink:0;}
.notif-dot{position:absolute;top:4px;right:4px;width:7px;height:7px;background:var(--red);border-radius:50%;display:none;}
.hamburger{cursor:pointer;padding:.35rem;display:flex;flex-direction:column;gap:5px;}
.hamburger span{display:block;width:21px;height:2px;background:var(--primary);border-radius:2px;transition:.3s;}

/* DRAWER */
.doverlay{position:fixed;inset:0;background:rgba(0,0,0,.4);z-index:2000;opacity:0;pointer-events:none;transition:.3s;}
.doverlay.open{opacity:1;pointer-events:all;}
.drawer{position:fixed;top:0;right:-270px;bottom:0;width:255px;background:#fff;z-index:2001;transition:.3s cubic-bezier(.4,0,.2,1);display:flex;flex-direction:column;box-shadow:-4px 0 40px rgba(0,0,0,.1);}
.drawer.open{right:0;}
.dhead{padding:1.4rem 1.2rem 1rem;border-bottom:1px solid var(--border);}
.dhead h3{font-size:1.05rem;font-weight:800;color:var(--primary);}
.dhead p{font-size:.75rem;color:var(--muted);margin-top:.15rem;}
.dmenu{flex:1;padding:.75rem 0;overflow-y:auto;}
.ditem{display:flex;align-items:center;gap:.85rem;padding:.8rem 1.2rem;cursor:pointer;transition:.2s;border-left:3px solid transparent;}
.ditem:hover,.ditem.active{background:#f3f4f6;border-left-color:var(--accent);}
.ditem svg{width:19px;height:19px;color:var(--accent);flex-shrink:0;}
.ditem span{font-weight:600;font-size:.88rem;color:var(--text);}
.dfooter{padding:.9rem 1.2rem;border-top:1px solid var(--border);}
.tg-btn{display:flex;align-items:center;gap:.55rem;background:#0088cc;color:#fff;padding:.7rem .9rem;border-radius:12px;font-weight:600;font-size:.82rem;cursor:pointer;border:none;width:100%;justify-content:center;}

/* CONTENT */
.content{padding-top:58px;min-height:100vh;}
.page{display:none;padding:1.1rem;}
.page.active{display:block;}

/* CARDS */
.card{background:#fff;border-radius:16px;padding:1.1rem;box-shadow:var(--sh);border:1px solid var(--border);}
.card-title{font-size:.95rem;font-weight:700;color:var(--primary);margin-bottom:.9rem;}

/* BUTTONS */
.btn{display:inline-flex;align-items:center;justify-content:center;gap:.4rem;padding:.65rem 1.3rem;border-radius:12px;font-weight:600;font-size:.85rem;cursor:pointer;border:none;transition:.2s;line-height:1;}
.btn:active{transform:scale(.97);}
.btn-primary{background:linear-gradient(135deg,var(--accent),var(--accent2));color:#fff;}
.btn-green{background:var(--green);color:#fff;}
.btn-red{background:var(--red);color:#fff;}
.btn-outline{background:transparent;border:1.5px solid var(--border);color:var(--text);}
.btn-tg{background:#0088cc;color:#fff;}
.btn-sm{padding:.4rem .85rem;font-size:.78rem;border-radius:9px;}
.btn-full{width:100%;}

/* FLOAT NOTICE */
#fn{position:fixed;bottom:72px;left:50%;transform:translateX(-50%);background:#fff;border:1px solid var(--border);border-radius:16px;padding:.9rem 1.1rem;max-width:330px;width:92%;box-shadow:0 8px 40px rgba(0,0,0,.12);z-index:500;display:none;animation:slideUp .4s ease;}
@keyframes slideUp{from{opacity:0;transform:translateX(-50%) translateY(20px)}to{opacity:1;transform:translateX(-50%) translateY(0)}}
.fn-top{display:flex;justify-content:space-between;align-items:flex-start;gap:.5rem;}
.fn-title{font-weight:700;font-size:.88rem;color:var(--primary);}
.fn-close{cursor:pointer;color:var(--muted);font-size:1.2rem;line-height:1;padding:.1rem;}
.fn-body{font-size:.8rem;color:var(--text);margin-top:.35rem;line-height:1.5;}
.fn-actions{display:flex;gap:.5rem;margin-top:.65rem;}

/* SUCCESS TOAST */
#st-overlay{position:fixed;inset:0;background:rgba(0,0,0,.35);z-index:9998;display:none;}
#st{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%) scale(.8);background:#fff;border-radius:20px;padding:1.75rem 2.25rem;text-align:center;z-index:9999;display:none;box-shadow:0 20px 60px rgba(0,0,0,.15);min-width:190px;}
#st.show{display:flex;flex-direction:column;align-items:center;animation:stIn .35s cubic-bezier(.34,1.56,.64,1) forwards;}
@keyframes stIn{from{transform:translate(-50%,-50%) scale(.8);opacity:0}to{transform:translate(-50%,-50%) scale(1);opacity:1}}
.st-check{width:52px;height:52px;border-radius:50%;background:var(--green);display:flex;align-items:center;justify-content:center;margin-bottom:.7rem;animation:checkPop .4s .15s cubic-bezier(.34,1.56,.64,1) both;}
@keyframes checkPop{from{transform:scale(0)}to{transform:scale(1)}}
.st-check svg{width:26px;height:26px;color:#fff;}
.st-msg{font-weight:700;font-size:.92rem;color:var(--primary);}
.st-sub{font-size:.76rem;color:var(--muted);margin-top:.2rem;}

/* ADMIN AVATAR */
.av-wrap{display:inline-block;position:relative;}
.av-img{width:76px;height:76px;border-radius:50%;object-fit:cover;border:3px solid #fff;}
.av-ring{position:absolute;inset:-4px;border-radius:50%;border:3px solid transparent;border-top-color:var(--accent);border-right-color:var(--accent2);animation:spin 2s linear infinite;}
@keyframes spin{to{transform:rotate(360deg)}}

/* ACC CARD */
.acc-card{background:#fff;border-radius:14px;overflow:hidden;box-shadow:var(--sh);border:1px solid var(--border);transition:.2s;}
.acc-card:hover{transform:translateY(-2px);box-shadow:0 8px 32px rgba(0,0,0,.1);}
.acc-card img{width:100%;height:150px;object-fit:cover;}
.acc-body{padding:.9rem;}
.acc-badge{display:inline-block;padding:.18rem .55rem;border-radius:20px;font-size:.68rem;font-weight:700;margin-bottom:.4rem;background:linear-gradient(135deg,var(--green),#059669);color:#fff;}
.acc-title{font-weight:700;font-size:.9rem;color:var(--primary);margin-bottom:.2rem;}
.acc-desc{font-size:.73rem;color:var(--muted);margin-bottom:.45rem;line-height:1.4;}
.acc-price{font-size:1.05rem;font-weight:800;color:var(--accent);}
.acc-stock{font-size:.73rem;margin-top:.2rem;}
.acc-stock.s-ok{color:var(--green);}
.acc-stock.s-low{color:var(--orange);}
.acc-stock.s-empty{color:var(--red);font-weight:700;}

/* MUSIC */
.music-disc{width:185px;height:185px;border-radius:50%;margin:0 auto 1.25rem;animation:discSpin 7s linear infinite;animation-play-state:paused;}
.music-disc.playing{animation-play-state:running;}
@keyframes discSpin{to{transform:rotate(360deg)}}
.disc-bg{width:100%;height:100%;border-radius:50%;background:conic-gradient(from 0deg,#1a1a2e,#4f46e5,#7c3aed,#1a1a2e);display:flex;align-items:center;justify-content:center;box-shadow:0 8px 40px rgba(79,70,229,.3);}
.disc-center{width:55px;height:55px;border-radius:50%;background:#fff;border:3px solid var(--border);}
.music-seek{width:100%;-webkit-appearance:none;height:4px;border-radius:9px;background:var(--border);outline:none;cursor:pointer;}
.music-seek::-webkit-slider-thumb{-webkit-appearance:none;width:14px;height:14px;border-radius:50%;background:var(--accent);}
.mc-btn{width:42px;height:42px;border-radius:50%;display:flex;align-items:center;justify-content:center;cursor:pointer;border:none;background:#f3f4f6;transition:.2s;}
.mc-btn:hover{background:#e5e7eb;}
.mc-play{width:54px;height:54px;background:linear-gradient(135deg,var(--accent),var(--accent2));color:#fff;box-shadow:0 4px 20px rgba(79,70,229,.3);}
.mc-btn svg{width:19px;height:19px;}
.mc-play svg{width:22px;height:22px;}
.pl-item{display:flex;align-items:center;gap:.7rem;padding:.65rem .7rem;border-radius:11px;cursor:pointer;transition:.2s;margin-bottom:.2rem;}
.pl-item:hover,.pl-item.active{background:#f3f4f6;}
.pl-item.active{border-left:3px solid var(--accent);padding-left:.5rem;}

/* FORM */
.fg{margin-bottom:.85rem;}
.fl{display:block;font-size:.75rem;font-weight:700;color:var(--muted);margin-bottom:.35rem;text-transform:uppercase;letter-spacing:.04em;}
.fi{width:100%;padding:.7rem .9rem;border:1.5px solid var(--border);border-radius:11px;font-size:.88rem;background:#fff;outline:none;transition:.2s;}
.fi:focus{border-color:var(--accent);box-shadow:0 0 0 3px rgba(79,70,229,.1);}
.fsel{width:100%;padding:.7rem .9rem;border:1.5px solid var(--border);border-radius:11px;font-size:.88rem;background:#fff;outline:none;cursor:pointer;}
textarea.fi{min-height:75px;resize:vertical;font-family:monospace;}

/* TABS */
.tabs{display:flex;gap:.2rem;background:#f3f4f6;padding:.28rem;border-radius:11px;margin-bottom:1.1rem;}
.tab{flex:1;padding:.5rem;border-radius:8px;text-align:center;font-size:.78rem;font-weight:600;cursor:pointer;transition:.2s;color:var(--muted);}
.tab.active{background:#fff;color:var(--accent);box-shadow:0 2px 8px rgba(0,0,0,.07);}

/* GUIDE */
.guide-arrow{display:flex;align-items:center;gap:.45rem;color:var(--accent);font-weight:600;font-size:.82rem;cursor:pointer;margin-bottom:.85rem;}
.guide-arrow svg{animation:bounce 1.5s infinite;}
@keyframes bounce{0%,100%{transform:translateY(0)}50%{transform:translateY(-4px)}}
.guide-box{background:linear-gradient(135deg,#eef2ff,#f5f3ff);border:1.5px solid #c7d2fe;border-radius:13px;padding:.9rem;margin-bottom:.9rem;display:none;}
.guide-box.show{display:block;}
.guide-box h4{font-size:.83rem;font-weight:700;color:var(--accent);margin-bottom:.45rem;}
.guide-box li{font-size:.78rem;color:var(--text);margin-bottom:.28rem;line-height:1.4;}

/* PROFILE */
.info-row{display:flex;justify-content:space-between;align-items:center;padding:.48rem 0;border-bottom:1px solid var(--border);}
.info-row:last-child{border-bottom:none;}
.ik{font-size:.8rem;color:var(--muted);font-weight:500;}
.iv{font-size:.82rem;font-weight:600;color:var(--text);}

/* MODAL */
.modal-ov{position:fixed;inset:0;background:rgba(0,0,0,.4);z-index:3000;display:none;align-items:center;justify-content:center;padding:1rem;}
.modal-ov.show{display:flex;}
.modal{background:#fff;border-radius:20px;padding:1.4rem;width:100%;max-width:370px;box-shadow:0 20px 60px rgba(0,0,0,.15);animation:mIn .3s cubic-bezier(.34,1.56,.64,1);}
@keyframes mIn{from{transform:scale(.9);opacity:0}to{transform:scale(1);opacity:1}}
.modal-title{font-size:1rem;font-weight:700;margin-bottom:.9rem;color:var(--primary);}

/* CAPTCHA */
.cap-box{background:#f3f4f6;border:1.5px solid var(--border);border-radius:11px;padding:.65rem .9rem;display:flex;align-items:center;gap:.75rem;margin-bottom:.9rem;}
.cap-q{font-size:1.05rem;font-weight:700;color:var(--primary);flex:1;}
.cap-input{width:65px;padding:.45rem;border:1.5px solid var(--border);border-radius:8px;font-size:.95rem;text-align:center;font-weight:700;outline:none;}
.cap-input:focus{border-color:var(--accent);}

/* SCROLLBAR */
::-webkit-scrollbar{width:3px;}
::-webkit-scrollbar-thumb{background:#d1d5db;border-radius:9px;}
</style>
"""

BASE_JS = """
<script>
function showToast(msg,sub){
  const t=document.getElementById('st'),o=document.getElementById('st-overlay');
  if(!t)return;
  t.querySelector('.st-msg').textContent=msg||'Thành công!';
  t.querySelector('.st-sub').textContent=sub||'';
  t.classList.add('show');o.style.display='block';
  setTimeout(()=>{t.classList.remove('show');o.style.display='none';},2000);
}
function copyText(txt,label){
  navigator.clipboard.writeText(txt).then(()=>showToast('Đã sao chép!',label||''));
}
function openDrawer(){document.getElementById('drawer').classList.add('open');document.getElementById('doverlay').classList.add('open');}
function closeDrawer(){document.getElementById('drawer').classList.remove('open');document.getElementById('doverlay').classList.remove('open');}
function showPage(id,el){
  document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));
  document.querySelectorAll('.ditem').forEach(i=>i.classList.remove('active'));
  const pg=document.getElementById('pg-'+id);if(pg)pg.classList.add('active');
  if(el)el.classList.add('active');
  closeDrawer();
  if(id==='music')initDisc();
}
function updateBalance(){
  fetch('/api/balance').then(r=>r.json()).then(d=>{
    if(!d.ok)return;
    const b=document.getElementById('nav-bal');
    if(b)b.textContent=d.balance.toLocaleString('vi-VN')+'đ';
    if(d.new_notifs>0){const dot=document.getElementById('notif-dot');if(dot)dot.style.display='block';}
  }).catch(()=>{});
}
function showNotifs(){
  fetch('/api/notifs').then(r=>r.json()).then(d=>{
    if(!d.ok||!d.notifs.length){alert('Không có thông báo mới.');return;}
    const list=d.notifs.map(n=>n.time+': '+n.msg).join('\n\n');
    alert('📬 Thông báo:\n\n'+list);
    const dot=document.getElementById('notif-dot');if(dot)dot.style.display='none';
  });
}
function initFloatNotice(){
  const hidden=localStorage.getItem('fn_hidden_until');
  if(hidden&&Date.now()<parseInt(hidden))return;
  fetch('/api/notice').then(r=>r.json()).then(d=>{
    const el=document.getElementById('fn');
    const body=document.getElementById('fn-body');
    if(!el||!body)return;
    body.textContent=d.notice||'🎮 Chào mừng đến Shop VKhanh! Mua acc Free Fire uy tín, bảo hành 100%. Liên hệ admin nếu cần hỗ trợ!';
    el.style.display='block';
  }).catch(()=>{const el=document.getElementById('fn');if(el)el.style.display='block';});
}
function closeFN(){document.getElementById('fn').style.display='none';}
function hideFN2h(){localStorage.setItem('fn_hidden_until',(Date.now()+7200000).toString());closeFN();}
function toggleGuide(){
  const g=document.getElementById('guide-box');g.classList.toggle('show');
  document.getElementById('guide-time').textContent=new Date().toLocaleTimeString('vi-VN');
}
// MUSIC
const TRACKS=[{name:'Track 1',src:'/music1.mp3'},{name:'Track 2',src:'/music2.mp3'},{name:'Track 3',src:'/music3.mp3'}];
let aud=null,curT=0,isPlaying=false;
function initAudio(){
  if(aud)return;
  aud=new Audio();
  aud.addEventListener('timeupdate',updSeek);
  aud.addEventListener('ended',()=>nextT());
  loadT(Math.floor(Math.random()*TRACKS.length));
}
function initDisc(){initAudio();}
function loadT(idx){
  curT=(idx+TRACKS.length)%TRACKS.length;
  const t=TRACKS[curT];
  if(aud){aud.src=t.src;aud.load();}
  const tn=document.getElementById('music-title');if(tn)tn.textContent=t.name;
  document.querySelectorAll('.pl-item').forEach((p,i)=>p.classList.toggle('active',i===curT));
}
function playM(){if(!aud)initAudio();aud.play().catch(()=>{});isPlaying=true;updatePlayBtn();const d=document.getElementById('mdisc');if(d)d.classList.add('playing');}
function pauseM(){if(aud)aud.pause();isPlaying=false;updatePlayBtn();const d=document.getElementById('mdisc');if(d)d.classList.remove('playing');}
function togglePlay(){isPlaying?pauseM():playM();}
function nextT(){loadT(curT+1);if(isPlaying)playM();}
function prevT(){loadT(curT-1);if(isPlaying)playM();}
function updatePlayBtn(){
  const btn=document.getElementById('play-btn');if(!btn)return;
  btn.innerHTML=isPlaying
    ?'<svg fill="currentColor" viewBox="0 0 24 24"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>'
    :'<svg fill="currentColor" viewBox="0 0 24 24"><polygon points="5,3 19,12 5,21"/></svg>';
}
function updSeek(){
  if(!aud||!aud.duration)return;
  const pct=(aud.currentTime/aud.duration)*100;
  const s=document.getElementById('music-seek');if(s)s.value=pct;
  const c=document.getElementById('cur-t');const d=document.getElementById('dur-t');
  if(c)c.textContent=fmtT(aud.currentTime);if(d)d.textContent=fmtT(aud.duration);
}
function seekTo(v){if(aud&&aud.duration)aud.currentTime=(v/100)*aud.duration;}
function fmtT(s){if(!s||isNaN(s))return'0:00';const m=Math.floor(s/60),sc=Math.floor(s%60);return m+':'+(sc<10?'0':'')+sc;}
function loadTPlay(idx){loadT(idx);playM();}
// Auto play on first interaction
document.addEventListener('DOMContentLoaded',()=>{
  initAudio();
  const tryPlay=()=>{playM();document.removeEventListener('click',tryPlay);document.removeEventListener('touchstart',tryPlay);};
  document.addEventListener('click',tryPlay);
  document.addEventListener('touchstart',tryPlay);
});
// Loading: only show on true page load, not refresh (use sessionStorage)
window.addEventListener('load',()=>{
  const ls=document.getElementById('ls');
  if(!ls)return;
  setTimeout(()=>{ls.style.opacity='0';setTimeout(()=>ls.remove(),500);initFloatNotice();updateBalance();},1600);
});
</script>
"""

LAYOUT = lambda body: f"""<!DOCTYPE html>
<html lang="vi">
<head>{BASE_CSS}<title>Shop VKhanh - Bán Acc Free Fire</title></head>
<body>
<div id="ls"><div class="ls-logo">Shop <span>VKhanh</span></div><div class="ls-bar"><div class="ls-fill"></div></div><div class="ls-text">Đang tải...</div></div>
<div id="st-overlay"></div>
<div id="st"><div class="st-check"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg></div><div class="st-msg"></div><div class="st-sub"></div></div>
<div id="fn"><div class="fn-top"><div class="fn-title">📢 Thông báo</div><span class="fn-close" onclick="closeFN()">×</span></div><div class="fn-body" id="fn-body"></div><div class="fn-actions"><button class="btn btn-outline btn-sm" onclick="closeFN()">Đóng</button><button class="btn btn-outline btn-sm" onclick="hideFN2h()">Ẩn 2 giờ</button></div></div>
<nav class="navbar">
  <div class="nav-logo">Shop <span>VKhanh</span></div>
  <div class="nav-bal" id="nav-bal" onclick="showPage('profile',null)">Tải...</div>
  <div class="nav-bell" onclick="showNotifs()"><svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg><div class="notif-dot" id="notif-dot"></div></div>
  <div class="hamburger" onclick="openDrawer()"><span></span><span></span><span></span></div>
</nav>
<div class="doverlay" id="doverlay" onclick="closeDrawer()"></div>
<div class="drawer" id="drawer">
  <div class="dhead"><h3>Shop VKhanh</h3><p>Bán Acc Free Fire Uy Tín</p></div>
  <div class="dmenu">
    <div class="ditem active" onclick="showPage('home',this)"><svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/></svg><span>Trang Chủ</span></div>
    <div class="ditem" onclick="showPage('shop',this)"><svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M6 2L3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4z"/><line x1="3" y1="6" x2="21" y2="6"/><path d="M16 10a4 4 0 0 1-8 0"/></svg><span>Shop</span></div>
    <div class="ditem" onclick="showPage('getkey',this)"><svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4"/></svg><span>Get Key</span></div>
    <div class="ditem" onclick="showPage('music',this)"><svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg><span>Music</span></div>
    <div class="ditem" onclick="showPage('profile',this)"><svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg><span>Tài Khoản</span></div>
  </div>
  <div class="dfooter"><a href="https://t.me/anhnhoem002" target="_blank"><button class="tg-btn"><svg width="16" height="16" viewBox="0 0 24 24" fill="white"><path d="M12 0C5.373 0 0 5.373 0 12s5.373 12 12 12 12-5.373 12-12S18.627 0 12 0zm5.894 8.221l-1.97 9.28c-.145.658-.537.818-1.084.508l-3-2.21-1.447 1.394c-.16.16-.295.295-.605.295l.213-3.053 5.56-5.023c.242-.213-.054-.333-.373-.12l-6.871 4.326-2.962-.924c-.643-.204-.657-.643.136-.953l11.57-4.461c.537-.194 1.006.131.833.941z"/></svg>Admin Melon VPN Hỗ Trợ</button></a></div>
</div>
<div class="content">{body}</div>
{BASE_JS}
</body></html>"""

# ── MAIN PAGE BODY ─────────────────────────────────────────────────────────────
MAIN_BODY = """
<!-- HOME -->
<div class="page active" id="pg-home">
  <div class="card" style="display:flex;align-items:center;gap:.9rem;margin-bottom:.9rem;">
    <div class="av-wrap">
      <img src="/anh_admin.jpg" class="av-img" alt="Admin" onerror="this.style.background='#4f46e5';this.alt='VK'">
      <div class="av-ring"></div>
    </div>
    <div style="flex:1;min-width:0;">
      <div style="font-weight:700;font-size:.92rem;color:var(--primary);">Melon VPN - Admin</div>
      <div style="font-size:.75rem;color:var(--muted);margin:.15rem 0;">Van Khanh | Shop Acc FF</div>
      <div style="font-size:.73rem;color:var(--green);font-weight:600;">● Đang hoạt động</div>
    </div>
  </div>
  <div class="guide-arrow" onclick="toggleGuide()">
    <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.5" viewBox="0 0 24 24"><line x1="12" y1="5" x2="12" y2="19"/><polyline points="19 12 12 19 5 12"/></svg>
    Hướng dẫn sử dụng &nbsp;<span id="guide-time" style="font-weight:400;color:var(--muted);font-size:.76rem;"></span>
  </div>
  <div class="guide-box" id="guide-box">
    <h4>📖 Hướng dẫn sử dụng Shop VKhanh</h4>
    <ul style="padding-left:1.1rem;">
      <li><b>Shop:</b> Mua acc Free Fire uy tín, bảo hành 100%</li>
      <li><b>Get Key:</b> Tạo key miễn phí qua Link4m (3 key/ngày)</li>
      <li><b>Music:</b> Nghe nhạc tự phát ngẫu nhiên khi vào web</li>
      <li><b>Nạp tiền:</b> Liên hệ Admin Telegram để nạp tiền vào số dư</li>
      <li><b>Mua acc:</b> Chọn loại → Nhập số lượng → Xác nhận → Nhận acc ngay</li>
      <li><b>Sao chép:</b> Nhấn nút Copy sau khi mua để lấy thông tin acc</li>
    </ul>
  </div>
  <div style="font-size:.92rem;font-weight:700;color:var(--primary);margin-bottom:.7rem;">🛒 Danh Mục Shop</div>
  <div style="display:grid;grid-template-columns:1fr 1fr;gap:.7rem;margin-bottom:.7rem;">
    <div class="acc-card" onclick="showPage('shop',document.querySelectorAll('.ditem')[1])">
      <img src="/acc_kim_cuong.jpg" alt="Kim Cương" onerror="this.style.cssText='height:100px;background:linear-gradient(135deg,#8b5cf6,#7c3aed);display:block'">
      <div class="acc-body">
        <div class="acc-badge">⭐ VIP</div>
        <div class="acc-title">Clon Kim Cương</div>
        <div class="acc-price">20.000đ</div>
        <div class="acc-stock {% if acc_counts.kim_cuong==0 %}s-empty{% elif acc_counts.kim_cuong<5 %}s-low{% else %}s-ok{% endif %}">{% if acc_counts.kim_cuong==0 %}❌ Hết hàng{% elif acc_counts.kim_cuong<5 %}⚠️ Còn ít: {{acc_counts.kim_cuong}}{% else %}✅ Còn: {{acc_counts.kim_cuong}}{% endif %}</div>
      </div>
    </div>
    <div class="acc-card" onclick="showPage('shop',document.querySelectorAll('.ditem')[1])">
      <img src="/acc_bach_kim.png" alt="Bạch Kim" onerror="this.style.cssText='height:100px;background:linear-gradient(135deg,#0891b2,#0e7490);display:block'">
      <div class="acc-body">
        <div class="acc-badge" style="background:linear-gradient(135deg,#0891b2,#0e7490);">💎</div>
        <div class="acc-title">Clon Bạch Kim</div>
        <div class="acc-price" style="color:#0891b2;">15.000đ</div>
        <div class="acc-stock {% if acc_counts.bach_kim==0 %}s-empty{% elif acc_counts.bach_kim<5 %}s-low{% else %}s-ok{% endif %}">{% if acc_counts.bach_kim==0 %}❌ Hết hàng{% elif acc_counts.bach_kim<5 %}⚠️ Còn ít: {{acc_counts.bach_kim}}{% else %}✅ Còn: {{acc_counts.bach_kim}}{% endif %}</div>
      </div>
    </div>
  </div>
  <div class="acc-card" onclick="showPage('shop',document.querySelectorAll('.ditem')[1])" style="display:flex;gap:.85rem;align-items:center;">
    <img src="/acc_lv5.jpg" alt="Lv5" style="width:90px;height:65px;object-fit:cover;border-radius:10px;flex-shrink:0;" onerror="this.style.cssText='width:90px;height:65px;background:linear-gradient(135deg,#2563eb,#1d4ed8);border-radius:10px;display:block'">
    <div style="flex:1;min-width:0;">
      <div class="acc-badge" style="background:linear-gradient(135deg,#2563eb,#1d4ed8);">🎮</div>
      <div class="acc-title">Clon Lv5 Google</div>
      <div class="acc-price" style="color:#2563eb;">2.500đ</div>
      <div class="acc-stock {% if acc_counts.lv5==0 %}s-empty{% elif acc_counts.lv5<10 %}s-low{% else %}s-ok{% endif %}">{% if acc_counts.lv5==0 %}❌ Hết hàng{% elif acc_counts.lv5<10 %}⚠️ Còn ít: {{acc_counts.lv5}}{% else %}✅ Còn: {{acc_counts.lv5}}{% endif %}</div>
    </div>
    <svg width="16" height="16" fill="none" stroke="var(--accent)" stroke-width="2.5" viewBox="0 0 24 24" style="flex-shrink:0;"><polyline points="9 18 15 12 9 6"/></svg>
  </div>
  <div style="background:linear-gradient(135deg,#ecfdf5,#d1fae5);border:1.5px solid #6ee7b7;border-radius:13px;padding:.85rem;margin-top:.9rem;text-align:center;">
    <div style="font-weight:700;color:#065f46;font-size:.88rem;">🛡️ Bảo Hành Acc 100% Cam Kết Uy Tín</div>
    <div style="font-size:.75rem;color:#047857;margin-top:.2rem;">Hoàn Tiền Nếu Có Vấn Đề • Giao Dịch Nhanh</div>
  </div>
</div>

<!-- SHOP -->
<div class="page" id="pg-shop">
  <div class="tabs">
    <div class="tab active" onclick="shopTab('kim_cuong',this)">Kim Cương</div>
    <div class="tab" onclick="shopTab('bach_kim',this)">Bạch Kim</div>
    <div class="tab" onclick="shopTab('lv5',this)">Lv5 Google</div>
  </div>
  <div id="sh-kim_cuong">
    <div class="acc-card">
      <img src="/acc_kim_cuong.jpg" alt="Kim Cương" style="width:100%;height:170px;object-fit:cover;" onerror="this.style.cssText='width:100%;height:170px;background:linear-gradient(135deg,#8b5cf6,#7c3aed);display:block'">
      <div class="acc-body">
        <div class="acc-badge">⭐ Rank Kim Cương I</div>
        <div class="acc-title" style="font-size:1rem;">Clon Rank Kim Cương Free Fire</div>
        <div class="acc-desc">🛡️ Bảo Hành Acc 100% Cam Kết Uy Tín, Hoàn Tiền • Rank Kim Cương I • Thông tin clone bảo mật • Nhận acc ngay sau thanh toán</div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:.7rem;flex-wrap:wrap;gap:.5rem;">
          <div><div class="acc-price">20.000đ / acc</div><div class="acc-stock" id="stk-kim_cuong">Đang tải...</div></div>
          <button class="btn btn-primary" onclick="openBuy('kim_cuong')">🛒 Mua Ngay</button>
        </div>
      </div>
    </div>
  </div>
  <div id="sh-bach_kim" style="display:none;">
    <div class="acc-card">
      <img src="/acc_bach_kim.png" alt="Bạch Kim" style="width:100%;height:170px;object-fit:cover;" onerror="this.style.cssText='width:100%;height:170px;background:linear-gradient(135deg,#0891b2,#0e7490);display:block'">
      <div class="acc-body">
        <div class="acc-badge" style="background:linear-gradient(135deg,#0891b2,#0e7490);">💎 Rank Bạch Kim I</div>
        <div class="acc-title" style="font-size:1rem;">Clon Rank Bạch Kim Free Fire</div>
        <div class="acc-desc">🛡️ Bảo Hành Acc 100% Cam Kết Uy Tín, Hoàn Tiền • Rank Bạch Kim I • Thông tin clone bảo mật • Nhận acc ngay sau thanh toán</div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:.7rem;flex-wrap:wrap;gap:.5rem;">
          <div><div class="acc-price" style="color:#0891b2;">15.000đ / acc</div><div class="acc-stock" id="stk-bach_kim">Đang tải...</div></div>
          <button class="btn btn-primary" style="background:linear-gradient(135deg,#0891b2,#0e7490);" onclick="openBuy('bach_kim')">🛒 Mua Ngay</button>
        </div>
      </div>
    </div>
  </div>
  <div id="sh-lv5" style="display:none;">
    <div class="acc-card">
      <img src="/acc_lv5.jpg" alt="Lv5" style="width:100%;height:170px;object-fit:cover;" onerror="this.style.cssText='width:100%;height:170px;background:linear-gradient(135deg,#2563eb,#1d4ed8);display:block'">
      <div class="acc-body">
        <div class="acc-badge" style="background:linear-gradient(135deg,#2563eb,#1d4ed8);">🎮 Lv5 Google</div>
        <div class="acc-title" style="font-size:1rem;">Clon Lv5 Google Free Fire</div>
        <div class="acc-desc">🛡️ Bảo Hành Acc 100% Cam Kết Uy Tín, Hoàn Tiền • Level 5 Google • Tài khoản sạch bảo mật • Giao ngay sau thanh toán</div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:.7rem;flex-wrap:wrap;gap:.5rem;">
          <div><div class="acc-price" style="color:#2563eb;">2.500đ / acc</div><div class="acc-stock" id="stk-lv5">Đang tải...</div></div>
          <button class="btn btn-primary" style="background:linear-gradient(135deg,#2563eb,#1d4ed8);" onclick="openBuy('lv5')">🛒 Mua Ngay</button>
        </div>
      </div>
    </div>
  </div>
</div>

<!-- GET KEY -->
<div class="page" id="pg-getkey">
  <div class="card" style="text-align:center;margin-bottom:.9rem;">
    <div style="width:60px;height:60px;background:linear-gradient(135deg,var(--accent),var(--accent2));border-radius:16px;display:flex;align-items:center;justify-content:center;margin:0 auto .65rem;">
      <svg width="28" height="28" fill="none" stroke="white" stroke-width="2" viewBox="0 0 24 24"><path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4"/></svg>
    </div>
    <div style="font-weight:700;font-size:1.05rem;color:var(--primary);margin-bottom:.25rem;">Get Key Miễn Phí</div>
    <div style="font-size:.8rem;color:var(--muted);">Tạo key qua Link4m • Giới hạn 3 key/ngày</div>
  </div>
  <div class="card" style="margin-bottom:.9rem;">
    <div class="card-title">📋 Hướng dẫn</div>
    <ol style="padding-left:1.1rem;font-size:.8rem;color:var(--text);line-height:2.1;">
      <li>Nhấn nút <b>Tạo Link Get Key</b> bên dưới</li>
      <li>Nhấn vào link được tạo ra</li>
      <li>Hoàn thành nhiệm vụ trên Link4m</li>
      <li>Key sẽ hiện tự động sau khi xong</li>
    </ol>
  </div>
  <div id="key-box" style="display:none;" class="card" style="margin-bottom:.9rem;">
    <div style="font-size:.82rem;font-weight:600;color:var(--muted);margin-bottom:.35rem;">🔗 Link get key:</div>
    <div style="background:#f3f4f6;border-radius:10px;padding:.7rem;font-size:.83rem;font-weight:600;word-break:break-all;color:var(--primary);margin-bottom:.65rem;" id="key-link"></div>
    <div style="display:flex;gap:.45rem;">
      <a id="key-open" href="#" target="_blank" class="btn btn-primary btn-sm" style="flex:1;">Mở Link</a>
      <button class="btn btn-outline btn-sm" onclick="copyText(document.getElementById('key-link').textContent,'Link key')">Sao Chép</button>
    </div>
  </div>
  <button class="btn btn-primary btn-full" onclick="createKey()" id="btn-gk">🔑 Tạo Link Get Key</button>
  <div id="key-err" style="display:none;background:#fee2e2;border-radius:10px;padding:.6rem;font-size:.8rem;color:#991b1b;margin-top:.65rem;"></div>
</div>

<!-- MUSIC -->
<div class="page" id="pg-music">
  <div style="max-width:360px;margin:0 auto;">
    <div class="music-disc" id="mdisc">
      <div class="disc-bg"><div class="disc-center"></div></div>
    </div>
    <div style="font-weight:700;font-size:1rem;text-align:center;color:var(--primary);margin-bottom:.2rem;" id="music-title">Đang tải...</div>
    <div style="text-align:center;font-size:.76rem;color:var(--muted);margin-bottom:.9rem;">Shop VKhanh Music</div>
    <div style="padding:0 .3rem;">
      <input type="range" class="music-seek" id="music-seek" value="0" min="0" max="100" step="0.1" oninput="seekTo(this.value)">
      <div style="display:flex;justify-content:space-between;font-size:.7rem;color:var(--muted);margin:.35rem 0 .9rem;">
        <span id="cur-t">0:00</span><span id="dur-t">0:00</span>
      </div>
    </div>
    <div style="display:flex;align-items:center;justify-content:center;gap:.9rem;margin-bottom:1.25rem;">
      <button class="mc-btn" onclick="prevT()"><svg fill="currentColor" viewBox="0 0 24 24"><polygon points="19,20 9,12 19,4"/><line x1="5" y1="19" x2="5" y2="5" stroke="currentColor" stroke-width="2"/></svg></button>
      <button class="mc-btn mc-play" id="play-btn" onclick="togglePlay()"><svg fill="currentColor" viewBox="0 0 24 24"><polygon points="5,3 19,12 5,21"/></svg></button>
      <button class="mc-btn" onclick="nextT()"><svg fill="currentColor" viewBox="0 0 24 24"><polygon points="5,4 15,12 5,20"/><line x1="19" y1="5" x2="19" y2="19" stroke="currentColor" stroke-width="2"/></svg></button>
    </div>
    <div class="card">
      <div class="card-title" style="margin-bottom:.6rem;">🎵 Danh sách phát</div>
      <div class="pl-item active" onclick="loadTPlay(0)"><div style="width:22px;text-align:center;font-size:.76rem;color:var(--muted);font-weight:600;">1</div><div style="flex:1;"><div style="font-weight:600;font-size:.83rem;">Track 1</div><div style="font-size:.7rem;color:var(--muted);">Shop VKhanh</div></div></div>
      <div class="pl-item" onclick="loadTPlay(1)"><div style="width:22px;text-align:center;font-size:.76rem;color:var(--muted);font-weight:600;">2</div><div style="flex:1;"><div style="font-weight:600;font-size:.83rem;">Track 2</div><div style="font-size:.7rem;color:var(--muted);">Shop VKhanh</div></div></div>
      <div class="pl-item" onclick="loadTPlay(2)"><div style="width:22px;text-align:center;font-size:.76rem;color:var(--muted);font-weight:600;">3</div><div style="flex:1;"><div style="font-weight:600;font-size:.83rem;">Track 3</div><div style="font-size:.7rem;color:var(--muted);">Shop VKhanh</div></div></div>
    </div>
  </div>
</div>

<!-- PROFILE -->
<div class="page" id="pg-profile">
  <div class="card" style="margin-bottom:.9rem;">
    <div style="text-align:center;margin-bottom:1rem;">
      <div style="width:60px;height:60px;background:linear-gradient(135deg,var(--accent),var(--accent2));border-radius:50%;display:flex;align-items:center;justify-content:center;margin:0 auto .5rem;">
        <svg width="26" height="26" fill="none" stroke="white" stroke-width="2" viewBox="0 0 24 24"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
      </div>
      <div style="font-weight:700;font-size:1.05rem;color:var(--primary);" id="pd-display">---</div>
      <div style="font-size:.76rem;color:var(--muted);" id="pd-user">---</div>
    </div>
    <div class="info-row"><span class="ik">Số dư</span><span class="iv" style="color:var(--accent);" id="pd-bal">---</span></div>
    <div class="info-row"><span class="ik">ID</span><span class="iv" id="pd-id">---</span></div>
    <div class="info-row"><span class="ik">Ngày tạo</span><span class="iv" id="pd-created" style="font-size:.76rem;">---</span></div>
    <div class="info-row"><span class="ik">IP cuối</span><span class="iv" id="pd-ip" style="font-size:.76rem;">---</span></div>
  </div>
  <div class="card" style="margin-bottom:.9rem;">
    <div class="card-title">🔒 Đổi Mật Khẩu</div>
    <div class="fg"><label class="fl">Mật khẩu hiện tại</label><input class="fi" type="password" id="pw-old" placeholder="Nhập mật khẩu hiện tại"></div>
    <div class="fg"><label class="fl">Mật khẩu mới</label><input class="fi" type="password" id="pw-new" placeholder="Ít nhất 4 ký tự"></div>
    <button class="btn btn-primary btn-full" onclick="changePw()">Đổi Mật Khẩu</button>
    <div id="pw-msg" style="margin-top:.5rem;font-size:.8rem;display:none;padding:.4rem .6rem;border-radius:8px;"></div>
  </div>
  <div style="display:flex;gap:.65rem;">
    <a href="/admin" style="flex:1;"><button class="btn btn-outline btn-full" style="font-size:.8rem;">⚙️ Admin</button></a>
    <a href="/logout" style="flex:1;"><button class="btn btn-red btn-full">Đăng Xuất</button></a>
  </div>
</div>

<!-- BUY MODAL -->
<div class="modal-ov" id="buy-modal">
  <div class="modal">
    <div class="modal-title" id="buy-title">Mua Acc</div>
    <div style="display:flex;gap:.5rem;margin-bottom:.65rem;font-size:.82rem;color:var(--muted);">
      <span>Giá: <b id="buy-price-show">---</b></span>
      <span>•</span>
      <span>Còn: <b id="buy-stock-show">---</b></span>
    </div>
    <div class="fg"><label class="fl">Số lượng (tối đa 10)</label><input class="fi" type="number" id="buy-qty" value="1" min="1" max="10" oninput="updBuyTotal()"></div>
    <div style="background:#f3f4f6;border-radius:11px;padding:.7rem;margin-bottom:.9rem;display:flex;justify-content:space-between;align-items:center;">
      <span style="font-size:.85rem;font-weight:600;">Tổng tiền:</span>
      <span style="font-weight:800;color:var(--accent);font-size:1rem;" id="buy-total">---</span>
    </div>
    <div style="display:flex;gap:.65rem;">
      <button class="btn btn-outline btn-sm" style="flex:1;" onclick="closeBuy()">Hủy</button>
      <button class="btn btn-primary" style="flex:1;" onclick="confirmBuy()">✅ Xác Nhận</button>
    </div>
  </div>
</div>

<!-- RESULT MODAL -->
<div class="modal-ov" id="res-modal">
  <div class="modal">
    <div style="text-align:center;margin-bottom:.9rem;">
      <div class="st-check" style="margin:0 auto .65rem;display:flex;"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg></div>
      <div class="modal-title" style="margin:0;">Mua Thành Công!</div>
    </div>
    <div id="res-list"></div>
    <button class="btn btn-primary btn-full" style="margin-top:.7rem;" onclick="document.getElementById('res-modal').classList.remove('show')">Đóng</button>
  </div>
</div>

<!-- TOPUP MODAL -->
<div class="modal-ov" id="topup-modal">
  <div class="modal" style="text-align:center;">
    <div style="font-size:2rem;margin-bottom:.5rem;">💰</div>
    <div class="modal-title">Số Dư Không Đủ</div>
    <div style="font-size:.83rem;color:var(--muted);margin-bottom:1.1rem;" id="topup-msg">Liên hệ Admin Telegram để nạp tiền vào tài khoản</div>
    <div style="display:flex;gap:.65rem;">
      <button class="btn btn-outline btn-sm" style="flex:1;" onclick="document.getElementById('topup-modal').classList.remove('show')">Đóng</button>
      <a href="https://t.me/anhnhoem002" target="_blank" style="flex:1;"><button class="btn btn-tg btn-full">📲 Nạp Ngay</button></a>
    </div>
  </div>
</div>

<script>
const PMAP={kim_cuong:20000,bach_kim:15000,lv5:2500};
const CMAP={kim_cuong:'Clon Rank Kim Cương',bach_kim:'Clon Bạch Kim',lv5:'Clon Lv5 Google'};
let curCat='kim_cuong',stockMap={};
document.addEventListener('DOMContentLoaded',()=>{
  updateBalance();
  fetch('/api/acc-count').then(r=>r.json()).then(d=>{stockMap=d;renderStock();});
  fetch('/profile-data').then(r=>r.json()).then(d=>{
    if(!d.ok)return;
    document.getElementById('pd-display').textContent=d.display||d.username;
    document.getElementById('pd-user').textContent='@'+d.username;
    document.getElementById('pd-bal').textContent=d.balance.toLocaleString('vi-VN')+'đ';
    document.getElementById('pd-id').textContent='#'+d.random_id;
    document.getElementById('pd-created').textContent=d.created;
    document.getElementById('pd-ip').textContent=d.last_ip;
  });
  setInterval(updateBalance,30000);
});
function renderStock(){
  Object.entries(stockMap).forEach(([cat,cnt])=>{
    const el=document.getElementById('stk-'+cat);if(!el)return;
    if(cnt===0){el.textContent='❌ Hết hàng';el.className='acc-stock s-empty';}
    else if(cnt<5){el.textContent='⚠️ Còn ít: '+cnt;el.className='acc-stock s-low';}
    else{el.textContent='✅ Còn: '+cnt;el.className='acc-stock s-ok';}
  });
}
function shopTab(cat,el){
  ['kim_cuong','bach_kim','lv5'].forEach(c=>document.getElementById('sh-'+c).style.display=c===cat?'block':'none');
  document.querySelectorAll('#pg-shop .tab').forEach(t=>t.classList.remove('active'));
  if(el)el.classList.add('active');
}
function openBuy(cat){
  curCat=cat;
  const price=PMAP[cat],stock=stockMap[cat]||0;
  document.getElementById('buy-title').textContent='Mua '+CMAP[cat];
  document.getElementById('buy-price-show').textContent=price.toLocaleString('vi-VN')+'đ';
  document.getElementById('buy-stock-show').textContent=stock+' acc';
  const qEl=document.getElementById('buy-qty');qEl.max=Math.min(stock,10);qEl.value=1;
  updBuyTotal();
  document.getElementById('buy-modal').classList.add('show');
}
function closeBuy(){document.getElementById('buy-modal').classList.remove('show');}
function updBuyTotal(){
  const q=parseInt(document.getElementById('buy-qty').value)||1;
  document.getElementById('buy-total').textContent=(q*PMAP[curCat]).toLocaleString('vi-VN')+'đ';
}
function confirmBuy(){
  const qty=parseInt(document.getElementById('buy-qty').value);
  if(!qty||qty<1){alert('Nhập số lượng hợp lệ!');return;}
  closeBuy();
  const fd=new FormData();fd.append('cat',curCat);fd.append('qty',qty);
  fetch('/api/buy',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
    if(!d.ok){
      if(d.need_topup){document.getElementById('topup-msg').textContent=d.msg;document.getElementById('topup-modal').classList.add('show');}
      else alert('❌ '+d.msg);
      return;
    }
    let html='';
    d.accs.forEach((a,i)=>{
      html+=`<div style="background:#f8f9fb;border-radius:11px;padding:.8rem;margin-bottom:.55rem;border:1px solid var(--border);">
        <div style="font-size:.7rem;color:var(--muted);font-weight:700;text-transform:uppercase;margin-bottom:.35rem;">Acc ${i+1} — ${a.platform||'Facebook'}</div>
        <div style="font-size:.83rem;margin-bottom:.2rem;"><b>Tài khoản:</b> <span style="font-family:monospace;">${a.user}</span></div>
        <div style="font-size:.83rem;margin-bottom:.2rem;"><b>Mật khẩu:</b> <span style="font-family:monospace;">${a.pass}</span></div>
        ${a.desc?`<div style="font-size:.73rem;color:var(--muted);margin-bottom:.35rem;">${a.desc}</div>`:''}
        <div style="font-size:.72rem;color:var(--green);margin-bottom:.45rem;font-weight:600;">🛡️ Bảo Hành Acc 100% Cam Kết Uy Tín, Hoàn Tiền</div>
        <button class="btn btn-outline btn-sm btn-full" onclick="copyText('${a.user}:${a.pass}','Acc ${i+1}: ${a.user}')">📋 Sao Chép TK & MK</button>
      </div>`;
    });
    html+=`<div style="text-align:center;font-size:.78rem;color:var(--muted);margin-top:.3rem;">Trừ ${d.total.toLocaleString('vi-VN')}đ • Còn lại ${d.new_balance.toLocaleString('vi-VN')}đ</div>`;
    document.getElementById('res-list').innerHTML=html;
    document.getElementById('res-modal').classList.add('show');
    stockMap[curCat]=Math.max(0,(stockMap[curCat]||0)-d.accs.length);
    renderStock();updateBalance();
    showToast('Mua thành công!',d.accs.length+' acc đã nhận');
  });
}
function createKey(){
  const btn=document.getElementById('btn-gk');btn.textContent='Đang tạo...';btn.disabled=true;
  fetch('/api/create-key-link',{method:'POST'}).then(r=>r.json()).then(d=>{
    btn.textContent='🔑 Tạo Link Get Key';btn.disabled=false;
    if(!d.ok){const err=document.getElementById('key-err');err.textContent='❌ '+d.msg;err.style.display='block';return;}
    document.getElementById('key-link').textContent=d.link;
    document.getElementById('key-open').href=d.link;
    document.getElementById('key-box').style.display='block';
    document.getElementById('key-err').style.display='none';
    showToast('Đã tạo link!','Nhấn Mở Link để lấy key');
  });
}
function changePw(){
  const o=document.getElementById('pw-old').value,n=document.getElementById('pw-new').value;
  const msg=document.getElementById('pw-msg');
  if(!o||!n){msg.textContent='Vui lòng nhập đầy đủ!';msg.style.cssText='display:block;background:#fee2e2;color:#991b1b;';return;}
  const fd=new FormData();fd.append('old_pw',o);fd.append('new_pw',n);
  fetch('/change-password',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
    msg.textContent=d.msg;
    msg.style.cssText=`display:block;background:${d.ok?'#d1fae5':'#fee2e2'};color:${d.ok?'#065f46':'#991b1b'};`;
    if(d.ok){showToast('Đổi mật khẩu thành công!','Vui lòng đăng nhập lại');setTimeout(()=>window.location='/login',2200);}
  });
}
</script>
"""

MAIN_TEMPLATE = LAYOUT(MAIN_BODY)

# ── AUTH TEMPLATE ─────────────────────────────────────────────────────────────
AUTH_TEMPLATE = """<!DOCTYPE html>
<html lang="vi">
<head>""" + BASE_CSS + """
<title>{% if mode=='login' %}Đăng Nhập{% else %}Đăng Ký{% endif %} - Shop VKhanh</title>
<style>
body{display:flex;align-items:center;justify-content:center;min-height:100vh;background:linear-gradient(135deg,#f0f4ff 0%,#fdf4ff 100%);padding:1rem;}
.auth-card{background:#fff;border-radius:22px;padding:1.75rem 1.5rem;width:100%;max-width:370px;box-shadow:0 20px 60px rgba(79,70,229,.11);border:1px solid var(--border);}
.auth-tabs{display:flex;background:#f3f4f6;border-radius:11px;padding:.25rem;margin-bottom:1.35rem;}
.auth-tab{flex:1;padding:.5rem;text-align:center;border-radius:8px;font-size:.84rem;font-weight:600;cursor:pointer;color:var(--muted);text-decoration:none;transition:.2s;}
.auth-tab.active{background:#fff;color:var(--accent);box-shadow:0 2px 8px rgba(0,0,0,.07);}
.err-box{background:#fee2e2;border:1px solid #fca5a5;border-radius:10px;padding:.6rem .85rem;font-size:.8rem;color:#991b1b;margin-bottom:.9rem;font-weight:500;}
.ok-box{background:#d1fae5;border:1px solid #6ee7b7;border-radius:10px;padding:.6rem .85rem;font-size:.8rem;color:#065f46;margin-bottom:.9rem;font-weight:500;}
</style>
</head>
<body>
<div id="st-overlay"></div>
<div id="st"><div class="st-check"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg></div><div class="st-msg"></div><div class="st-sub"></div></div>
<div class="auth-card">
  <div style="text-align:center;margin-bottom:1.1rem;">
    <div style="font-size:1.45rem;font-weight:800;color:var(--primary);">Shop <span style="color:var(--accent);">VKhanh</span></div>
    <div style="font-size:.78rem;color:var(--muted);margin-top:.2rem;">Bán Acc Free Fire Uy Tín</div>
  </div>
  <div class="auth-tabs">
    <a href="/login" class="auth-tab {% if mode=='login' %}active{% endif %}">Đăng Nhập</a>
    <a href="/register" class="auth-tab {% if mode=='register' %}active{% endif %}">Đăng Ký</a>
  </div>
  {% if error %}<div class="err-box">{{ error }}</div>{% endif %}
  {% if request.args.get('registered') %}<div class="ok-box">✅ Đăng ký thành công! Hãy đăng nhập để tiếp tục.</div>{% endif %}
  <form method="POST" autocomplete="on">
    {% if mode=='register' %}
    <div class="fg"><label class="fl">Tên hiển thị (tùy chọn)</label><input class="fi" name="display" placeholder="Tên của bạn" autocomplete="name"></div>
    {% endif %}
    <div class="fg"><label class="fl">Tên đăng nhập</label><input class="fi" name="username" placeholder="Nhập tên đăng nhập" required autocomplete="username" value="{{ prefill_user }}"></div>
    <div class="fg"><label class="fl">Mật khẩu</label><input class="fi" type="password" name="password" placeholder="Nhập mật khẩu" required autocomplete="{% if mode=='login' %}current-password{% else %}new-password{% endif %}"></div>
    <div class="cap-box">
      <div class="cap-q">{{ cap_a }} + {{ cap_b }} = ?</div>
      <input class="cap-input" name="captcha_answer" placeholder="?" type="number" required inputmode="numeric">
    </div>
    <button type="submit" class="btn btn-primary btn-full" style="font-size:.9rem;padding:.75rem;">
      {% if mode=='login' %}Đăng Nhập{% else %}Tạo Tài Khoản{% endif %}
    </button>
  </form>
  <div style="text-align:center;margin-top:.9rem;font-size:.78rem;color:var(--muted);">
    {% if mode=='login' %}Chưa có tài khoản? <a href="/register" style="color:var(--accent);font-weight:600;">Đăng ký ngay</a>
    {% else %}Đã có tài khoản? <a href="/login" style="color:var(--accent);font-weight:600;">Đăng nhập</a>{% endif %}
  </div>
</div>
""" + BASE_JS + """
</body></html>"""

# ── GETKEY RESULT ─────────────────────────────────────────────────────────────
GETKEY_RESULT_TEMPLATE = """<!DOCTYPE html>
<html lang="vi">
<head>""" + BASE_CSS + """
<title>Kết Quả Key - Shop VKhanh</title>
</head>
<body style="display:flex;align-items:center;justify-content:center;min-height:100vh;background:linear-gradient(135deg,#f0f4ff,#fdf4ff);padding:1rem;">
<div id="st-overlay"></div>
<div id="st"><div class="st-check"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg></div><div class="st-msg"></div><div class="st-sub"></div></div>
<div class="card" style="max-width:350px;width:100%;text-align:center;">
  <div style="font-size:1.3rem;font-weight:800;color:var(--primary);margin-bottom:.9rem;">Shop <span style="color:var(--accent);">VKhanh</span></div>
  {% if key_val %}
  <div class="st-check" style="margin:.7rem auto .9rem;display:flex;"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg></div>
  <div style="font-weight:700;font-size:.95rem;margin-bottom:.5rem;">🎉 Key của bạn:</div>
  <div style="background:#f3f4f6;border-radius:11px;padding:.9rem;font-size:.82rem;font-weight:700;word-break:break-all;color:var(--primary);margin-bottom:.7rem;font-family:monospace;">{{ key_val }}</div>
  <button class="btn btn-primary btn-full" onclick="copyText('{{ key_val }}','Key')">📋 Sao Chép Key</button>
  {% else %}
  <div style="font-size:2rem;margin:1rem 0;">❌</div>
  <div style="font-weight:600;color:var(--red);margin-bottom:.45rem;">Không thể cấp key!</div>
  <div style="font-size:.8rem;color:var(--muted);">Token không hợp lệ hoặc IP không khớp.</div>
  {% endif %}
  <a href="/"><button class="btn btn-outline btn-full" style="margin-top:.7rem;">← Về Trang Chủ</button></a>
</div>
""" + BASE_JS + """
</body></html>"""

# ── ADMIN LOGIN ───────────────────────────────────────────────────────────────
ADMIN_LOGIN_TMPL = """<!DOCTYPE html>
<html lang="vi">
<head>""" + BASE_CSS + """
<title>Admin - Shop VKhanh</title>
</head>
<body style="display:flex;align-items:center;justify-content:center;min-height:100vh;background:linear-gradient(135deg,#0f172a,#1e1b4b);padding:1rem;">
<div id="ls"><div class="ls-logo">Admin <span>Panel</span></div><div class="ls-bar"><div class="ls-fill"></div></div><div class="ls-text">Đang tải...</div></div>
<div id="st-overlay"></div>
<div id="st"><div class="st-check"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg></div><div class="st-msg"></div><div class="st-sub"></div></div>
<div class="card" style="max-width:340px;width:100%;border:none;">
  <div style="text-align:center;margin-bottom:1.35rem;">
    <div style="width:58px;height:58px;background:linear-gradient(135deg,var(--accent),var(--accent2));border-radius:16px;display:flex;align-items:center;justify-content:center;margin:0 auto .65rem;">
      <svg width="26" height="26" fill="none" stroke="white" stroke-width="2" viewBox="0 0 24 24"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>
    </div>
    <div style="font-weight:800;font-size:1.15rem;color:var(--primary);">Admin Shop VKhanh</div>
    <div style="font-size:.76rem;color:var(--muted);margin-top:.15rem;">Đăng nhập với tài khoản admin</div>
  </div>
  {% if error %}<div style="background:#fee2e2;border-radius:10px;padding:.6rem;font-size:.8rem;color:#991b1b;margin-bottom:.9rem;font-weight:500;">{{ error }}</div>{% endif %}
  <form method="POST">
    <div class="fg"><label class="fl">Tên đăng nhập</label><input class="fi" name="username" placeholder="Admin username" required></div>
    <div class="fg"><label class="fl">Mật khẩu</label><input class="fi" type="password" name="password" placeholder="Admin password" required></div>
    <button type="submit" class="btn btn-primary btn-full">Đăng Nhập Admin</button>
  </form>
  <div style="text-align:center;margin-top:.9rem;"><a href="/" style="font-size:.78rem;color:var(--muted);">← Về trang chủ</a></div>
</div>
""" + BASE_JS + """
</body></html>"""

# ── ADMIN PANEL ───────────────────────────────────────────────────────────────
ADMIN_PANEL_TMPL = """<!DOCTYPE html>
<html lang="vi">
<head>""" + BASE_CSS + """
<title>Admin Panel - Shop VKhanh</title>
<style>
.a-nav{background:#fff;border-bottom:1px solid var(--border);padding:.7rem 1.1rem;display:flex;align-items:center;justify-content:space-between;position:sticky;top:0;z-index:100;}
.a-wrap{padding:1.1rem;max-width:860px;margin:0 auto;}
.a-tabs{display:flex;gap:.2rem;overflow-x:auto;background:#f3f4f6;padding:.25rem;border-radius:11px;margin-bottom:1.1rem;-webkit-overflow-scrolling:touch;}
.a-tab{flex-shrink:0;padding:.48rem .9rem;border-radius:8px;font-size:.78rem;font-weight:600;cursor:pointer;border:none;background:transparent;color:var(--muted);transition:.2s;white-space:nowrap;}
.a-tab.active{background:#fff;color:var(--accent);box-shadow:0 2px 8px rgba(0,0,0,.07);}
.a-tc{display:none;}
.a-tc.active{display:block;}
.g2{display:grid;grid-template-columns:1fr 1fr;gap:.7rem;}
.g3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:.7rem;}
.sc{background:#fff;border-radius:14px;padding:1rem;border:1px solid var(--border);box-shadow:var(--sh);text-align:center;}
.sc-n{font-size:1.65rem;font-weight:800;color:var(--accent);}
.sc-l{font-size:.75rem;color:var(--muted);font-weight:500;margin-top:.15rem;}
.atbl{width:100%;border-collapse:collapse;font-size:.78rem;}
.atbl th{padding:.55rem .5rem;text-align:left;font-weight:700;color:var(--muted);border-bottom:2px solid var(--border);font-size:.7rem;text-transform:uppercase;letter-spacing:.04em;white-space:nowrap;}
.atbl td{padding:.55rem .5rem;border-bottom:1px solid var(--border);vertical-align:middle;}
.atbl tr:hover td{background:#f9fafb;}
.badge{display:inline-block;padding:.13rem .48rem;border-radius:6px;font-size:.68rem;font-weight:700;}
.bg{background:#d1fae5;color:#065f46;}
.br{background:#fee2e2;color:#991b1b;}
.bb{background:#dbeafe;color:#1d4ed8;}
.sbar{height:5px;border-radius:9px;background:#e5e7eb;overflow:hidden;margin-top:.3rem;}
.sbar-i{height:100%;border-radius:9px;background:linear-gradient(90deg,var(--green),#059669);}
.sbar-i.low{background:linear-gradient(90deg,var(--orange),#d97706);}
.sbar-i.empty{background:linear-gradient(90deg,var(--red),#dc2626);}
.frow{display:flex;gap:.55rem;flex-wrap:wrap;}
.frow .fi{flex:1;min-width:120px;}
.amsg{padding:.45rem .7rem;border-radius:8px;font-size:.78rem;margin-top:.45rem;display:none;font-weight:500;}
.amsg.ok{background:#d1fae5;color:#065f46;}
.amsg.err{background:#fee2e2;color:#991b1b;}
textarea.fi{min-height:70px;resize:vertical;font-family:monospace;font-size:.82rem;}
.acc-form-grid{display:grid;grid-template-columns:1fr 1fr;gap:.6rem;}
@media(max-width:500px){.g2,.g3{grid-template-columns:1fr 1fr;}.g3{grid-template-columns:1fr;}.acc-form-grid{grid-template-columns:1fr;}}
</style>
</head>
<body>
<div id="ls"><div class="ls-logo">Admin <span>Panel</span></div><div class="ls-bar"><div class="ls-fill"></div></div><div class="ls-text">Đang tải...</div></div>
<div id="st-overlay"></div>
<div id="st"><div class="st-check"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg></div><div class="st-msg"></div><div class="st-sub"></div></div>

<div class="a-nav">
  <div style="font-weight:800;color:var(--primary);font-size:.95rem;">⚙️ Admin Panel</div>
  <div style="display:flex;gap:.45rem;">
    <a href="/"><button class="btn btn-outline btn-sm">← Web</button></a>
    <a href="/admin/logout"><button class="btn btn-red btn-sm">Thoát</button></a>
  </div>
</div>

<div class="a-wrap">
  <!-- Stats -->
  <div class="g3" style="margin-bottom:1rem;">
    <div class="sc"><div class="sc-n">{{ stats.users }}</div><div class="sc-l">Tổng Users</div></div>
    <div class="sc"><div class="sc-n">{{ stats.orders }}</div><div class="sc-l">Đơn Hàng</div></div>
    <div class="sc"><div class="sc-n" style="font-size:1.1rem;">{{ "{:,.0f}".format(stats.revenue) }}đ</div><div class="sc-l">Doanh Thu</div></div>
  </div>
  <!-- Acc stock overview -->
  <div class="card" style="margin-bottom:1rem;">
    <div class="card-title">📦 Kho Acc</div>
    <div class="g3">
      {% for cat,label,color,cnt,total in [('kim_cuong','Kim Cương','#8b5cf6',stats.acc_kim,stats.acc_kim_total),('bach_kim','Bạch Kim','#0891b2',stats.acc_bach,stats.acc_bach_total),('lv5','Lv5 Google','#2563eb',stats.acc_lv5,stats.acc_lv5_total)] %}
      <div>
        <div style="font-size:.75rem;font-weight:600;color:var(--muted);">{{ label }}</div>
        <div style="font-size:1.45rem;font-weight:800;color:{{ color }};">{{ cnt }}</div>
        <div style="font-size:.7rem;color:var(--muted);">/ {{ total }} tổng</div>
        <div class="sbar"><div class="sbar-i {% if cnt==0 %}empty{% elif cnt<5 %}low{% endif %}" style="width:{% if total>0 %}{{ [(cnt/total*100)|int, 100]|min }}{% else %}0{% endif %}%;"></div></div>
      </div>
      {% endfor %}
    </div>
  </div>

  <!-- Tabs -->
  <div class="a-tabs">
    <button class="a-tab active" onclick="aTab('users',this)">👥 Users</button>
    <button class="a-tab" onclick="aTab('accs',this)">📦 Acc</button>
    <button class="a-tab" onclick="aTab('orders',this)">🛒 Đơn Hàng</button>
    <button class="a-tab" onclick="aTab('bal',this)">💰 Tiền</button>
    <button class="a-tab" onclick="aTab('notice',this)">📢 Thông Báo</button>
    <button class="a-tab" onclick="aTab('logs',this)">📋 Logs</button>
  </div>

  <!-- USERS -->
  <div class="a-tc active" id="at-users">
    <div class="card">
      <div class="card-title">👥 Danh Sách Users ({{ db.users|length }})</div>
      <div style="overflow-x:auto;">
        <table class="atbl">
          <thead><tr><th>#</th><th>Username</th><th>Tên hiển thị</th><th>Số dư</th><th>Ngày tạo</th><th>IP</th><th></th></tr></thead>
          <tbody>
          {% for uid, u in db.users.items() %}
          <tr>
            <td style="color:var(--muted);">{{ loop.index }}</td>
            <td><b>{{ u.username }}</b></td>
            <td>{{ u.get('display', u.username) }}</td>
            <td style="color:var(--accent);font-weight:700;">{{ "{:,.0f}".format(u.get('balance',0)) }}đ</td>
            <td style="font-size:.72rem;color:var(--muted);white-space:nowrap;">{{ u.get('created','') }}</td>
            <td style="font-size:.7rem;color:var(--muted);">{{ u.get('last_ip','') }}</td>
            <td><button class="btn btn-red btn-sm" onclick="delUser('{{ uid }}','{{ u.username }}')">Xóa</button></td>
          </tr>
          {% else %}
          <tr><td colspan="7" style="text-align:center;color:var(--muted);padding:1rem;">Chưa có user nào</td></tr>
          {% endfor %}
          </tbody>
        </table>
      </div>
    </div>
  </div>

  <!-- ACCS -->
  <div class="a-tc" id="at-accs">
    <div class="card" style="margin-bottom:.9rem;">
      <div class="card-title">➕ Thêm Acc Mới</div>
      <div class="fg">
        <label class="fl">Loại acc</label>
        <select class="fsel" id="add-cat">
          <option value="kim_cuong">Kim Cương — 20.000đ</option>
          <option value="bach_kim">Bạch Kim — 15.000đ</option>
          <option value="lv5">Lv5 Google — 2.500đ</option>
        </select>
      </div>
      <!-- Tabs for add mode -->
      <div style="display:flex;gap:.3rem;background:#f3f4f6;padding:.2rem;border-radius:9px;margin-bottom:.8rem;">
        <div class="tab active" style="font-size:.76rem;" id="add-tab-single" onclick="switchAddTab('single')">Thêm 1 Acc</div>
        <div class="tab" style="font-size:.76rem;" id="add-tab-bulk" onclick="switchAddTab('bulk')">Thêm Nhiều</div>
      </div>
      <!-- Single add form -->
      <div id="add-single">
        <div class="acc-form-grid">
          <div class="fg"><label class="fl">Tài Khoản</label><input class="fi" id="a-user" placeholder="Nhập tài khoản acc"></div>
          <div class="fg"><label class="fl">Mật Khẩu</label><input class="fi" id="a-pass" placeholder="Nhập mật khẩu acc"></div>
        </div>
        <div class="acc-form-grid">
          <div class="fg"><label class="fl">Nền Tảng</label>
            <select class="fsel" id="a-plat">
              <option value="Facebook">Facebook</option>
              <option value="Google">Google</option>
              <option value="VK">VK</option>
              <option value="Khách">Khách</option>
              <option value="Apple">Apple</option>
            </select>
          </div>
          <div class="fg"><label class="fl">Mô Tả (tùy chọn)</label><input class="fi" id="a-desc" placeholder="Vd: Skin đẹp, rank cao..."></div>
        </div>
        <button class="btn btn-primary" onclick="addSingle()">➕ Thêm Acc</button>
      </div>
      <!-- Bulk add form -->
      <div id="add-bulk" style="display:none;">
        <div class="fg">
          <label class="fl">Danh sách acc (mỗi dòng: tài_khoản:mật_khẩu:nền_tảng:mô_tả)</label>
          <textarea class="fi" id="a-bulk" placeholder="acc1:pass1:Facebook:Mô tả&#10;acc2:pass2:Google&#10;acc3:pass3"></textarea>
        </div>
        <button class="btn btn-primary" onclick="addBulk()">➕ Thêm Tất Cả</button>
      </div>
      <div class="amsg" id="add-msg"></div>
    </div>
    <!-- Acc list by type -->
    {% for cat, cat_label in [('kim_cuong','Kim Cương'),('bach_kim','Bạch Kim'),('lv5','Lv5 Google')] %}
    <div class="card" style="margin-bottom:.9rem;">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:.65rem;">
        <div class="card-title" style="margin:0;">{{ cat_label }}</div>
        <span class="badge bb">{{ db.accounts.get(cat,[])|length }} tổng</span>
      </div>
      <div style="overflow-x:auto;">
        <table class="atbl">
          <thead><tr><th>Tài Khoản</th><th>Mật Khẩu</th><th>Nền Tảng</th><th>Mô Tả</th><th>Trạng thái</th><th></th></tr></thead>
          <tbody>
          {% for a in db.accounts.get(cat,[]) %}
          <tr>
            <td style="font-family:monospace;font-size:.77rem;">{{ a.user }}</td>
            <td style="font-family:monospace;font-size:.77rem;">{{ a.pass }}</td>
            <td>{{ a.get('platform','') }}</td>
            <td style="font-size:.73rem;color:var(--muted);max-width:120px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{{ a.get('desc','') }}</td>
            <td>{% if a.get('sold') %}<span class="badge br">Đã bán</span>{% else %}<span class="badge bg">Còn hàng</span>{% endif %}</td>
            <td><button class="btn btn-red btn-sm" onclick="delAcc('{{ cat }}','{{ a.id }}')">Xóa</button></td>
          </tr>
          {% else %}
          <tr><td colspan="6" style="text-align:center;color:var(--muted);padding:.75rem;">Chưa có acc</td></tr>
          {% endfor %}
          </tbody>
        </table>
      </div>
    </div>
    {% endfor %}
  </div>

  <!-- ORDERS -->
  <div class="a-tc" id="at-orders">
    <div class="card" style="margin-bottom:.9rem;">
      <div class="card-title">🛒 Lịch Sử Đơn Hàng ({{ db.orders|length }})</div>
      <div style="overflow-x:auto;">
        <table class="atbl">
          <thead><tr><th>ID</th><th>User</th><th>Sản phẩm</th><th>SL</th><th>Tổng</th><th>Thời gian</th></tr></thead>
          <tbody>
          {% for o in db.orders|reverse %}
          <tr>
            <td style="font-size:.7rem;color:var(--muted);">{{ o.id }}</td>
            <td><b>{{ o.username }}</b></td>
            <td><span class="badge bb">{{ o.cat }}</span></td>
            <td>{{ o.qty }}</td>
            <td style="color:var(--accent);font-weight:700;">{{ "{:,.0f}".format(o.total) }}đ</td>
            <td style="font-size:.72rem;white-space:nowrap;color:var(--muted);">{{ o.time }}</td>
          </tr>
          {% else %}
          <tr><td colspan="6" style="text-align:center;color:var(--muted);padding:1rem;">Chưa có đơn hàng</td></tr>
          {% endfor %}
          </tbody>
        </table>
      </div>
    </div>
    <div class="card">
      <div class="card-title">💹 Doanh Thu Theo Tháng</div>
      {% for month, rev in db.revenue.items()|sort(reverse=True) %}
      <div style="display:flex;justify-content:space-between;padding:.45rem 0;border-bottom:1px solid var(--border);">
        <span style="font-weight:600;font-size:.85rem;">{{ month }}</span>
        <span style="color:var(--accent);font-weight:700;font-size:.9rem;">{{ "{:,.0f}".format(rev) }}đ</span>
      </div>
      {% else %}
      <div style="color:var(--muted);text-align:center;padding:.9rem;font-size:.85rem;">Chưa có doanh thu</div>
      {% endfor %}
    </div>
  </div>

  <!-- BALANCE -->
  <div class="a-tc" id="at-bal">
    <div class="card" style="margin-bottom:.9rem;">
      <div class="card-title">💰 Cộng / Trừ Số Dư</div>
      <div class="fg">
        <label class="fl">Tên đăng nhập / tên hiển thị / ID user</label>
        <input class="fi" id="bal-user" placeholder="Nhập tên user để tìm kiếm">
      </div>
      <div class="fg">
        <label class="fl">Số tiền (VNĐ)</label>
        <input class="fi" type="number" id="bal-amt" placeholder="Ví dụ: 50000" min="1">
      </div>
      <div style="display:flex;gap:.65rem;">
        <button class="btn btn-green" style="flex:1;" onclick="doBal('add')">＋ Cộng Tiền</button>
        <button class="btn btn-red" style="flex:1;" onclick="doBal('sub')">－ Trừ Tiền</button>
      </div>
      <div class="amsg" id="bal-msg"></div>
    </div>
    <div class="card">
      <div class="card-title">📨 Gửi Thông Báo Cho User</div>
      <div class="fg"><label class="fl">Tên đăng nhập</label><input class="fi" id="msg-user" placeholder="Tên user nhận thông báo"></div>
      <div class="fg"><label class="fl">Nội dung thông báo</label><textarea class="fi" id="msg-body" placeholder="Nội dung thông báo..."></textarea></div>
      <button class="btn btn-primary" onclick="sendMsg()">📨 Gửi Thông Báo</button>
      <div class="amsg" id="msg-msg"></div>
    </div>
  </div>

  <!-- NOTICE -->
  <div class="a-tc" id="at-notice">
    <div class="card">
      <div class="card-title">📢 Thông Báo Nổi</div>
      <div style="font-size:.8rem;color:var(--muted);margin-bottom:.75rem;line-height:1.5;">Thông báo sẽ hiện khi user vào web. Để trống → hiện mặc định. Cũng có thể cập nhật qua Telegram: <b>/notice [nội dung]</b></div>
      <div class="fg"><label class="fl">Nội dung</label><textarea class="fi" id="notice-txt" style="min-height:90px;" placeholder="Nhập thông báo cho users...">{{ db.get('admin_notice','') }}</textarea></div>
      <div style="display:flex;gap:.55rem;">
        <button class="btn btn-primary" onclick="saveNotice()">💾 Lưu</button>
        <button class="btn btn-outline" onclick="clearNotice()">🗑️ Xóa</button>
      </div>
      <div class="amsg" id="notice-msg"></div>
    </div>
  </div>

  <!-- LOGS -->
  <div class="a-tc" id="at-logs">
    <div class="card">
      <div class="card-title">📋 Nhật Ký Hệ Thống</div>
      <div style="overflow-x:auto;">
        <table class="atbl">
          <thead><tr><th>Thời gian</th><th>Sự kiện</th><th>Chi tiết</th><th>User</th></tr></thead>
          <tbody>
          {% for log in db.logs[:150] %}
          <tr>
            <td style="font-size:.7rem;color:var(--muted);white-space:nowrap;">{{ log.time }}</td>
            <td><span class="badge bb">{{ log.event }}</span></td>
            <td style="font-size:.76rem;">{{ log.detail }}</td>
            <td style="font-size:.72rem;color:var(--muted);">{{ log.user }}</td>
          </tr>
          {% else %}
          <tr><td colspan="4" style="text-align:center;color:var(--muted);padding:1rem;">Chưa có log</td></tr>
          {% endfor %}
          </tbody>
        </table>
      </div>
    </div>
  </div>
</div>

""" + BASE_JS + """
<script>
function aTab(id,el){
  document.querySelectorAll('.a-tc').forEach(t=>t.classList.remove('active'));
  document.querySelectorAll('.a-tab').forEach(b=>b.classList.remove('active'));
  document.getElementById('at-'+id).classList.add('active');
  if(el)el.classList.add('active');
}
function showAmsg(id,msg,ok){
  const el=document.getElementById(id);
  el.textContent=msg;el.className='amsg '+(ok?'ok':'err');el.style.display='block';
  setTimeout(()=>el.style.display='none',3500);
}
function switchAddTab(mode){
  document.getElementById('add-single').style.display=mode==='single'?'block':'none';
  document.getElementById('add-bulk').style.display=mode==='bulk'?'block':'none';
  document.getElementById('add-tab-single').classList.toggle('active',mode==='single');
  document.getElementById('add-tab-bulk').classList.toggle('active',mode==='bulk');
}
function addSingle(){
  const u=document.getElementById('a-user').value.trim();
  const p=document.getElementById('a-pass').value.trim();
  if(!u||!p){showAmsg('add-msg','⚠️ Phải nhập Tài Khoản và Mật Khẩu!',false);return;}
  const fd=new FormData();
  fd.append('cat',document.getElementById('add-cat').value);
  fd.append('acc_user',u);fd.append('acc_pass',p);
  fd.append('acc_platform',document.getElementById('a-plat').value);
  fd.append('acc_desc',document.getElementById('a-desc').value);
  fetch('/admin/api/add-acc',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
    if(d.ok){showAmsg('add-msg','✅ Đã thêm '+d.added+' acc!',true);showToast('Thêm acc thành công!');document.getElementById('a-user').value='';document.getElementById('a-pass').value='';document.getElementById('a-desc').value='';setTimeout(()=>location.reload(),1800);}
    else showAmsg('add-msg','❌ Lỗi!',false);
  });
}
function addBulk(){
  const bulk=document.getElementById('a-bulk').value.trim();
  if(!bulk){showAmsg('add-msg','⚠️ Nhập danh sách acc!',false);return;}
  const fd=new FormData();
  fd.append('cat',document.getElementById('add-cat').value);
  fd.append('bulk_accs',bulk);
  fetch('/admin/api/add-acc',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
    if(d.ok){showAmsg('add-msg','✅ Đã thêm '+d.added+' acc!',true);showToast('Thêm '+d.added+' acc!');document.getElementById('a-bulk').value='';setTimeout(()=>location.reload(),1800);}
    else showAmsg('add-msg','❌ Lỗi!',false);
  });
}
function delAcc(cat,id){
  if(!confirm('Xóa acc này?'))return;
  const fd=new FormData();fd.append('cat',cat);fd.append('id',id);
  fetch('/admin/api/del-acc',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
    if(d.ok){showToast('Đã xóa acc!');setTimeout(()=>location.reload(),900);}
  });
}
function delUser(uid,uname){
  if(!confirm('Xóa user '+uname+'?'))return;
  const fd=new FormData();fd.append('uid',uid);
  fetch('/admin/api/del-user',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
    if(d.ok){showToast('Đã xóa user!');setTimeout(()=>location.reload(),900);}
    else alert('❌ '+(d.msg||'Lỗi!'));
  });
}
function doBal(action){
  const user=document.getElementById('bal-user').value.trim();
  const amt=parseInt(document.getElementById('bal-amt').value);
  if(!user){showAmsg('bal-msg','⚠️ Nhập tên user!',false);return;}
  if(!amt||amt<1){showAmsg('bal-msg','⚠️ Nhập số tiền hợp lệ!',false);return;}
  const fd=new FormData();fd.append('user',user);fd.append('action',action);fd.append('amount',amt);
  fetch('/admin/api/balance',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
    if(d.ok){showAmsg('bal-msg',`✅ ${d.username}: Số dư mới ${d.new_balance.toLocaleString('vi-VN')}đ`,true);showToast('Cập nhật số dư thành công!');}
    else showAmsg('bal-msg',d.msg||'❌ Lỗi!',false);
  });
}
function sendMsg(){
  const user=document.getElementById('msg-user').value.trim();
  const msg=document.getElementById('msg-body').value.trim();
  if(!user||!msg){showAmsg('msg-msg','⚠️ Nhập đầy đủ!',false);return;}
  const fd=new FormData();fd.append('user',user);fd.append('msg',msg);
  fetch('/admin/api/send-msg',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
    if(d.ok){showAmsg('msg-msg','✅ Đã gửi thông báo!',true);showToast('Đã gửi!');}
    else showAmsg('msg-msg',d.msg||'❌ Lỗi!',false);
  });
}
function saveNotice(){
  const fd=new FormData();fd.append('notice',document.getElementById('notice-txt').value);
  fetch('/admin/api/notice',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
    if(d.ok){showAmsg('notice-msg','✅ Đã lưu thông báo!',true);showToast('Đã cập nhật thông báo!');}
  });
}
function clearNotice(){
  document.getElementById('notice-txt').value='';
  const fd=new FormData();fd.append('notice','');
  fetch('/admin/api/notice',{method:'POST',body:fd}).then(r=>r.json()).then(d=>{
    if(d.ok){showAmsg('notice-msg','✅ Đã xóa thông báo!',true);showToast('Đã xóa thông báo!');}
  });
}
</script>
</body></html>"""

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
