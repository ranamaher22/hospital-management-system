import datetime as dt
from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from .core import (q, q1, ex, val, now, today, need, can, audit, notify, F, form_data, check_required, render_form, listing, like, badge, link, btn, acts, valid_date)

bp = Blueprint('inv', __name__)
LOCS = ['Main Store', 'Pharmacy', 'Ward', 'Emergency', 'Laboratory']

def stock(item_id, loc=None):
    if loc: return val('SELECT qty FROM inv_stock WHERE item_id=? AND location=?', (item_id, loc))
    return val('SELECT SUM(qty) FROM inv_stock WHERE item_id=?', (item_id,))

def set_stock(item_id, loc, delta):
    ex('INSERT INTO inv_stock(item_id,location,qty) VALUES(?,?,?) ON CONFLICT(item_id,location) DO UPDATE SET qty=qty+?', (item_id, loc, delta, delta))

def tabs(active):
    from markupsafe import Markup
    items = [('inv.items', 'Items'), ('inv.alerts', 'Alerts'), ('inv.movements', 'Stock movements'), ('inv.categories', 'Categories'), ('inv.suppliers', 'Suppliers')]
    return Markup('<div class="tabs">%s</div>' % ''.join('<a class="%s" href="%s">%s</a>' % ('on' if ep == active else '', url_for(ep), n) for ep, n in items))

def item_rows(where='WHERE i.active=1', params=()):
    return q('SELECT i.*, c.name cat, s.name sup, COALESCE((SELECT SUM(qty) FROM inv_stock t WHERE t.item_id=i.id),0) total FROM inv_items i LEFT JOIN inv_categories c ON c.id=i.category_id LEFT JOIN suppliers s ON s.id=i.supplier_id ' + where, params)

@bp.route('/inventory')
@need('inventory')
def items():
    a = request.args; where, params = 'WHERE i.active=1', []
    if a.get('q'): where += ' AND i.name LIKE ?'; params.append(like(a['q']))
    if a.get('category_id'): where += ' AND i.category_id=?'; params.append(a['category_id'])
    rows, pager = listing('i.*, c.name cat, s.name sup, COALESCE((SELECT SUM(qty) FROM inv_stock t WHERE t.item_id=i.id),0) total', 'inv_items i LEFT JOIN inv_categories c ON c.id=i.category_id LEFT JOIN suppliers s ON s.id=i.supplier_id',
                          where, params, {'name': 'i.name', 'cat': 'c.name', 'qty': 'total'}, 'i.name')
    soon = (dt.date.today() + dt.timedelta(days=60)).isoformat(); out = []
    for r in rows:
        locs = ', '.join('%s: %d' % (s['location'], s['qty']) for s in q('SELECT * FROM inv_stock WHERE item_id=? AND qty>0', (r['id'],))) or '—'
        fl = []
        if r['total'] <= r['reorder_level']: fl.append(badge('Low'))
        if r['expiry'] and r['expiry'] < today(): fl.append(badge('Expired'))
        elif r['expiry'] and r['expiry'] <= soon: fl.append(badge('Expiring'))
        out.append([link(url_for('inv.item', iid=r['id']), r['name']), r['cat'] or '—', r['sup'] or '—', '%s %s' % (r['total'], r['unit']), locs, r['reorder_level'], r['expiry'] or '—', acts(*fl), link(url_for('inv.item', iid=r['id']), 'Open', 'btn sm')])
    cats = [(c['id'], c['name']) for c in q('SELECT * FROM inv_categories ORDER BY name')]
    return render_template('list.html', title='Inventory', rows=out, pager=pager, before=tabs('inv.items'),
        cols=[('Item', 'name'), ('Category', 'cat'), ('Supplier', None), ('Total stock', 'qty'), ('By location', None), ('Reorder at', None), ('Expiry', None), ('Alerts', None), ('', None)],
        filter_fields=[F('q', 'Search'), F('category_id', 'Category', 'select', options=cats)], actions=link(url_for('inv.item_new'), '+ Add item', 'btn primary') if can('inventory', 'w') else '')

def item_fields():
    cats = [('', '—')] + [(c['id'], c['name']) for c in q('SELECT * FROM inv_categories ORDER BY name')]; sups = [('', '—')] + [(s['id'], s['name']) for s in q('SELECT * FROM suppliers ORDER BY name')]
    return [F('name', 'Item name', required=True), F('category_id', 'Category', 'select', options=cats), F('supplier_id', 'Supplier', 'select', options=sups), F('unit', 'Unit'),
            F('reorder_level', 'Reorder level (low-stock alert)', 'number', required=True), F('expiry', 'Expiry date (if any)', 'date')]

