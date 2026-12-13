from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from .core import q, q1, val, today, need, can, audit, F, csv_response, valid_date, money, link, role_is, g

bp = Blueprint('rep', __name__)
RANGE = 'BETWEEN :s AND :e'
REPORTS = {
 'patients': ('Patient report', 'patients', "SELECT code AS 'Patient ID', name AS Name, gender AS Gender, dob AS 'Date of birth', phone AS Phone, status AS Status, date(created_at) AS Registered FROM patients WHERE date(created_at) " + RANGE + " ORDER BY id DESC", True),
 'appointments': ('Appointment report', 'appointments', "SELECT a.date AS Date, a.time AS Time, p.name AS Patient, u.name AS Doctor, COALESCE(d.name,'') AS Department, a.status AS Status FROM appointments a JOIN patients p ON p.id=a.patient_id JOIN users u ON u.id=a.doctor_id LEFT JOIN departments d ON d.id=a.dept_id WHERE a.date " + RANGE + " ORDER BY a.date, a.time", True),
 'doctors': ('Doctor report', 'doctors', "SELECT u.name AS Doctor, COALESCE(d.name,'') AS Department, COUNT(a.id) AS Appointments, COALESCE(SUM(a.status='Completed'),0) AS Completed, COALESCE(SUM(a.status='Cancelled'),0) AS Cancelled, COALESCE(SUM(a.status='No Show'),0) AS 'No show' FROM users u LEFT JOIN departments d ON d.id=u.dept_id LEFT JOIN appointments a ON a.doctor_id=u.id AND a.date " + RANGE + " WHERE u.role='doctor' GROUP BY u.id ORDER BY u.name", True),
 'departments': ('Department report', 'departments', "SELECT d.name AS Department, COUNT(a.id) AS Appointments, COALESCE(SUM(a.status='Completed'),0) AS Completed, (SELECT COUNT(*) FROM users u WHERE u.dept_id=d.id AND u.role='doctor') AS Doctors, (SELECT COUNT(*) FROM users u WHERE u.dept_id=d.id AND u.role NOT IN ('doctor','patient')) AS Staff FROM departments d LEFT JOIN appointments a ON a.dept_id=d.id AND a.date " + RANGE + " GROUP BY d.id ORDER BY d.name", True),
 'lab': ('Laboratory report', 'lab', "SELECT date(o.created_at) AS Date, p.name AS Patient, o.name AS Test, o.priority AS Priority, o.status AS Status, COALESCE(o.approved_at,'') AS Approved FROM orders o JOIN patients p ON p.id=o.patient_id WHERE o.kind='lab' AND date(o.created_at) " + RANGE + " ORDER BY o.id DESC", True),
 'radiology': ('Radiology report', 'radiology', "SELECT date(o.created_at) AS Date, p.name AS Patient, o.name AS Examination, o.priority AS Priority, o.status AS Status, COALESCE(o.approved_at,'') AS Approved FROM orders o JOIN patients p ON p.id=o.patient_id WHERE o.kind='radiology' AND date(o.created_at) " + RANGE + " ORDER BY o.id DESC", True),
 'pharmacy': ('Pharmacy report (dispensed medicines)', 'pharmacy', "SELECT m.name AS Medicine, SUM(d.qty) AS 'Quantity dispensed', COUNT(DISTINCT i.rx_id) AS Prescriptions, COALESCE((SELECT SUM(qty) FROM batches b WHERE b.medicine_id=m.id AND b.expiry>=date('now')),0) AS 'In stock now' FROM dispensing d JOIN rx_items i ON i.id=d.rx_item_id JOIN medicines m ON m.id=i.medicine_id WHERE date(d.at) " + RANGE + " GROUP BY m.id ORDER BY 2 DESC", True),
 'attendance': ('Attendance report', 'attendance', "SELECT u.name AS Employee, COUNT(a.id) AS 'Days present', COALESCE(SUM(a.late_min>0),0) AS 'Late days', COALESCE(SUM(a.late_min),0) AS 'Late minutes', ROUND(COALESCE(SUM(a.hours),0),1) AS 'Total hours' FROM users u LEFT JOIN attendance a ON a.user_id=u.id AND a.date " + RANGE + " WHERE u.role!='patient' AND u.active=1 GROUP BY u.id ORDER BY u.name", True),
 'inventory': ('Inventory report', 'inventory', "SELECT i.name AS Item, COALESCE(c.name,'') AS Category, COALESCE((SELECT SUM(qty) FROM inv_stock t WHERE t.item_id=i.id),0) AS 'Total stock', i.reorder_level AS 'Reorder level', CASE WHEN COALESCE((SELECT SUM(qty) FROM inv_stock t WHERE t.item_id=i.id),0)<=i.reorder_level THEN 'LOW' ELSE 'OK' END AS Status, COALESCE(i.expiry,'') AS Expiry FROM inv_items i LEFT JOIN inv_categories c ON c.id=i.category_id WHERE i.active=1 ORDER BY i.name", False),
 'financial': ('Financial report', 'billing', "SELECT d AS Date, ROUND(SUM(inv),2) AS Invoiced, ROUND(SUM(pay),2) AS Collected, ROUND(SUM(ref),2) AS Refunds, ROUND(SUM(pay)-SUM(ref),2) AS 'Net revenue' FROM (SELECT date(created_at) d, total inv, 0 pay, 0 ref FROM invoices WHERE status!='Cancelled' UNION ALL SELECT date(created_at), 0, CASE kind WHEN 'payment' THEN amount ELSE 0 END, CASE kind WHEN 'refund' THEN amount ELSE 0 END FROM payments) WHERE d " + RANGE + " GROUP BY d ORDER BY d", True),
 'admissions': ('Admission report', 'admissions', "SELECT p.name AS Patient, a.status AS Status, COALESCE(a.admitted_at,'') AS Admitted, COALESCE(a.discharged_at,'') AS Discharged, CAST(ROUND(julianday(COALESCE(a.discharged_at, datetime('now'))) - julianday(a.admitted_at)) AS INTEGER) AS Days, COALESCE(u.name,'') AS Doctor FROM admissions a JOIN patients p ON p.id=a.patient_id LEFT JOIN users u ON u.id=a.doctor_id WHERE date(a.requested_at) " + RANGE + " ORDER BY a.id DESC", True),
}

