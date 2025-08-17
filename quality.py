"""
Quality routes for quality management and incident reporting
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app import db
from app.models.quality import QualityIncident, Audit
from app.models.staff import Staff
from app.security import require_permission, audit_log
from datetime import datetime, timedelta
import json

quality_bp = Blueprint('quality', __name__)

@quality_bp.route('/')
@login_required
@require_permission('incident_read')
def index():
    """Quality dashboard"""
    today = datetime.now().date()
    start_of_month = today.replace(day=1)
    
    # Incident statistics
    total_incidents = QualityIncident.query.count()
    open_incidents = QualityIncident.query.filter_by(status='open').count()
    incidents_this_month = QualityIncident.query.filter(
        QualityIncident.created_at >= start_of_month
    ).count()
    
    # Incidents by severity
    incidents_by_severity = db.session.query(
        QualityIncident.severity,
        db.func.count(QualityIncident.id).label('count')
    ).group_by(QualityIncident.severity).all()
    
    # Recent incidents
    recent_incidents = QualityIncident.query.order_by(QualityIncident.created_at.desc()).limit(10).all()
    
    # Recent audits
    recent_audits = Audit.query.order_by(Audit.created_at.desc()).limit(5).all()
    
    return render_template('quality/index.html',
                         total_incidents=total_incidents,
                         open_incidents=open_incidents,
                         incidents_this_month=incidents_this_month,
                         incidents_by_severity=incidents_by_severity,
                         recent_incidents=recent_incidents,
                         recent_audits=recent_audits)

@quality_bp.route('/incidents')
@login_required
@require_permission('incident_read')
def incidents():
    """Incidents list"""
    status = request.args.get('status', 'all')
    severity = request.args.get('severity', 'all')
    
    # Build query
    query = QualityIncident.query
    
    if status != 'all':
        query = query.filter_by(status=status)
    if severity != 'all':
        query = query.filter_by(severity=severity)
    
    incidents = query.order_by(QualityIncident.created_at.desc()).limit(50).all()
    
    return render_template('quality/incidents.html', incidents=incidents, status=status, severity=severity)

@quality_bp.route('/incidents/new', methods=['GET', 'POST'])
@login_required
@require_permission('incident_report')
def new_incident():
    """Create new incident"""
    if request.method == 'POST':
        try:
            # Create incident
            incident = QualityIncident(
                title=request.form.get('title'),
                description=request.form.get('description'),
                category=request.form.get('category'),
                severity=request.form.get('severity', 'medium'),
                location=request.form.get('location'),
                reported_by_id=current_user.id
            )
            
            db.session.add(incident)
            db.session.commit()
            
            audit_log('incident_create', 'QualityIncident', incident.id, 
                     after_data=incident.to_dict())
            
            flash('Incident reported successfully!', 'success')
            return redirect(url_for('quality.incident_detail', incident_id=incident.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error reporting incident: {str(e)}', 'error')
    
    return render_template('quality/new_incident.html')

@quality_bp.route('/incidents/<int:incident_id>')
@login_required
@require_permission('incident_read')
def incident_detail(incident_id):
    """Incident detail"""
    incident = QualityIncident.query.get_or_404(incident_id)
    
    return render_template('quality/incident_detail.html', incident=incident)

@quality_bp.route('/incidents/<int:incident_id>/edit', methods=['GET', 'POST'])
@login_required
@require_permission('incident_manage')
def edit_incident(incident_id):
    """Edit incident"""
    incident = QualityIncident.query.get_or_404(incident_id)
    
    if request.method == 'POST':
        try:
            before_data = incident.to_dict()
            
            # Update incident fields
            incident.title = request.form.get('title')
            incident.description = request.form.get('description')
            incident.category = request.form.get('category')
            incident.severity = request.form.get('severity')
            incident.location = request.form.get('location')
            
            db.session.commit()
            
            audit_log('incident_update', 'QualityIncident', incident.id, 
                     before_data=before_data, after_data=incident.to_dict())
            
            flash('Incident updated successfully!', 'success')
            return redirect(url_for('quality.incident_detail', incident_id=incident.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating incident: {str(e)}', 'error')
    
    return render_template('quality/edit_incident.html', incident=incident)

@quality_bp.route('/incidents/<int:incident_id>/assign', methods=['POST'])
@login_required
@require_permission('incident_manage')
def assign_incident(incident_id):
    """Assign incident to staff member"""
    incident = QualityIncident.query.get_or_404(incident_id)
    
    if incident.status not in ['open', 'assigned']:
        flash('Only open or assigned incidents can be reassigned.', 'error')
        return redirect(url_for('quality.incident_detail', incident_id=incident_id))
    
    try:
        before_data = incident.to_dict()
        
        assigned_to_id = request.form.get('assigned_to')
        if assigned_to_id:
            incident.assigned_to = int(assigned_to_id)
            incident.status = 'assigned'
            incident.assigned_at = datetime.utcnow()
        else:
            incident.assigned_to = None
            incident.status = 'open'
            incident.assigned_at = None
        
        db.session.commit()
        
        audit_log('incident_assign', 'QualityIncident', incident.id, 
                 before_data=before_data, after_data=incident.to_dict())
        
        flash('Incident assigned successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error assigning incident: {str(e)}', 'error')
    
    return redirect(url_for('quality.incident_detail', incident_id=incident_id))

@quality_bp.route('/incidents/<int:incident_id>/investigate', methods=['POST'])
@login_required
@require_permission('incident_manage')
def investigate_incident(incident_id):
    """Start investigation of incident"""
    incident = QualityIncident.query.get_or_404(incident_id)
    
    if incident.status != 'assigned':
        flash('Only assigned incidents can be investigated.', 'error')
        return redirect(url_for('quality.incident_detail', incident_id=incident_id))
    
    try:
        before_data = incident.to_dict()
        incident.status = 'investigating'
        incident.investigation_started_at = datetime.utcnow()
        incident.investigator_id = current_user.id
        db.session.commit()
        
        audit_log('incident_investigate', 'QualityIncident', incident.id, 
                 before_data=before_data, after_data=incident.to_dict())
        
        flash('Investigation started successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error starting investigation: {str(e)}', 'error')
    
    return redirect(url_for('quality.incident_detail', incident_id=incident_id))

@quality_bp.route('/incidents/<int:incident_id>/resolve', methods=['POST'])
@login_required
@require_permission('incident_manage')
def resolve_incident(incident_id):
    """Resolve incident"""
    incident = QualityIncident.query.get_or_404(incident_id)
    
    if incident.status not in ['assigned', 'investigating']:
        flash('Only assigned or investigating incidents can be resolved.', 'error')
        return redirect(url_for('quality.incident_detail', incident_id=incident_id))
    
    try:
        before_data = incident.to_dict()
        incident.status = 'resolved'
        incident.resolved_at = datetime.utcnow()
        incident.resolution_notes = request.form.get('resolution_notes')
        incident.resolution_action = request.form.get('resolution_action')
        db.session.commit()
        
        audit_log('incident_resolve', 'QualityIncident', incident.id, 
                 before_data=before_data, after_data=incident.to_dict())
        
        flash('Incident resolved successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error resolving incident: {str(e)}', 'error')
    
    return redirect(url_for('quality.incident_detail', incident_id=incident_id))

@quality_bp.route('/incidents/<int:incident_id>/close', methods=['POST'])
@login_required
@require_permission('incident_manage')
def close_incident(incident_id):
    """Close incident"""
    incident = QualityIncident.query.get_or_404(incident_id)
    
    if incident.status != 'resolved':
        flash('Only resolved incidents can be closed.', 'error')
        return redirect(url_for('quality.incident_detail', incident_id=incident_id))
    
    try:
        before_data = incident.to_dict()
        incident.status = 'closed'
        incident.closed_at = datetime.utcnow()
        db.session.commit()
        
        audit_log('incident_close', 'QualityIncident', incident.id, 
                 before_data=before_data, after_data=incident.to_dict())
        
        flash('Incident closed successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error closing incident: {str(e)}', 'error')
    
    return redirect(url_for('quality.incident_detail', incident_id=incident_id))

@quality_bp.route('/audits')
@login_required
@require_permission('audit_conduct')
def audits():
    """Audits list"""
    status = request.args.get('status', 'all')
    
    # Build query
    query = Audit.query
    
    if status != 'all':
        query = query.filter_by(status=status)
    
    audits = query.order_by(Audit.created_at.desc()).limit(50).all()
    
    return render_template('quality/audits.html', audits=audits, status=status)

@quality_bp.route('/audits/new', methods=['GET', 'POST'])
@login_required
@require_permission('audit_conduct')
def new_audit():
    """Create new audit"""
    if request.method == 'POST':
        try:
            # Create audit
            audit = Audit(
                title=request.form.get('title'),
                description=request.form.get('description'),
                audit_type=request.form.get('audit_type'),
                scope=request.form.get('scope'),
                planned_date=datetime.strptime(request.form.get('planned_date'), '%Y-%m-%d').date(),
                auditor_id=current_user.id
            )
            
            db.session.add(audit)
            db.session.commit()
            
            audit_log('audit_create', 'Audit', audit.id, 
                     after_data=audit.to_dict())
            
            flash('Audit created successfully!', 'success')
            return redirect(url_for('quality.audit_detail', audit_id=audit.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error creating audit: {str(e)}', 'error')
    
    return render_template('quality/new_audit.html')

@quality_bp.route('/audits/<int:audit_id>')
@login_required
@require_permission('audit_conduct')
def audit_detail(audit_id):
    """Audit detail"""
    audit = Audit.query.get_or_404(audit_id)
    
    return render_template('quality/audit_detail.html', audit=audit)

@quality_bp.route('/audits/<int:audit_id>/conduct', methods=['POST'])
@login_required
@require_permission('audit_conduct')
def conduct_audit(audit_id):
    """Conduct audit"""
    audit = Audit.query.get_or_404(audit_id)
    
    if audit.status != 'planned':
        flash('Only planned audits can be conducted.', 'error')
        return redirect(url_for('quality.audit_detail', audit_id=audit_id))
    
    try:
        before_data = audit.to_dict()
        audit.status = 'in_progress'
        audit.started_at = datetime.utcnow()
        db.session.commit()
        
        audit_log('audit_start', 'Audit', audit.id, 
                 before_data=before_data, after_data=audit.to_dict())
        
        flash('Audit started successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error starting audit: {str(e)}', 'error')
    
    return redirect(url_for('quality.audit_detail', audit_id=audit_id))

@quality_bp.route('/audits/<int:audit_id>/complete', methods=['POST'])
@login_required
@require_permission('audit_conduct')
def complete_audit(audit_id):
    """Complete audit"""
    audit = Audit.query.get_or_404(audit_id)
    
    if audit.status != 'in_progress':
        flash('Only in-progress audits can be completed.', 'error')
        return redirect(url_for('quality.audit_detail', audit_id=audit_id))
    
    try:
        before_data = audit.to_dict()
        audit.status = 'completed'
        audit.completed_at = datetime.utcnow()
        audit.findings = request.form.get('findings')
        audit.recommendations = request.form.get('recommendations')
        audit.score = float(request.form.get('score', 0))
        db.session.commit()
        
        audit_log('audit_complete', 'Audit', audit.id, 
                 before_data=before_data, after_data=audit.to_dict())
        
        flash('Audit completed successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error completing audit: {str(e)}', 'error')
    
    return redirect(url_for('quality.audit_detail', audit_id=audit_id))

# API endpoints
@quality_bp.route('/api/incidents/open')
@login_required
@require_permission('incident_read')
def api_open_incidents():
    """Get open incidents for AJAX"""
    incidents = QualityIncident.query.filter_by(status='open')\
                                   .order_by(QualityIncident.created_at.desc()).limit(10).all()
    
    return jsonify([{
        'id': i.id,
        'title': i.title,
        'severity': i.severity,
        'category': i.category,
        'reported_by': i.reported_by.name if i.reported_by else None,
        'created_at': i.created_at.isoformat() if i.created_at else None
    } for i in incidents])

@quality_bp.route('/api/staff/available')
@login_required
@require_permission('incident_manage')
def api_available_staff():
    """Get available staff for incident assignment"""
    staff = Staff.query.filter_by(active=True).order_by(Staff.name).all()
    
    return jsonify([{
        'id': s.id,
        'name': s.name,
        'department': s.department.name if s.department else None,
        'role': s.role.name if s.role else None
    } for s in staff])
