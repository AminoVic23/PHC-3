"""
Referrals routes for patient referral management
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app import db
from app.models.referrals import Referral
from app.models.visits import Visit
from app.models.patients import Patient
from app.models.departments import Department
from app.security import require_permission, audit_log
from datetime import datetime, timedelta
import json

referrals_bp = Blueprint('referrals', __name__)

@referrals_bp.route('/')
@login_required
@require_permission('referral_read')
def index():
    """Referrals dashboard"""
    today = datetime.now().date()
    
    # Get pending referrals
    pending_referrals = Referral.query.filter_by(status='pending').order_by(Referral.created_at.desc()).all()
    
    # Get recent referrals
    recent_referrals = Referral.query.order_by(Referral.created_at.desc()).limit(10).all()
    
    # Get referrals by status
    status_counts = db.session.query(
        Referral.status,
        db.func.count(Referral.id).label('count')
    ).group_by(Referral.status).all()
    
    return render_template('referrals/index.html',
                         pending_referrals=pending_referrals,
                         recent_referrals=recent_referrals,
                         status_counts=status_counts)

@referrals_bp.route('/referrals')
@login_required
@require_permission('referral_read')
def referrals():
    """Referrals list"""
    status = request.args.get('status', 'all')
    
    if status == 'all':
        referrals = Referral.query.order_by(Referral.created_at.desc()).limit(50).all()
    else:
        referrals = Referral.query.filter_by(status=status)\
                                .order_by(Referral.created_at.desc())\
                                .limit(50).all()
    
    return render_template('referrals/referrals.html', referrals=referrals, status=status)

@referrals_bp.route('/referrals/new', methods=['GET', 'POST'])
@login_required
@require_permission('referral_create')
def new_referral():
    """Create new referral"""
    if request.method == 'POST':
        try:
            # Create referral
            referral = Referral(
                patient_id=request.form.get('patient_id'),
                from_department_id=current_user.department_id,
                to_department_id=request.form.get('to_department_id'),
                reason=request.form.get('reason'),
                clinical_summary=request.form.get('clinical_summary'),
                urgency=request.form.get('urgency', 'routine'),
                notes=request.form.get('notes'),
                created_by_id=current_user.id
            )
            
            db.session.add(referral)
            db.session.commit()
            
            audit_log('referral_create', 'Referral', referral.id, 
                     after_data=referral.to_dict())
            
            flash('Referral created successfully!', 'success')
            return redirect(url_for('referrals.referral_detail', referral_id=referral.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error creating referral: {str(e)}', 'error')
    
    # Get patients and departments for form
    patients = Patient.query.filter_by(active=True).order_by(Patient.last_name, Patient.first_name).all()
    departments = Department.get_clinical_departments()
    
    return render_template('referrals/new_referral.html', patients=patients, departments=departments)

@referrals_bp.route('/referrals/<int:referral_id>')
@login_required
@require_permission('referral_read')
def referral_detail(referral_id):
    """Referral detail"""
    referral = Referral.query.get_or_404(referral_id)
    
    return render_template('referrals/referral_detail.html', referral=referral)

@referrals_bp.route('/referrals/<int:referral_id>/edit', methods=['GET', 'POST'])
@login_required
@require_permission('referral_manage')
def edit_referral(referral_id):
    """Edit referral"""
    referral = Referral.query.get_or_404(referral_id)
    
    if request.method == 'POST':
        try:
            before_data = referral.to_dict()
            
            # Update referral fields
            referral.to_department_id = request.form.get('to_department_id')
            referral.reason = request.form.get('reason')
            referral.clinical_summary = request.form.get('clinical_summary')
            referral.urgency = request.form.get('urgency')
            referral.notes = request.form.get('notes')
            
            db.session.commit()
            
            audit_log('referral_update', 'Referral', referral.id, 
                     before_data=before_data, after_data=referral.to_dict())
            
            flash('Referral updated successfully!', 'success')
            return redirect(url_for('referrals.referral_detail', referral_id=referral.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating referral: {str(e)}', 'error')
    
    # Get departments for form
    departments = Department.get_clinical_departments()
    
    return render_template('referrals/edit_referral.html', referral=referral, departments=departments)

@referrals_bp.route('/referrals/<int:referral_id>/accept', methods=['POST'])
@login_required
@require_permission('referral_manage')
def accept_referral(referral_id):
    """Accept a referral"""
    referral = Referral.query.get_or_404(referral_id)
    
    if referral.status != 'pending':
        flash('Only pending referrals can be accepted.', 'error')
        return redirect(url_for('referrals.referral_detail', referral_id=referral_id))
    
    try:
        before_data = referral.to_dict()
        referral.accept_referral()
        referral.accepted_by_id = current_user.id
        db.session.commit()
        
        audit_log('referral_accept', 'Referral', referral.id, 
                 before_data=before_data, after_data=referral.to_dict())
        
        flash('Referral accepted successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error accepting referral: {str(e)}', 'error')
    
    return redirect(url_for('referrals.referral_detail', referral_id=referral_id))

@referrals_bp.route('/referrals/<int:referral_id>/reject', methods=['POST'])
@login_required
@require_permission('referral_manage')
def reject_referral(referral_id):
    """Reject a referral"""
    referral = Referral.query.get_or_404(referral_id)
    
    if referral.status != 'pending':
        flash('Only pending referrals can be rejected.', 'error')
        return redirect(url_for('referrals.referral_detail', referral_id=referral_id))
    
    try:
        before_data = referral.to_dict()
        referral.reject_referral()
        referral.rejected_by_id = current_user.id
        referral.rejection_reason = request.form.get('rejection_reason')
        db.session.commit()
        
        audit_log('referral_reject', 'Referral', referral.id, 
                 before_data=before_data, after_data=referral.to_dict())
        
        flash('Referral rejected successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error rejecting referral: {str(e)}', 'error')
    
    return redirect(url_for('referrals.referral_detail', referral_id=referral_id))

@referrals_bp.route('/referrals/<int:referral_id>/complete', methods=['POST'])
@login_required
@require_permission('referral_manage')
def complete_referral(referral_id):
    """Complete a referral"""
    referral = Referral.query.get_or_404(referral_id)
    
    if referral.status != 'accepted':
        flash('Only accepted referrals can be completed.', 'error')
        return redirect(url_for('referrals.referral_detail', referral_id=referral_id))
    
    try:
        before_data = referral.to_dict()
        referral.complete_referral()
        referral.completed_by_id = current_user.id
        referral.completion_notes = request.form.get('completion_notes')
        db.session.commit()
        
        audit_log('referral_complete', 'Referral', referral.id, 
                 before_data=before_data, after_data=referral.to_dict())
        
        flash('Referral completed successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error completing referral: {str(e)}', 'error')
    
    return redirect(url_for('referrals.referral_detail', referral_id=referral_id))

@referrals_bp.route('/patients/<int:patient_id>/referrals')
@login_required
@require_permission('referral_read')
def patient_referrals(patient_id):
    """Patient referrals history"""
    patient = Patient.query.get_or_404(patient_id)
    
    # Get patient's referrals
    referrals = Referral.query.filter_by(patient_id=patient_id)\
                             .order_by(Referral.created_at.desc()).all()
    
    return render_template('referrals/patient_referrals.html',
                         patient=patient,
                         referrals=referrals)

# API endpoints
@referrals_bp.route('/api/referrals/pending')
@login_required
@require_permission('referral_read')
def api_pending_referrals():
    """Get pending referrals for AJAX"""
    referrals = Referral.query.filter_by(status='pending')\
                             .order_by(Referral.created_at.desc()).all()
    return jsonify([{
        'id': r.id,
        'patient_name': r.patient.full_name if r.patient else None,
        'from_department': r.from_department.name if r.from_department else None,
        'to_department': r.to_department.name if r.to_department else None,
        'urgency': r.urgency,
        'created_at': r.created_at.isoformat() if r.created_at else None
    } for r in referrals])

@referrals_bp.route('/api/departments/clinical')
@login_required
def api_clinical_departments():
    """Get clinical departments for AJAX"""
    departments = Department.get_clinical_departments()
    return jsonify([{
        'id': d.id,
        'name': d.name,
        'type': d.type
    } for d in departments])
