"""Core helpers: database, security (login, CSRF, RBAC), audit, notifications, listing and form helpers."""
import csv, io, math, secrets, sqlite3, datetime as dt, hmac
from functools import wraps
from flask import g, session, request, redirect, url_for, flash, abort, render_template, current_app, Response
from markupsafe import Markup, escape
from .schema import ROLES, MODULES, DEFAULT_PERMS, DEFAULT_SETTINGS

LV = {'': 0, 'r': 1, 'w': 2}

# ---------------------------------------------------------------- database
def db():
    if 'db' not in g:
        g.db = sqlite3.connect(current_app.config['DATABASE'], timeout=30)
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys=ON')
        g.db.execute('PRAGMA busy_timeout=30000')
        g.db.execute('PRAGMA synchronous=FULL')
    return g.db

def q(sql, a=()): return db().execute(sql, a).fetchall()
def q1(sql, a=()): return db().execute(sql, a).fetchone()
def ex(sql, a=()): return db().execute(sql, a).lastrowid
def val(sql, a=(), default=0):
    r = q1(sql, a)
    return r[0] if r is not None and r[0] is not None else default

def now(): return dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
def today(): return dt.date.today().isoformat()

def setting(key, default=''):
    cache = g.setdefault('_settings', {})
    if key not in cache:
        r = q1('SELECT value FROM settings WHERE key=?', (key,))
        cache[key] = r['value'] if r else DEFAULT_SETTINGS.get(key, default)
    return cache[key]

