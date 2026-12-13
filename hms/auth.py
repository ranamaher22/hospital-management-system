import datetime as dt
from urllib.parse import urlsplit
import hmac
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, g
from werkzeug.security import check_password_hash, generate_password_hash
from .core import q, q1, ex, val, now, audit, notify, strong_password, csrf_token

bp = Blueprint('auth', __name__)

@bp.route('/login', methods=['GET', 'POST'])
def login():
    if g.user: return redirect(url_for('home'))
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower(); pw = request.form.get('password', '')
        u = q1('SELECT * FROM users WHERE lower(email)=?', (email,))
        if u and u['locked_until'] and u['locked_until'] > now():
            flash('Too many failed attempts. Try again in a few minutes.', 'error')
        elif u and u['active'] and check_password_hash(u['password_hash'], pw):
            remember = bool(request.form.get('remember'))
            session.clear(); session['uid'] = u['id']; session.permanent = remember; csrf_token()
            ex('UPDATE users SET failed=0, locked_until=NULL, last_login=? WHERE id=?', (now(), u['id']))
            g.user = u; audit('Login', u['email'])
            nxt = request.args.get('next', '')
            parsed = urlsplit(nxt)
            if nxt.startswith('/') and not nxt.startswith('//') and not parsed.netloc and not parsed.scheme and '\\' not in nxt:
                return redirect(nxt)
            return redirect(url_for('home'))
        else:
            if u:
                f = (u['failed'] or 0) + 1
                lock = (dt.datetime.now() + dt.timedelta(minutes=10)).strftime('%Y-%m-%d %H:%M:%S') if f >= 5 else None
                ex('UPDATE users SET failed=?, locked_until=? WHERE id=?', (0 if lock else f, lock, u['id']))
            flash('Wrong email or password, or the account is deactivated.', 'error')
    demo = val("SELECT value FROM settings WHERE key='demo_loaded'", (), '0') == '1'
    return render_template('login.html', demo=demo)

@bp.route('/logout', methods=['POST'])
def logout():
    if g.user: audit('Logout')
    session.clear(); return redirect(url_for('auth.login'))

@bp.route('/forgot', methods=['GET', 'POST'])
def forgot():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        u = q1('SELECT * FROM users WHERE lower(email)=? AND active=1', (email,))
        if u:
            notify('Password reset requested by %s (%s)' % (u['name'], u['email']), '/users', role='sysadmin')
            notify('Password reset requested by %s (%s)' % (u['name'], u['email']), '/users', role='hospadmin')
        flash('If the account exists, the administrator has been notified and will give you a new temporary password.', 'info')
        return redirect(url_for('auth.login'))
    return render_template('forgot.html')

@bp.route('/password', methods=['GET', 'POST'])
def password():
    if not g.user: return redirect(url_for('auth.login'))
    if request.method == 'POST':
        cur, new, conf = request.form.get('current', ''), request.form.get('new', ''), request.form.get('confirm', '')
        err = ''
        if not check_password_hash(g.user['password_hash'], cur): err = 'Current password is wrong.'
        elif new != conf: err = 'The new passwords do not match.'
        else: err = strong_password(new)
        if err: flash(err, 'error')
        else:
            ex('UPDATE users SET password_hash=?, must_change=0 WHERE id=?', (generate_password_hash(new), g.user['id']))
            audit('Changed password'); flash('Password changed.', 'success')
            return redirect(url_for('home'))
    return render_template('password.html', forced=bool(g.user['must_change']), portal=g.user['role'] == 'patient')
