
import os, secrets, datetime as dt, hmac
from flask import Flask, g, session, request, redirect, url_for, flash, abort, render_template, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from . import core
from .core import q, q1, ex, val, now, today, setting, csrf_token, csrf_field, can, perm, audit, notify, money, badge, role_is
from .schema import SCHEMA, ROLES, MODULES, DEFAULT_PERMS, DEFAULT_SETTINGS

NAV = [
    ('Overview', [('dashboard', 'Dashboard', 'dash.index')]),
    ('Patient care', [
        ('patients', 'Patients', 'pat.list_'),
        ('appointments', 'Appointments', 'appt.list_'),
        ('consultations', 'Consultations', 'cons.today_'),
        ('lab', 'Laboratory', 'orders.lab'),
        ('radiology', 'Radiology', 'orders.radiology'),
        ('pharmacy', 'Pharmacy', 'pharm.rx_list'),
        ('admissions', 'Admissions', 'adm.list_'),
        ('beds', 'Rooms & Beds', 'adm.beds')
    ]),
    ('Hospital', [
        ('doctors', 'Doctors', 'hr.doctors'),
        ('staff', 'Staff', 'hr.staff'),
        ('departments', 'Departments & Services', 'admin.departments'),
        ('billing', 'Billing & Payments', 'bill.list_'),
        ('attendance', 'Attendance & Leave', 'hr.attendance'),
        ('inventory', 'Inventory', 'inv.items'),
        ('reports', 'Reports', 'rep.index'),
        ('complaints', 'Complaints', 'admin.complaints')
    ]),
    ('Administration', [
        ('users', 'Users & Permissions', 'admin.users'),
        ('settings', 'Hospital Settings', 'admin.settings')
    ]),
]

_last_reminder = [0.0]


def init_db(app):
    import sqlite3
    con = sqlite3.connect(app.config['DATABASE'], timeout=30)
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('PRAGMA busy_timeout=30000')
    con.execute('PRAGMA journal_mode=WAL')
    con.executescript(SCHEMA)

    for k, v in DEFAULT_SETTINGS.items():
        con.execute(
            'INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)',
            (k, v)
        )

    if not con.execute('SELECT 1 FROM role_perms LIMIT 1').fetchone():
        for role, mods in DEFAULT_PERMS.items():
            for m, lv in mods.items():
                con.execute(
                    'INSERT INTO role_perms(role,module,level) VALUES(?,?,?)',
                    (role, m, lv)
                )

    if not con.execute("SELECT 1 FROM users WHERE role='sysadmin'").fetchone():
        con.execute(
            "INSERT INTO users(name,email,password_hash,role,must_change,created_at) VALUES(?,?,?,?,?,?)",
            (
                'System Administrator',
                'admin@hospital.local',
                generate_password_hash('Admin@12345'),
                'sysadmin',
                1,
                now_()
            )
        )
        first = True
    else:
        first = False

    con.commit()
    con.close()
    return first