@bp.route('/inventory/new', methods=['GET', 'POST'])
@need('inventory', 'w')
def item_new():
    fl = item_fields(); vals = {'unit': 'unit', 'reorder_level': '10'}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if vals['expiry'] and not valid_date(vals['expiry']): errs.append('Expiry date is not valid.')
        if errs:
            for e in errs: flash(e, 'error')
        else:
            iid = ex('INSERT INTO inv_items(name,category_id,supplier_id,unit,reorder_level,expiry) VALUES(?,?,?,?,?,?)', (vals['name'], vals['category_id'] or None, vals['supplier_id'] or None, vals['unit'], int(float(vals['reorder_level'])), vals['expiry'] or None))
            audit('Added inventory item', vals['name']); flash('Item added. Record its first stock below.', 'success'); return redirect(url_for('inv.item', iid=iid))
    return render_form('Add inventory item', fl, vals, 'Add item', url_for('inv.items'))

@bp.route('/inventory/<int:iid>/edit', methods=['GET', 'POST'])
@need('inventory', 'w')
def item_edit(iid):
    it = q1('SELECT * FROM inv_items WHERE id=?', (iid,))
    if not it: abort(404)
    fl = item_fields(); vals = dict(it)
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if vals['expiry'] and not valid_date(vals['expiry']): errs.append('Expiry date is not valid.')
        if errs:
            for e in errs: flash(e, 'error')
        else:
            ex('UPDATE inv_items SET name=?,category_id=?,supplier_id=?,unit=?,reorder_level=?,expiry=? WHERE id=?', (vals['name'], vals['category_id'] or None, vals['supplier_id'] or None, vals['unit'], int(float(vals['reorder_level'])), vals['expiry'] or None, iid))
            audit('Edited inventory item', vals['name']); flash('Item updated.', 'success'); return redirect(url_for('inv.item', iid=iid))
    return render_form('Edit item', fl, vals, 'Save changes', url_for('inv.item', iid=iid))

@bp.route('/inventory/<int:iid>')
@need('inventory')
def item(iid):
    it = q1('SELECT i.*, c.name cat, s.name sup FROM inv_items i LEFT JOIN inv_categories c ON c.id=i.category_id LEFT JOIN suppliers s ON s.id=i.supplier_id WHERE i.id=?', (iid,))
    if not it: abort(404)
    return render_template('inv_item.html', title=it['name'], it=it, total=stock(iid), locs=[(l, stock(iid, l)) for l in LOCS], moves=q('SELECT m.*, u.name uname FROM inv_moves m LEFT JOIN users u ON u.id=m.by_user WHERE item_id=? ORDER BY m.id DESC LIMIT 25', (iid,)), LOCS=LOCS, w=can('inventory', 'w'))

@bp.route('/inventory/<int:iid>/move', methods=['POST'])
@need('inventory', 'w')
def move(iid):
    it = q1('SELECT * FROM inv_items WHERE id=?', (iid,)); f = request.form
    if not it: abort(404)
    kind = f.get('kind'); a, b = f.get('from_loc', ''), f.get('to_loc', ''); note = f.get('note', '').strip(); err = ''
    try: qty = int(f.get('qty', '0'))
    except ValueError: qty = 0
    if kind not in ('in', 'out', 'transfer', 'adjust'): err = 'Choose a movement type.'
    elif kind == 'adjust':
        if qty < 0 or a not in LOCS or not note: err = 'Choose a location, enter the counted quantity (0 or more) and a reason.'
        else: delta = qty - stock(iid, a); set_stock(iid, a, delta); ex('INSERT INTO inv_moves(item_id,kind,qty,to_loc,note,by_user,created_at) VALUES(?,?,?,?,?,?,?)', (iid, 'adjust', delta, a, note, g.user['id'], now()))
    elif qty <= 0: err = 'Quantity must be more than zero.'
    elif kind == 'in':
        if b not in LOCS: err = 'Choose the receiving location.'
        else: set_stock(iid, b, qty); ex('INSERT INTO inv_moves(item_id,kind,qty,to_loc,note,by_user,created_at) VALUES(?,?,?,?,?,?,?)', (iid, 'in', qty, b, note, g.user['id'], now()))
    elif a not in LOCS or (kind == 'transfer' and (b not in LOCS or a == b)): err = 'Choose valid locations.'
    elif qty > stock(iid, a): err = 'Not enough stock in %s (available: %d).' % (a, stock(iid, a))
    else:
        set_stock(iid, a, -qty)
        if kind == 'transfer': set_stock(iid, b, qty)
        ex('INSERT INTO inv_moves(item_id,kind,qty,from_loc,to_loc,note,by_user,created_at) VALUES(?,?,?,?,?,?,?,?)', (iid, kind, qty, a, b if kind == 'transfer' else None, note, g.user['id'], now()))
    if err: flash(err, 'error')
    else:
        audit('Stock %s' % kind, '%s × %s' % (it['name'], qty)); flash('Stock updated.', 'success')
        if stock(iid) <= it['reorder_level']: notify('Low stock: %s (%d left)' % (it['name'], stock(iid)), url_for('inv.item', iid=iid), role='store')
    return redirect(url_for('inv.item', iid=iid))

