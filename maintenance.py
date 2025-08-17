from flask import Blueprint, render_template, request, jsonify, redirect, url_for, flash
from flask_login import login_required, current_user
from app.models import Asset, WorkOrder, Department, Staff
from app.extensions import db
from app.security import require_permission, audit_log
from datetime import datetime, timedelta
import json

maintenance_bp = Blueprint('maintenance', __name__, url_prefix='/maintenance')

@maintenance_bp.route('/')
@login_required
@require_permission('maintenance.view')
def index():
    """Maintenance dashboard"""
    # Get critical work orders
    critical_orders = WorkOrder.get_critical_work_orders()
    
    # Get overdue work orders
    overdue_orders = WorkOrder.get_overdue_work_orders()
    
    # Get maintenance due assets
    due_assets = Asset.get_maintenance_due_assets()
    
    # Get statistics
    total_assets = Asset.query.count()
    total_work_orders = WorkOrder.query.count()
    in_progress_orders = WorkOrder.get_in_progress_work_orders().count()
    
    # Get work order statistics
    wo_stats = WorkOrder.get_work_order_statistics()
    
    return render_template('maintenance/dashboard.html',
                         critical_orders=critical_orders,
                         overdue_orders=overdue_orders,
                         due_assets=due_assets,
                         total_assets=total_assets,
                         total_work_orders=total_work_orders,
                         in_progress_orders=in_progress_orders,
                         wo_stats=wo_stats)

@maintenance_bp.route('/assets')
@login_required
@require_permission('maintenance.view')
def assets_list():
    """List all assets"""
    page = request.args.get('page', 1, type=int)
    department_id = request.args.get('department_id', '')
    condition = request.args.get('condition', '')
    
    query = Asset.query
    
    if department_id:
        query = query.filter(Asset.department_id == department_id)
    if condition:
        query = query.filter(Asset.condition == condition)
    
    assets = query.order_by(Asset.asset_no).paginate(
        page=page, per_page=20, error_out=False)
    
    departments = Department.query.all()
    
    return render_template('maintenance/assets_list.html', 
                         assets=assets, departments=departments)

@maintenance_bp.route('/assets/new', methods=['GET', 'POST'])
@login_required
@require_permission('maintenance.create')
def new_asset():
    """Create new asset"""
    if request.method == 'POST':
        data = request.form
        
        asset = Asset(
            asset_no=Asset.generate_asset_no(),
            name=data.get('name'),
            description=data.get('description'),
            type=data.get('type'),
            manufacturer=data.get('manufacturer'),
            serial_number=data.get('serial_number'),
            purchase_cost=float(data.get('purchase_cost', 0)),
            current_value=float(data.get('current_value', 0)),
            condition=data.get('condition'),
            department_id=data.get('department_id'),
            location=data.get('location'),
            last_maintenance_date=datetime.strptime(data.get('last_maintenance_date'), '%Y-%m-%d').date() if data.get('last_maintenance_date') else None,
            next_maintenance_date=datetime.strptime(data.get('next_maintenance_date'), '%Y-%m-%d').date() if data.get('next_maintenance_date') else None,
            maintenance_frequency_days=int(data.get('maintenance_frequency_days', 365))
        )
        
        db.session.add(asset)
        db.session.commit()
        
        audit_log('asset.created', asset.id, f"Created asset {asset.asset_no}")
        flash('Asset created successfully', 'success')
        return redirect(url_for('maintenance.asset_detail', asset_id=asset.id))
    
    departments = Department.query.all()
    return render_template('maintenance/new_asset.html', departments=departments)

@maintenance_bp.route('/assets/<int:asset_id>')
@login_required
@require_permission('maintenance.view')
def asset_detail(asset_id):
    """View asset details"""
    asset = Asset.query.get_or_404(asset_id)
    work_orders = WorkOrder.query.filter(WorkOrder.asset_id == asset_id).order_by(WorkOrder.created_at.desc()).limit(10)
    
    return render_template('maintenance/asset_detail.html', 
                         asset=asset, work_orders=work_orders)

@maintenance_bp.route('/assets/<int:asset_id>/edit', methods=['GET', 'POST'])
@login_required
@require_permission('maintenance.edit')
def edit_asset(asset_id):
    """Edit asset"""
    asset = Asset.query.get_or_404(asset_id)
    
    if request.method == 'POST':
        data = request.form
        
        asset.name = data.get('name')
        asset.description = data.get('description')
        asset.type = data.get('type')
        asset.manufacturer = data.get('manufacturer')
        asset.serial_number = data.get('serial_number')
        asset.purchase_cost = float(data.get('purchase_cost', 0))
        asset.current_value = float(data.get('current_value', 0))
        asset.condition = data.get('condition')
        asset.department_id = data.get('department_id')
        asset.location = data.get('location')
        asset.last_maintenance_date = datetime.strptime(data.get('last_maintenance_date'), '%Y-%m-%d').date() if data.get('last_maintenance_date') else None
        asset.next_maintenance_date = datetime.strptime(data.get('next_maintenance_date'), '%Y-%m-%d').date() if data.get('next_maintenance_date') else None
        asset.maintenance_frequency_days = int(data.get('maintenance_frequency_days', 365))
        
        db.session.commit()
        
        audit_log('asset.updated', asset.id, f"Updated asset {asset.asset_no}")
        flash('Asset updated successfully', 'success')
        return redirect(url_for('maintenance.asset_detail', asset_id=asset.id))
    
    departments = Department.query.all()
    return render_template('maintenance/edit_asset.html', 
                         asset=asset, departments=departments)

