"""
HR routes for staff management and scheduling
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app import db
from app.models.staff import Staff
from app.models.hr import Shift, LeaveRequest
from app.models.departments import Department
from app.models.roles import Role
from app.security import require_permission, audit_log
from datetime import datetime, timedelta
import json

hr_bp = Blueprint('hr', __name__)

@hr_bp.route('/')
@login_required
@require_permission('staff_manage')
def index():
    """HR dashboard"""
    today = datetime.now().date()
    
    # Staff statistics
    total_staff = Staff.query.filter_by(active=True).count()
    staff_by_department = db.session.query(
        Department.name,
        db.func.count(Staff.id).label('count')
    ).join(Staff, Department.id == Staff.department_id)\
     .filter(Staff.active == True)\
     .group_by(Department.id, Department.name).all()
    
    # Today's shifts
    today_shifts = Shift.query.filter_by(shift_date=today).all()
    
    # Pending leave requests
    pending_leave_requests = LeaveRequest.query.filter_by(status='pending').all()
    
    # Recent staff changes
    recent_staff = Staff.query.order_by(Staff.created_at.desc()).limit(10).all()
    
    return render_template('hr/index.html',
                         total_staff=total_staff,
                         staff_by_department=staff_by_department,
                         today_shifts=today_shifts,
                         pending_leave_requests=pending_leave_requests,
                         recent_staff=recent_staff)

@hr_bp.route('/staff')
@login_required
@require_permission('staff_manage')
def staff():
    """Staff list"""
    department_id = request.args.get('department_id', type=int)
    role_id = request.args.get('role_id', type=int)
    search = request.args.get('search', '')
    
    # Build query
    query = Staff.query.filter_by(active=True)
    
    if department_id:
        query = query.filter_by(department_id=department_id)
    if role_id:
        query = query.filter_by(role_id=role_id)
    if search:
        query = query.filter(
            db.or_(
                Staff.name.ilike(f'%{search}%'),
                Staff.email.ilike(f'%{search}%'),
                Staff.emp_no.ilike(f'%{search}%')
            )
        )
    
    staff_list = query.order_by(Staff.name).all()
    
    # Get departments and roles for filters
    departments = Department.get_active_departments()
    roles = Role.get_all_roles()
    
    return render_template('hr/staff.html',
                         staff_list=staff_list,
                         departments=departments,
                         roles=roles,
                         selected_department=department_id,
                         selected_role=role_id,
                         search=search)

@hr_bp.route('/staff/new', methods=['GET', 'POST'])
@login_required
@require_permission('staff_manage')
def new_staff():
    """Create new staff member"""
    if request.method == 'POST':
        try:
            # Create staff member
            staff = Staff(
                emp_no=request.form.get('emp_no'),
                name=request.form.get('name'),
                email=request.form.get('email'),
                phone=request.form.get('phone'),
                department_id=request.form.get('department_id'),
                role_id=request.form.get('role_id'),
                password=request.form.get('password')  # Will be hashed in __init__
            )
            
            db.session.add(staff)
            db.session.commit()
            
            audit_log('staff_create', 'Staff', staff.id, 
                     after_data=staff.to_dict())
            
            flash('Staff member created successfully!', 'success')
            return redirect(url_for('hr.staff_detail', staff_id=staff.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error creating staff member: {str(e)}', 'error')
    
    # Get departments and roles for form
    departments = Department.get_active_departments()
    roles = Role.get_all_roles()
    
    return render_template('hr/new_staff.html', departments=departments, roles=roles)

@hr_bp.route('/staff/<int:staff_id>')
@login_required
@require_permission('staff_manage')
def staff_detail(staff_id):
    """Staff detail"""
    staff = Staff.query.get_or_404(staff_id)
    
    # Get staff's shifts
    shifts = staff.shifts.order_by(Shift.shift_date.desc()).limit(10).all()
    
    # Get staff's leave requests
    leave_requests = staff.leave_requests.order_by(LeaveRequest.created_at.desc()).limit(10).all()
    
    return render_template('hr/staff_detail.html',
                         staff=staff,
                         shifts=shifts,
                         leave_requests=leave_requests)

@hr_bp.route('/staff/<int:staff_id>/edit', methods=['GET', 'POST'])
@login_required
@require_permission('staff_manage')
def edit_staff(staff_id):
    """Edit staff member"""
    staff = Staff.query.get_or_404(staff_id)
    
    if request.method == 'POST':
        try:
            before_data = staff.to_dict()
            
            # Update staff fields
            staff.emp_no = request.form.get('emp_no')
            staff.name = request.form.get('name')
            staff.email = request.form.get('email')
            staff.phone = request.form.get('phone')
            staff.department_id = request.form.get('department_id')
            staff.role_id = request.form.get('role_id')
            staff.active = request.form.get('active') == 'on'
            
            # Update password if provided
            if request.form.get('password'):
                staff.set_password(request.form.get('password'))
            
            db.session.commit()
            
            audit_log('staff_update', 'Staff', staff.id, 
                     before_data=before_data, after_data=staff.to_dict())
            
            flash('Staff member updated successfully!', 'success')
            return redirect(url_for('hr.staff_detail', staff_id=staff.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating staff member: {str(e)}', 'error')
    
    # Get departments and roles for form
    departments = Department.get_active_departments()
    roles = Role.get_all_roles()
    
    return render_template('hr/edit_staff.html', staff=staff, departments=departments, roles=roles)

@hr_bp.route('/shifts')
@login_required
@require_permission('schedule_manage')
def shifts():
    """Shifts management"""
    date = request.args.get('date')
    if date:
        date = datetime.strptime(date, '%Y-%m-%d').date()
    else:
        date = datetime.now().date()
    
    # Get shifts for the date
    shifts = Shift.query.filter_by(shift_date=date).order_by(Shift.start_time).all()
    
    # Get staff for assignment
    staff_list = Staff.query.filter_by(active=True).order_by(Staff.name).all()
    
    return render_template('hr/shifts.html', shifts=shifts, selected_date=date, staff_list=staff_list)

@hr_bp.route('/shifts/new', methods=['GET', 'POST'])
@login_required
@require_permission('schedule_manage')
def new_shift():
    """Create new shift"""
    if request.method == 'POST':
        try:
            # Create shift
            shift = Shift(
                staff_id=request.form.get('staff_id'),
                shift_date=datetime.strptime(request.form.get('shift_date'), '%Y-%m-%d').date(),
                start_time=datetime.strptime(request.form.get('start_time'), '%H:%M').time(),
                end_time=datetime.strptime(request.form.get('end_time'), '%H:%M').time(),
                shift_type=request.form.get('shift_type'),
                notes=request.form.get('notes')
            )
            
            db.session.add(shift)
            db.session.commit()
            
            audit_log('shift_create', 'Shift', shift.id, 
                     after_data=shift.to_dict())
            
            flash('Shift created successfully!', 'success')
            return redirect(url_for('hr.shifts'))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error creating shift: {str(e)}', 'error')
    
    # Get staff for form
    staff_list = Staff.query.filter_by(active=True).order_by(Staff.name).all()
    
    return render_template('hr/new_shift.html', staff_list=staff_list)

@hr_bp.route('/shifts/<int:shift_id>/edit', methods=['GET', 'POST'])
@login_required
@require_permission('schedule_manage')
def edit_shift(shift_id):
    """Edit shift"""
    shift = Shift.query.get_or_404(shift_id)
    
    if request.method == 'POST':
        try:
            before_data = shift.to_dict()
            
            # Update shift fields
            shift.staff_id = request.form.get('staff_id')
            shift.shift_date = datetime.strptime(request.form.get('shift_date'), '%Y-%m-%d').date()
            shift.start_time = datetime.strptime(request.form.get('start_time'), '%H:%M').time()
            shift.end_time = datetime.strptime(request.form.get('end_time'), '%H:%M').time()
            shift.shift_type = request.form.get('shift_type')
            shift.notes = request.form.get('notes')
            
            db.session.commit()
            
            audit_log('shift_update', 'Shift', shift.id, 
                     before_data=before_data, after_data=shift.to_dict())
            
            flash('Shift updated successfully!', 'success')
            return redirect(url_for('hr.shifts'))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating shift: {str(e)}', 'error')
    
    # Get staff for form
    staff_list = Staff.query.filter_by(active=True).order_by(Staff.name).all()
    
    return render_template('hr/edit_shift.html', shift=shift, staff_list=staff_list)

@hr_bp.route('/leave-requests')
@login_required
@require_permission('staff_manage')
def leave_requests():
    """Leave requests management"""
    status = request.args.get('status', 'all')
    
    if status == 'all':
        leave_requests = LeaveRequest.query.order_by(LeaveRequest.created_at.desc()).limit(50).all()
    else:
        leave_requests = LeaveRequest.query.filter_by(status=status)\
                                        .order_by(LeaveRequest.created_at.desc())\
                                        .limit(50).all()
    
    return render_template('hr/leave_requests.html', leave_requests=leave_requests, status=status)

@hr_bp.route('/leave-requests/<int:request_id>')
@login_required
@require_permission('staff_manage')
def leave_request_detail(request_id):
    """Leave request detail"""
    leave_request = LeaveRequest.query.get_or_404(request_id)
    
    return render_template('hr/leave_request_detail.html', leave_request=leave_request)

@hr_bp.route('/leave-requests/<int:request_id>/approve', methods=['POST'])
@login_required
@require_permission('staff_manage')
def approve_leave_request(request_id):
    """Approve leave request"""
    leave_request = LeaveRequest.query.get_or_404(request_id)
    
    if leave_request.status != 'pending':
        flash('Only pending requests can be approved.', 'error')
        return redirect(url_for('hr.leave_request_detail', request_id=request_id))
    
    try:
        before_data = leave_request.to_dict()
        leave_request.approve_request()
        leave_request.approved_by_id = current_user.id
        db.session.commit()
        
        audit_log('leave_approve', 'LeaveRequest', leave_request.id, 
                 before_data=before_data, after_data=leave_request.to_dict())
        
        flash('Leave request approved successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error approving leave request: {str(e)}', 'error')
    
    return redirect(url_for('hr.leave_request_detail', request_id=request_id))

@hr_bp.route('/leave-requests/<int:request_id>/reject', methods=['POST'])
@login_required
@require_permission('staff_manage')
def reject_leave_request(request_id):
    """Reject leave request"""
    leave_request = LeaveRequest.query.get_or_404(request_id)
    
    if leave_request.status != 'pending':
        flash('Only pending requests can be rejected.', 'error')
        return redirect(url_for('hr.leave_request_detail', request_id=request_id))
    
    try:
        before_data = leave_request.to_dict()
        leave_request.reject_request()
        leave_request.rejected_by_id = current_user.id
        leave_request.rejection_reason = request.form.get('rejection_reason')
        db.session.commit()
        
        audit_log('leave_reject', 'LeaveRequest', leave_request.id, 
                 before_data=before_data, after_data=leave_request.to_dict())
        
        flash('Leave request rejected successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error rejecting leave request: {str(e)}', 'error')
    
    return redirect(url_for('hr.leave_request_detail', request_id=request_id)

# API endpoints
@hr_bp.route('/api/staff/search')
@login_required
@require_permission('staff_manage')
def api_staff_search():
    """Search staff via AJAX"""
    query = request.args.get('q', '')
    if len(query) < 2:
        return jsonify([])
    
    staff = Staff.query.filter(
        db.or_(
            Staff.name.ilike(f'%{query}%'),
            Staff.email.ilike(f'%{query}%'),
            Staff.emp_no.ilike(f'%{query}%')
        ),
        Staff.active == True
    ).limit(10).all()
    
    return jsonify([{
        'id': s.id,
        'name': s.name,
        'email': s.email,
        'emp_no': s.emp_no,
        'department': s.department.name if s.department else None,
        'role': s.role.name if s.role else None
    } for s in staff])

@hr_bp.route('/api/shifts/today')
@login_required
@require_permission('schedule_manage')
def api_today_shifts():
    """Get today's shifts for AJAX"""
    today = datetime.now().date()
    shifts = Shift.query.filter_by(shift_date=today).order_by(Shift.start_time).all()
    
    return jsonify([{
        'id': s.id,
        'staff_name': s.staff_member.name if s.staff_member else None,
        'start_time': s.start_time.isoformat() if s.start_time else None,
        'end_time': s.end_time.isoformat() if s.end_time else None,
        'shift_type': s.shift_type
    } for s in shifts])