def set_setting(key, value):
    ex('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, value))
    g.pop('_settings', None)

# ---------------------------------------------------------------- permissions (RBAC)
def perm(module):
    u = g.get('user')
    if not u: return ''
    cache = g.setdefault('_perm', {})
    if module not in cache:
        r = q1('SELECT level FROM user_perms WHERE user_id=? AND module=?', (u['id'], module))
        if r is None:
            r = q1('SELECT level FROM role_perms WHERE role=? AND module=?', (u['role'], module))
        lvl = r['level'] if r else ''
        if u['role'] == 'patient' and module != 'portal': lvl = ''
        if u['role'] != 'patient' and module == 'portal': lvl = ''
        cache[module] = lvl
    return cache[module]

def can(module, level='r'): return LV.get(perm(module), 0) >= LV[level]

def need(module, level='r'):
    def deco(f):
        @wraps(f)
        def wrapper(*a, **k):
            if not g.user: return redirect(url_for('auth.login', next=request.path))
            if not can(module, level): abort(403)
            return f(*a, **k)
        return wrapper
    return deco

def staff_only(f):
    @wraps(f)
    def wrapper(*a, **k):
        if not g.user: return redirect(url_for('auth.login', next=request.path))
        if g.user['role'] == 'patient': abort(403)
        return f(*a, **k)
    return wrapper

def role_is(*roles): return bool(g.get('user')) and g.user['role'] in roles

def doctor_can_access_patient(patient_id):
    """Doctors may access patients linked to them by an appointment, consultation, or admission."""
    if not role_is('doctor'):
        return True
    did = g.user['id']
    return bool(q1("""SELECT 1 FROM patients p WHERE p.id=? AND (
        EXISTS (SELECT 1 FROM appointments a WHERE a.patient_id=p.id AND a.doctor_id=? AND a.status NOT IN ('Cancelled','No Show')) OR
        EXISTS (SELECT 1 FROM consultations c WHERE c.patient_id=p.id AND c.doctor_id=?) OR
        EXISTS (SELECT 1 FROM admissions ad WHERE ad.patient_id=p.id AND ad.doctor_id=? AND ad.status!='Cancelled')
    )""", (patient_id, did, did, did)))

def require_patient_access(patient_id):
    """Enforce doctor-to-patient access on the server for page and mutation routes."""
    if role_is('doctor') and not doctor_can_access_patient(patient_id):
        abort(404)

def doctor_patient_filter(alias='p'):
    """SQL predicate for lists; no client-side filtering is trusted."""
    if not role_is('doctor'):
        return '', []
    did = g.user['id']
    return (f" AND (EXISTS (SELECT 1 FROM appointments a WHERE a.patient_id={alias}.id AND a.doctor_id=? AND a.status NOT IN ('Cancelled','No Show')) "
            f"OR EXISTS (SELECT 1 FROM consultations c WHERE c.patient_id={alias}.id AND c.doctor_id=?) "
            f"OR EXISTS (SELECT 1 FROM admissions ad WHERE ad.patient_id={alias}.id AND ad.doctor_id=? AND ad.status!='Cancelled'))"), [did, did, did]

def csrf_token():
    if 'csrf' not in session: session['csrf'] = secrets.token_hex(16)
    return session['csrf']

def csrf_field(): return Markup('<input type="hidden" name="_csrf" value="%s">' % csrf_token())

# ---------------------------------------------------------------- audit & notifications
def audit(action, details=''):
    u = g.get('user')
    ex('INSERT INTO audit_logs(user_id,user_name,action,details,ip,created_at) VALUES(?,?,?,?,?,?)',
       (u['id'] if u else None, u['name'] if u else '-', action, details, request.remote_addr, now()))

def notify(message, link='', user_id=None, role=None, patient_id=None):
    t = now(); ids = set()
    if user_id: ids.add(user_id)
    if role:
        ids |= {r['id'] for r in q('SELECT id FROM users WHERE role=? AND active=1', (role,))}
    if patient_id:
        ids |= {r['id'] for r in q('SELECT id FROM users WHERE patient_id=? AND active=1', (patient_id,))}
    for i in ids:
        ex('INSERT INTO notifications(user_id,message,link,created_at) VALUES(?,?,?,?)', (i, message, link, t))

def add_charge(patient_id, description, qty, unit_price, source, source_id=None):
    ex('INSERT INTO charges(patient_id,description,qty,unit_price,amount,source,source_id,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
       (patient_id, description, qty, unit_price, round(qty * unit_price, 2), source, source_id, g.user['id'] if g.get('user') else None, now()))

# ---------------------------------------------------------------- HTML snippets for tables
GOOD = {'Completed', 'Approved', 'Paid', 'Available', 'Dispensed', 'Discharged', 'Active', 'Confirmed', 'Present', 'Open', 'Handled'}
WARN = {'Pending', 'Unpaid', 'Requested', 'Cleaning', 'Reserved', 'Partially Paid', 'Sample Collected', 'Checked In', 'Maintenance',
        'Partially Dispensed', 'Scheduled', 'Late', 'Discharge Planned', 'New', 'On Leave', 'Low', 'Expiring'}
BAD = {'Cancelled', 'No Show', 'Inactive', 'Rejected', 'Absent', 'Expired', 'Out', 'Unavailable', 'Urgent', 'STAT'}

def badge(s):
    s = '' if s is None else str(s)
    cls = 'good' if s in GOOD else 'warn' if s in WARN else 'bad' if s in BAD else 'info'
    return Markup('<span class="badge %s">%s</span>' % (cls, escape(s)))

def link(url, text, cls=''):
    return Markup('<a class="%s" href="%s">%s</a>' % (cls, escape(url), escape(text)))

def btn(url, label, confirm=None, cls='btn sm', fields=None):
    extra = ''.join('<input type="hidden" name="%s" value="%s">' % (escape(k), escape(v)) for k, v in (fields or {}).items())
    c = ' data-confirm="%s"' % escape(confirm) if confirm else ''
    return Markup('<form method="post" action="%s" class="inline"%s>%s%s<button class="%s">%s</button></form>' %
                  (escape(url), c, csrf_field(), Markup(extra), cls, escape(label)))

def money(v):
    try: return '{:,.2f}'.format(float(v or 0))
    except (TypeError, ValueError): return '0.00'

def acts(*items): return Markup(' '.join(str(i) for i in items if i))

# ---------------------------------------------------------------- listing (search / sort / paginate)
def listing(select, frm, where='', params=(), sortable=None, default='1', per=15, sel=()):
    sortable = sortable or {}
    sort = request.args.get('sort', '')
    direction = 'DESC' if request.args.get('dir') == 'desc' else 'ASC'
    order = ('%s %s' % (sortable[sort], direction)) if sort in sortable else default
    page = max(1, request.args.get('page', 1, type=int) or 1)
    total = val('SELECT COUNT(*) FROM %s %s' % (frm, where), params)
    pages = max(1, math.ceil(total / per))
    page = min(page, pages)
    rows = q('SELECT %s FROM %s %s ORDER BY %s LIMIT %d OFFSET %d' % (select, frm, where, order, per, (page - 1) * per), list(sel) + list(params))
    return rows, dict(page=page, pages=pages, total=total, sort=sort, dir=direction.lower(), per=per)

def page_url(**over):
    args = {**(request.view_args or {}), **request.args.to_dict(), **over}
    return url_for(request.endpoint, **args)

def sort_url(key, pager):
    d = 'desc' if pager.get('sort') == key and pager.get('dir') == 'asc' else 'asc'
    return page_url(sort=key, dir=d, page=1)

def like(term): return '%' + term.replace('%', '').replace('_', '') + '%'

# ---------------------------------------------------------------- forms
def F(name, label, type='text', **kw):
    d = dict(name=name, label=label, type=type, required=False, options=[], placeholder='', help='', wide=False)
    d.update(kw); return d

def form_data(fields):
    out = {}
    for f in fields:
        if f['type'] == 'heading': continue
        v = request.form.get(f['name'], '')
        out[f['name']] = ('1' if v else '0') if f['type'] == 'checkbox' else v.strip()
    return out

def check_required(fields, data):
    errs = []
    for f in fields:
        if f.get('required') and not data.get(f['name']): errs.append('%s is required.' % f['label'])
    return errs

def page(template, **ctx): return render_template(template, **ctx)

def render_form(title, fields, values=None, submit='Save', cancel=None, note='', **ctx):
    return render_template('form.html', title=title, fields=fields, values=values or {}, submit=submit, cancel=cancel, note=note, **ctx)

def csv_response(filename, header, rows):
    buf = io.StringIO(); w = csv.writer(buf); w.writerow(header)
    for r in rows: w.writerow(['' if c is None else c for c in r])
    return Response('\ufeff' + buf.getvalue(), mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=%s' % filename})

def valid_date(s):
    try: dt.date.fromisoformat(s); return True
    except (ValueError, TypeError): return False

def valid_time(s):
    try: dt.datetime.strptime(s, '%H:%M'); return True
    except (ValueError, TypeError): return False

def strong_password(p):
    if len(p) < 8: return 'Password must be at least 8 characters.'
    if not any(c.isalpha() for c in p) or not any(c.isdigit() for c in p): return 'Password must contain letters and numbers.'
    return ''

def temp_password(): return secrets.token_urlsafe(6) + '7a'

def age_of(dob):
    try:
        b = dt.date.fromisoformat(dob); t = dt.date.today()
        return t.year - b.year - ((t.month, t.day) < (b.month, b.day))
    except (ValueError, TypeError): return ''

def patient_label(p): return '%s · %s' % (p['code'], p['name'])