@maintenance_bp.route('/work-orders')
@login_required
@require_permission('maintenance.view')
def work_orders_list():
    """List all work orders"""
    page = request.args.get('page', 1, type=int)
    status = request.args.get('status', '')
    category = request.args.get('category', '')
    
    query = WorkOrder.query
    
    if status:
        query = query.filter(WorkOrder.status == status)
    if category:
        query = query.filter(WorkOrder.category == category)
    
    work_orders = query.order_by(WorkOrder.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False)
    
    return render_template('maintenance/work_orders_list.html', work_orders=work_orders)

@maintenance_bp.route('/work-orders/new', methods=['GET', 'POST'])
@login_required
@require_permission('maintenance.create')
def new_work_order():
    """Create new work order"""
    if request.method == 'POST':
        data = request.form
        
        work_order = WorkOrder(
            work_order_no=WorkOrder.generate_work_order_no(),
            title=data.get('title'),
            description=data.get('description'),
            category=data.get('category'),
            priority=data.get('priority'),
            asset_id=data.get('asset_id'),
            location=data.get('location'),
            requested_date=datetime.strptime(data.get('requested_date'), '%Y-%m-%d').date(),
            scheduled_date=datetime.strptime(data.get('scheduled_date'), '%Y-%m-%d').date() if data.get('scheduled_date') else None,
            estimated_hours=float(data.get('estimated_hours', 0)),
            notes=data.get('notes'),
            status='open'
        )
        
        db.session.add(work_order)
        db.session.commit()
        
        audit_log('work_order.created', work_order.id, f"Created work order {work_order.work_order_no}")
        flash('Work order created successfully', 'success')
        return redirect(url_for('maintenance.work_order_detail', work_order_id=work_order.id))
    
    assets = Asset.query.all()
    staff = Staff.query.filter(Staff.department.has(type='maintenance')).all()
    
    return render_template('maintenance/new_work_order.html',
                         assets=assets, staff=staff)

@maintenance_bp.route('/work-orders/<int:work_order_id>')
@login_required
@require_permission('maintenance.view')
def work_order_detail(work_order_id):
    """View work order details"""
    work_order = WorkOrder.query.get_or_404(work_order_id)
    return render_template('maintenance/work_order_detail.html', work_order=work_order)

@maintenance_bp.route('/work-orders/<int:work_order_id>/edit', methods=['GET', 'POST'])
@login_required
@require_permission('maintenance.edit')
def edit_work_order(work_order_id):
    """Edit work order"""
    work_order = WorkOrder.query.get_or_404(work_order_id)
    
    if request.method == 'POST':
        data = request.form
        
        work_order.title = data.get('title')
        work_order.description = data.get('description')
        work_order.category = data.get('category')
        work_order.priority = data.get('priority')
        work_order.asset_id = data.get('asset_id')
        work_order.location = data.get('location')
        work_order.requested_date = datetime.strptime(data.get('requested_date'), '%Y-%m-%d').date()
        work_order.scheduled_date = datetime.strptime(data.get('scheduled_date'), '%Y-%m-%d').date() if data.get('scheduled_date') else None
        work_order.estimated_hours = float(data.get('estimated_hours', 0))
        work_order.notes = data.get('notes')
        
        db.session.commit()
        
        audit_log('work_order.updated', work_order.id, f"Updated work order {work_order.work_order_no}")
        flash('Work order updated successfully', 'success')
        return redirect(url_for('maintenance.work_order_detail', work_order_id=work_order.id))
    
    assets = Asset.query.all()
    staff = Staff.query.filter(Staff.department.has(type='maintenance')).all()
    
    return render_template('maintenance/edit_work_order.html',
                         work_order=work_order, assets=assets, staff=staff)

@maintenance_bp.route('/work-orders/<int:work_order_id>/assign', methods=['POST'])
@login_required
@require_permission('maintenance.edit')
def assign_work_order(work_order_id):
    """Assign work order to staff"""
    work_order = WorkOrder.query.get_or_404(work_order_id)
    assigned_to_id = request.form.get('assigned_to_id')
    
    work_order.assign_work_order(assigned_to_id)
    db.session.commit()
    
    audit_log('work_order.assigned', work_order.id, f"Assigned work order {work_order.work_order_no}")
    flash('Work order assigned successfully', 'success')
    return redirect(url_for('maintenance.work_order_detail', work_order_id=work_order.id))

