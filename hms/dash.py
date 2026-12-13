import datetime as dt
from flask import Blueprint, render_template, g, redirect, url_for
from .core import q, q1, val, today, need, can, role_is

bp = Blueprint('dash', __name__)

def last_days(n=7):
    return [(dt.date.today() - dt.timedelta(days=i)).isoformat() for i in range(n - 1, -1, -1)]

@bp.route('/dashboard')
@need('dashboard')
def index():
    if g.user['role'] == 'patient': return redirect(url_for('portal.home'))
    t = today(); r = g.user['role']; me = g.user['id']
    k = []   # (label, value, link endpoint or None)
    admin_view = r in ('hospadmin', 'sysadmin')
    appts_today = val("SELECT COUNT(*) FROM appointments WHERE date=? AND status!='Cancelled'", (t,))
    rev = val("SELECT SUM(CASE kind WHEN 'refund' THEN -amount ELSE amount END) FROM payments WHERE date(created_at)=?", (t,))
    beds = lambda s: val('SELECT COUNT(*) FROM beds WHERE status=?', (s,))
    plab = val("SELECT COUNT(*) FROM orders WHERE kind='lab' AND status!='Approved' AND status!='Cancelled'")
    prad = val("SELECT COUNT(*) FROM orders WHERE kind='radiology' AND status!='Approved' AND status!='Cancelled'")
    if admin_view:
        k = [('Total patients', val('SELECT COUNT(*) FROM patients'), None), ("Today's appointments", appts_today, None),
             ('Total doctors', val("SELECT COUNT(*) FROM users WHERE role='doctor' AND active=1"), None),
             ('Total staff', val("SELECT COUNT(*) FROM users WHERE role!='patient' AND active=1"), None),
             ('Available beds', beds('Available'), None), ('Occupied beds', beds('Occupied'), None),
             ('Pending lab requests', plab, None), ('Pending radiology requests', prad, None), ("Today's revenue", '%.2f' % (rev or 0), None)]
    elif r == 'reception':
        k = [('Total patients', val('SELECT COUNT(*) FROM patients'), None), ("Today's appointments", appts_today, None),
             ('Waiting now', val("SELECT COUNT(*) FROM appointments WHERE date=? AND status='Checked In'", (t,)), None),
             ('Not yet arrived', val("SELECT COUNT(*) FROM appointments WHERE date=? AND status IN ('Pending','Confirmed')", (t,)), None)]
    elif r == 'doctor':
        k = [("My appointments today", val("SELECT COUNT(*) FROM appointments WHERE date=? AND doctor_id=? AND status!='Cancelled'", (t, me)), None),
             ('Waiting for me', val("SELECT COUNT(*) FROM appointments WHERE date=? AND doctor_id=? AND status='Checked In'", (t, me)), None),
             ('My pending lab/radiology', val("SELECT COUNT(*) FROM orders WHERE doctor_id=? AND status NOT IN ('Approved','Cancelled')", (me,)), None),
             ('My admitted patients', val("SELECT COUNT(*) FROM admissions WHERE doctor_id=? AND status IN ('Admitted','Discharge Planned')", (me,)), None)]
    elif r == 'nurse':
        k = [('Admitted patients', val("SELECT COUNT(*) FROM admissions WHERE status IN ('Admitted','Discharge Planned')"), None),
             ('Admission requests', val("SELECT COUNT(*) FROM admissions WHERE status='Requested'"), None),
             ('Available beds', beds('Available'), None), ('Beds being cleaned', beds('Cleaning'), None)]
    elif r == 'lab':
        k = [('Pending requests', val("SELECT COUNT(*) FROM orders WHERE kind='lab' AND status='Pending'"), None),
             ('In progress', val("SELECT COUNT(*) FROM orders WHERE kind='lab' AND status IN ('Sample Collected','In Progress')"), None),
             ('Waiting for approval', val("SELECT COUNT(*) FROM orders WHERE kind='lab' AND status='Completed'"), None)]
    elif r == 'radiology':
        k = [('Pending requests', val("SELECT COUNT(*) FROM orders WHERE kind='radiology' AND status='Pending'"), None),
             ('Scheduled / in progress', val("SELECT COUNT(*) FROM orders WHERE kind='radiology' AND status IN ('Scheduled','In Progress')"), None),
             ('Waiting for approval', val("SELECT COUNT(*) FROM orders WHERE kind='radiology' AND status='Completed'"), None)]
    elif r in ('pharmacist', 'store'):
        k = [('Pending prescriptions', val("SELECT COUNT(*) FROM prescriptions WHERE status IN ('Pending','Partially Dispensed')"), None),
             ('Low-stock medicines', val("SELECT COUNT(*) FROM medicines m WHERE active=1 AND COALESCE((SELECT SUM(qty) FROM batches b WHERE b.medicine_id=m.id AND b.expiry>=?),0) <= m.reorder_level", (t,)), None),
             ('Expired batches in stock', val('SELECT COUNT(*) FROM batches WHERE qty>0 AND expiry<?', (t,)), None)]
    elif r == 'accountant':
        k = [("Today's revenue", '%.2f' % (rev or 0), None), ('Unpaid invoices', val("SELECT COUNT(*) FROM invoices WHERE status IN ('Unpaid','Partially Paid')"), None),
             ('Outstanding balance', '%.2f' % val("SELECT SUM(total-paid) FROM invoices WHERE status IN ('Unpaid','Partially Paid')"), None),
             ('Patients with unbilled charges', val('SELECT COUNT(DISTINCT patient_id) FROM charges WHERE invoice_id IS NULL'), None)]
    elif r == 'hr':
        k = [('Active staff', val("SELECT COUNT(*) FROM users WHERE role!='patient' AND active=1"), None),
             ('Checked in today', val('SELECT COUNT(*) FROM attendance WHERE date=?', (t,)), None),
             ('Late today', val('SELECT COUNT(*) FROM attendance WHERE date=? AND late_min>0', (t,)), None),
             ('Pending leave requests', val("SELECT COUNT(*) FROM leaves WHERE status='Pending'"), None)]
    if admin_view or r == 'reception':
        chart_appt = [(d[5:], val("SELECT COUNT(*) FROM appointments WHERE date=? AND status!='Cancelled'", (d,))) for d in last_days()]
    elif r == 'doctor':
        chart_appt = [(d[5:], val("SELECT COUNT(*) FROM appointments WHERE date=? AND doctor_id=? AND status NOT IN ('Cancelled','No Show')", (d, me))) for d in last_days()]
    else:
        chart_appt = None
    chart_rev = [(d[5:], round(val("SELECT SUM(CASE kind WHEN 'refund' THEN -amount ELSE amount END) FROM payments WHERE date(created_at)=?", (d,))))
                 for d in last_days()] if (admin_view or r == 'accountant') else None
    activity = q('SELECT * FROM audit_logs ORDER BY id DESC LIMIT 8') if admin_view else []
    stock_alerts = q("SELECT m.name, COALESCE((SELECT SUM(qty) FROM batches b WHERE b.medicine_id=m.id AND b.expiry>=?),0) stock, m.reorder_level FROM medicines m "
                     "WHERE m.active=1 AND COALESCE((SELECT SUM(qty) FROM batches b WHERE b.medicine_id=m.id AND b.expiry>=?),0) <= m.reorder_level LIMIT 6", (t, t)) if (admin_view or r in ('pharmacist', 'store')) else []
    upcoming = q("SELECT a.time, p.name pname, a.status FROM appointments a JOIN patients p ON p.id=a.patient_id WHERE a.date=? AND a.doctor_id=? AND a.status!='Cancelled' ORDER BY a.time", (t, me)) if r == 'doctor' else []
    notes = q('SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 6', (me,))
    return render_template('dashboard.html', title='Dashboard', kpis=k, chart_appt=chart_appt, chart_rev=chart_rev, activity=activity,
                           stock_alerts=stock_alerts, upcoming=upcoming, notes=notes)