@bp.route('/inventory/alerts')
@need('inventory')
def alerts():
    soon = (dt.date.today() + dt.timedelta(days=60)).isoformat(); out = []
    for r in item_rows():
        if r['total'] <= r['reorder_level']: out.append([link(url_for('inv.item', iid=r['id']), r['name']), 'Low stock', '%s left (reorder at %s)' % (r['total'], r['reorder_level']), badge('Low')])
        if r['expiry'] and r['expiry'] < today(): out.append([link(url_for('inv.item', iid=r['id']), r['name']), 'Expired', r['expiry'], badge('Expired')])
        elif r['expiry'] and r['expiry'] <= soon: out.append([link(url_for('inv.item', iid=r['id']), r['name']), 'Expires soon', r['expiry'], badge('Expiring')])
    return render_template('list.html', title='Inventory alerts', rows=out, pager=None, before=tabs('inv.alerts'), cols=[('Item', None), ('Alert', None), ('Details', None), ('', None)], empty='No alerts. Stock levels are fine.')

@bp.route('/inventory/movements')
@need('inventory')
def movements():
    where, params = 'WHERE 1=1', []
    if request.args.get('kind'): where += ' AND m.kind=?'; params.append(request.args['kind'])
    rows, pager = listing('m.*, i.name iname, u.name uname', 'inv_moves m JOIN inv_items i ON i.id=m.item_id LEFT JOIN users u ON u.id=m.by_user', where, params, {'date': 'm.id'}, 'm.id DESC', per=25)
    out = [[r['created_at'][:16], r['iname'], badge(r['kind'].capitalize()), r['qty'], r['from_loc'] or '—', r['to_loc'] or '—', r['note'] or '', r['uname'] or ''] for r in rows]
    return render_template('list.html', title='Stock movements', rows=out, pager=pager, before=tabs('inv.movements'), cols=[('Date', 'date'), ('Item', None), ('Type', None), ('Qty', None), ('From', None), ('To', None), ('Note', None), ('By', None)],
                           filter_fields=[F('kind', 'Type', 'select', options=[('in', 'Stock in'), ('out', 'Stock out'), ('transfer', 'Transfer'), ('adjust', 'Adjustment')])])

def simple_page(table, title, active, cols, fields, rows_fn):
    if request.method == 'POST':
        if not can('inventory', 'w'): abort(403)
        v = {f[0]: request.form.get(f[0], '').strip() for f in fields}
        if not v[fields[0][0]]: flash('The name is required.', 'error')
        elif table == 'inv_categories' and q1('SELECT 1 FROM inv_categories WHERE lower(name)=lower(?)', (v['name'],)): flash('This category already exists.', 'error')
        else:
            ex('INSERT INTO %s(%s) VALUES(%s)' % (table, ','.join(v), ','.join('?' * len(v))), list(v.values())); audit('Added ' + title.lower(), v['name']); flash('Added.', 'success')
        return redirect(request.path)
    from markupsafe import Markup
    from .core import csrf_field
    form = Markup('<div class="card"><form method="post" class="filters">%s%s<button class="btn primary">Add</button></form></div>' % (csrf_field(), ''.join('<div class="field"><label>%s</label><input name="%s"></div>' % (f[1], f[0]) for f in fields))) if can('inventory', 'w') else ''
    return render_template('list.html', title=title, rows=rows_fn(), pager=None, before=tabs(active) + form, cols=cols)

@bp.route('/inventory/categories', methods=['GET', 'POST'])
@need('inventory')
def categories():
    return simple_page('inv_categories', 'Categories', 'inv.categories', [('Category', None), ('Items', None)], [('name', 'New category')],
                       lambda: [[c['name'], val('SELECT COUNT(*) FROM inv_items WHERE category_id=?', (c['id'],))] for c in q('SELECT * FROM inv_categories ORDER BY name')])

@bp.route('/inventory/suppliers', methods=['GET', 'POST'])
@need('inventory')
def suppliers():
    return simple_page('suppliers', 'Suppliers', 'inv.suppliers', [('Supplier', None), ('Phone', None), ('Email', None), ('Items', None)], [('name', 'Supplier name'), ('phone', 'Phone'), ('email', 'Email')],
                       lambda: [[s['name'], s['phone'] or '—', s['email'] or '—', val('SELECT COUNT(*) FROM inv_items WHERE supplier_id=?', (s['id'],))] for s in q('SELECT * FROM suppliers ORDER BY name')])