def allowed(): return {k: v for k, v in REPORTS.items() if can(v[1])}

@bp.route('/reports')
@need('reports')
def index():
    return render_template('reports.html', title='Reports & analytics', reps=allowed())

@bp.route('/reports/<key>')
@need('reports')
def show(key):
    rep = allowed().get(key)
    if not rep: abort(403 if key in REPORTS else 404)
    title, module, sql, ranged = rep
    s = request.args.get('start', '') if valid_date(request.args.get('start', '')) else today()[:8] + '01'
    e = request.args.get('end', '') if valid_date(request.args.get('end', '')) else today()
    cur = __import__('flask').g.db if False else None
    from .core import db
    params = {'s': s, 'e': e}
    if role_is('doctor'):
        did = g.user['id']; params['doctor_id'] = did
        scope = {
            'patients': " AND id IN (SELECT patient_id FROM appointments WHERE doctor_id=:doctor_id AND status NOT IN ('Cancelled','No Show') UNION SELECT patient_id FROM consultations WHERE doctor_id=:doctor_id UNION SELECT patient_id FROM admissions WHERE doctor_id=:doctor_id AND status!='Cancelled')",
            'appointments': " AND a.doctor_id=:doctor_id",
            'doctors': " AND u.id=:doctor_id",
            'lab': " AND o.doctor_id=:doctor_id",
            'radiology': " AND o.doctor_id=:doctor_id",
            'admissions': " AND a.doctor_id=:doctor_id",
        }
        if key in scope:
            if key == 'doctors' and ' GROUP BY ' in sql:
                order_at = sql.index(' GROUP BY ')
                sql = sql[:order_at] + scope[key] + sql[order_at:]
            else:
                order_at = sql.rfind(' ORDER BY ')
                sql = sql[:order_at] + scope[key] + sql[order_at:] if order_at >= 0 else sql + scope[key]
        else:
            abort(403)
    c = db().execute(sql, params); header = [d[0] for d in c.description]; rows = [list(r) for r in c.fetchall()]
    if request.args.get('export') == 'csv':
        audit('Exported report', key); return csv_response('%s_%s_%s.csv' % (key, s, e), header, rows)
    return render_template('report.html', title=title, key=key, header=header, rows=rows, start=s, end=e, ranged=ranged)