@maintenance_bp.route('/work-orders/<int:work_order_id>/start', methods=['POST'])
@login_required
@require_permission('maintenance.edit')
def start_work_order(work_order_id):
    """Start work order"""
    work_order = WorkOrder.query.get_or_404(work_order_id)
    
    work_order.start_work()
    db.session.commit()
    
    audit_log('work_order.started', work_order.id, f"Started work order {work_order.work_order_no}")
    flash('Work order started successfully', 'success')
    return redirect(url_for('maintenance.work_order_detail', work_order_id=work_order.id))

@maintenance_bp.route('/work-orders/<int:work_order_id>/complete', methods=['POST'])
@login_required
@require_permission('maintenance.edit')
def complete_work_order(work_order_id):
    """Complete work order"""
    work_order = WorkOrder.query.get_or_404(work_order_id)
    
    data = request.form
    work_order.complete_work(
        completed_date=datetime.strptime(data.get('completed_date'), '%Y-%m-%d').date(),
        labor_cost=float(data.get('labor_cost', 0)),
        parts_cost=float(data.get('parts_cost', 0)),
        notes=data.get('completion_notes')
    )
    db.session.commit()
    
    audit_log('work_order.completed', work_order.id, f"Completed work order {work_order.work_order_no}")
    flash('Work order completed successfully', 'success')
    return redirect(url_for('maintenance.work_order_detail', work_order_id=work_order.id))

@maintenance_bp.route('/reports')
@login_required
@require_permission('maintenance.view')
def reports():
    """Maintenance reports"""
    # Get asset statistics
    asset_stats = Asset.get_asset_statistics()
    
    # Get work order statistics
    wo_stats = WorkOrder.get_work_order_statistics()
    
    # Get maintenance due assets
    due_assets = Asset.get_maintenance_due_assets()
    
    # Get overdue work orders
    overdue_orders = WorkOrder.get_overdue_work_orders()
    
    return render_template('maintenance/reports.html',
                         asset_stats=asset_stats,
                         wo_stats=wo_stats,
                         due_assets=due_assets,
                         overdue_orders=overdue_orders)

# API endpoints
@maintenance_bp.route('/api/assets')
@login_required
@require_permission('maintenance.view')
def api_assets():
    """Get assets for API"""
    page = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    
    assets = Asset.query.order_by(Asset.asset_no).paginate(
        page=page, per_page=limit, error_out=False)
    
    return jsonify({
        'assets': [{
            'id': a.id,
            'asset_no': a.asset_no,
            'name': a.name,
            'type': a.type,
            'condition': a.condition,
            'location': a.location,
            'next_maintenance_date': a.next_maintenance_date.isoformat() if a.next_maintenance_date else None
        } for a in assets.items],
        'total': assets.total,
        'pages': assets.pages,
        'current_page': assets.page
    })

@maintenance_bp.route('/api/work-orders')
@login_required
@require_permission('maintenance.view')
def api_work_orders():
    """Get work orders for API"""
    page = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    
    work_orders = WorkOrder.query.order_by(WorkOrder.created_at.desc()).paginate(
        page=page, per_page=limit, error_out=False)
    
    return jsonify({
        'work_orders': [{
            'id': wo.id,
            'work_order_no': wo.work_order_no,
            'title': wo.title,
            'category': wo.category,
            'priority': wo.priority,
            'status': wo.status,
            'requested_date': wo.requested_date.isoformat()
        } for wo in work_orders.items],
        'total': work_orders.total,
        'pages': work_orders.pages,
        'current_page': work_orders.page
    })

@maintenance_bp.route('/api/statistics')
@login_required
@require_permission('maintenance.view')
def api_statistics():
    """Get maintenance statistics"""
    # Get asset statistics
    asset_stats = Asset.get_asset_statistics()
    
    # Get work order statistics
    wo_stats = WorkOrder.get_work_order_statistics()
    
    return jsonify({
        'asset_stats': asset_stats,
        'work_order_stats': wo_stats
    })

@maintenance_bp.route('/api/maintenance-due')
@login_required
@require_permission('maintenance.view')
def api_maintenance_due():
    """Get assets due for maintenance"""
    assets = Asset.get_maintenance_due_assets()
    
    return jsonify({
        'assets': [{
            'id': a.id,
            'asset_no': a.asset_no,
            'name': a.name,
            'next_maintenance_date': a.next_maintenance_date.isoformat(),
            'days_until_maintenance': a.days_until_next_maintenance
        } for a in assets]
    })