def now_():
    return dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def create_app(db_path=None, demo=True):
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    # Vercel allows writing only to /tmp
    if os.environ.get('VERCEL'):
        inst = '/tmp/hms-instance'
    else:
        inst = os.path.join(base, 'instance')

    os.makedirs(inst, exist_ok=True)
    app = Flask(__name__, instance_path=inst)

    app.config['DATABASE'] = (
        db_path
        or os.environ.get('HMS_DATABASE')
        or os.path.join(inst, 'hospital.db')
    )

    key_file = os.path.join(inst, 'secret.key')
    env_key = os.environ.get('HMS_SECRET_KEY', '').strip()

    if env_key:
        app.secret_key = env_key
    else:
        if not os.path.exists(key_file):
            with open(key_file, 'w', encoding='utf-8') as f:
                f.write(secrets.token_urlsafe(48))

        with open(key_file, encoding='utf-8') as f:
            app.secret_key = f.read().strip()

    secure_cookie = os.environ.get(
        'HMS_COOKIE_SECURE',
        '1' if os.environ.get('VERCEL') else '0'
    ).lower() in ('1', 'true', 'yes')

    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=secure_cookie,
        SESSION_COOKIE_SAMESITE='Lax',
        PERMANENT_SESSION_LIFETIME=dt.timedelta(hours=8),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        UPLOAD_DIR=os.path.join(inst, 'uploads')
    )

    os.makedirs(app.config['UPLOAD_DIR'], exist_ok=True)

    first = init_db(app)

    if first and demo:
        from .seed import seed_demo
        with app.app_context():
            seed_demo()
            g.db.commit()

    from . import (
        auth, dash, patients, appointments, hr, admin, clinical,
        orders, pharmacy, admissions, billing, inventory, reports, portal
    )

    for m in (
        auth, dash, patients, appointments, hr, admin, clinical,
        orders, pharmacy, admissions, billing, inventory, reports, portal
    ):
        app.register_blueprint(m.bp)

    @app.before_request
    def load_user():
        g.user = None
        uid = session.get('uid')

        if uid:
            g.user = q1(
                'SELECT * FROM users WHERE id=? AND active=1',
                (uid,)
            )
            if not g.user:
                session.pop('uid', None)

        if request.method == 'POST':
            tok = request.form.get('_csrf') or request.headers.get('X-CSRF')
            if not tok or not hmac.compare_digest(
                str(tok), str(session.get('csrf', ''))
            ):
                abort(400)

        if g.user and g.user['must_change'] and request.endpoint not in (
            'auth.password', 'auth.logout', 'static'
        ):
            return redirect(url_for('auth.password'))

        if g.user and g.user['role'] != 'patient':
            import time
            if time.time() - _last_reminder[0] > 300:
                _last_reminder[0] = time.time()
                send_reminders()

    @app.after_request
    def headers(resp):
        resp.headers['X-Content-Type-Options'] = 'nosniff'
        resp.headers['X-Frame-Options'] = 'DENY'
        resp.headers['Referrer-Policy'] = 'same-origin'
        resp.headers['Content-Security-Policy'] = (
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self'; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'none'"
        )
        resp.headers['Permissions-Policy'] = (
            'camera=(), microphone=(), geolocation=()'
        )
        resp.headers['X-Permitted-Cross-Domain-Policies'] = 'none'

        if request.is_secure:
            resp.headers['Strict-Transport-Security'] = (
                'max-age=31536000; includeSubDomains'
            )

        if request.endpoint != 'static':
            resp.headers['Cache-Control'] = 'no-store, max-age=0'

        resp.headers['Pragma'] = 'no-cache'
        return resp

    @app.teardown_request
    def finish(exc):
        d = g.pop('db', None)
        if d is not None:
            if exc is None:
                d.commit()
            else:
                d.rollback()
            d.close()

    @app.context_processor
    def inject():
        nav = []

        if g.get('user') and g.user['role'] != 'patient':
            for grp, items in NAV:
                vis = [
                    (m, label, ep)
                    for m, label, ep in items
                    if can(m)
                ]
                if vis:
                    nav.append((grp, vis))

        unread = (
            val(
                'SELECT COUNT(*) FROM notifications WHERE user_id=? AND read=0',
                (g.user['id'],)
            )
            if g.get('user') else 0
        )

        lp = os.path.join(app.config['UPLOAD_DIR'], 'logo')
        has_logo = os.path.exists(lp)

        return dict(
            has_logo=has_logo,
            logo_v=int(os.path.getmtime(lp)) if has_logo else 0,
            nav=nav,
            can=can,
            csrf=csrf_field,
            setting=setting,
            unread=unread,
            ROLES=ROLES,
            MODULES=MODULES,
            money=money,
            badge=badge,
            today=today,
            current_ep=request.endpoint or ''
        )

    app.jinja_env.globals.update(
        page_url=core.page_url,
        sort_url=core.sort_url
    )

    @app.template_filter('dt')
    def fmt_dt(v):
        return (v or '')[:16]

    for code, msg in (
        (400, 'Bad request or expired form. Please go back and try again.'),
        (403, 'You do not have permission to open this page.'),
        (404, 'The page you asked for was not found.'),
        (413, 'The uploaded file is too large.')
    ):
        app.register_error_handler(
            code,
            lambda e, c=code, m=msg: (
                render_template('error.html', code=c, message=m),
                c
            )
        )

    @app.route('/')
    def home():
        if not g.user:
            return redirect(url_for('auth.login'))
        return redirect(
            url_for('portal.home')
            if g.user['role'] == 'patient'
            else url_for('dash.index')
        )

    @app.route('/service-worker.js')
    def service_worker():
        from flask import send_from_directory
        resp = send_from_directory(
            app.static_folder,
            'service-worker.js',
            mimetype='application/javascript'
        )
        resp.headers['Service-Worker-Allowed'] = '/'
        resp.headers['Cache-Control'] = 'no-cache'
        return resp

    @app.route('/logo')
    def logo():
        p = os.path.join(app.config['UPLOAD_DIR'], 'logo')
        if os.path.exists(p):
            return send_file(p, mimetype='image/png', max_age=0)
        abort(404)

    @app.route('/notifications')
    def notifications():
        if not g.user:
            return redirect(url_for('auth.login'))
        rows = q(
            'SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100',
            (g.user['id'],)
        )
        return render_template(
            'notifications.html',
            rows=rows,
            portal=g.user['role'] == 'patient'
        )

    @app.route('/notifications/read', methods=['POST'])
    def notifications_read():
        if not g.user:
            abort(403)
        ex(
            'UPDATE notifications SET read=1 WHERE user_id=?',
            (g.user['id'],)
