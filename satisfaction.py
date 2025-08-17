from flask import Blueprint, render_template, request, jsonify, redirect, url_for, flash
from flask_login import login_required, current_user
from app.models import Survey, Patient, Visit, Staff
from app.extensions import db
from app.security import require_permission, audit_log
from datetime import datetime, timedelta
import json

satisfaction_bp = Blueprint('satisfaction', __name__, url_prefix='/satisfaction')

@satisfaction_bp.route('/')
@login_required
@require_permission('satisfaction.view')
def index():
    """Satisfaction dashboard"""
    # Get recent surveys
    recent_surveys = Survey.get_recent_surveys(limit=10)
    
    # Get statistics
    total_surveys = Survey.query.count()
    completed_surveys = Survey.get_completed_surveys().count()
    avg_rating = Survey.query.with_entities(db.func.avg(Survey.overall_rating)).scalar() or 0
    
    # Get NPS score
    nps_score = Survey.calculate_nps_score()
    
    # Get satisfaction trends
    trends = Survey.get_satisfaction_trends(days=30)
    
    return render_template('satisfaction/dashboard.html',
                         recent_surveys=recent_surveys,
                         total_surveys=total_surveys,
                         completed_surveys=completed_surveys,
                         avg_rating=round(avg_rating, 1),
                         nps_score=nps_score,
                         trends=trends)

@satisfaction_bp.route('/surveys')
@login_required
@require_permission('satisfaction.view')
def surveys_list():
    """List all surveys"""
    page = request.args.get('page', 1, type=int)
    status = request.args.get('status', '')
    survey_type = request.args.get('type', '')
    
    query = Survey.query
    
    if status:
        query = query.filter(Survey.status == status)
    if survey_type:
        query = query.filter(Survey.survey_type == survey_type)
    
    surveys = query.order_by(Survey.survey_date.desc()).paginate(
        page=page, per_page=20, error_out=False)
    
    return render_template('satisfaction/surveys_list.html', surveys=surveys)

@satisfaction_bp.route('/surveys/new', methods=['GET', 'POST'])
@login_required
@require_permission('satisfaction.create')
def new_survey():
    """Create new survey"""
    if request.method == 'POST':
        data = request.form
        
        survey = Survey(
            patient_id=data.get('patient_id'),
            visit_id=data.get('visit_id'),
            survey_type=data.get('survey_type'),
            survey_date=datetime.strptime(data.get('survey_date'), '%Y-%m-%d').date(),
            overall_rating=int(data.get('overall_rating')),
            communication_rating=int(data.get('communication_rating')),
            would_recommend=data.get('would_recommend') == 'yes',
            comments=data.get('comments'),
            status='completed'
        )
        
        db.session.add(survey)
        db.session.commit()
        
        audit_log('survey.created', survey.id, f"Created survey {survey.survey_no}")
        flash('Survey created successfully', 'success')
        return redirect(url_for('satisfaction.survey_detail', survey_id=survey.id))
    
    patients = Patient.query.limit(100).all()
    visits = Visit.query.filter(Visit.status == 'completed').limit(100).all()
    
    return render_template('satisfaction/new_survey.html',
                         patients=patients, visits=visits)

@satisfaction_bp.route('/surveys/<int:survey_id>')
@login_required
@require_permission('satisfaction.view')
def survey_detail(survey_id):
    """View survey details"""
    survey = Survey.query.get_or_404(survey_id)
    return render_template('satisfaction/survey_detail.html', survey=survey)

@satisfaction_bp.route('/surveys/<int:survey_id>/edit', methods=['GET', 'POST'])
@login_required
@require_permission('satisfaction.edit')
def edit_survey(survey_id):
    """Edit survey"""
    survey = Survey.query.get_or_404(survey_id)
    
    if request.method == 'POST':
        data = request.form
        
        survey.survey_type = data.get('survey_type')
        survey.survey_date = datetime.strptime(data.get('survey_date'), '%Y-%m-%d').date()
        survey.overall_rating = int(data.get('overall_rating'))
        survey.communication_rating = int(data.get('communication_rating'))
        survey.would_recommend = data.get('would_recommend') == 'yes'
        survey.comments = data.get('comments')
        
        db.session.commit()
        
        audit_log('survey.updated', survey.id, f"Updated survey {survey.survey_no}")
        flash('Survey updated successfully', 'success')
        return redirect(url_for('satisfaction.survey_detail', survey_id=survey.id))
    
    return render_template('satisfaction/edit_survey.html', survey=survey)

@satisfaction_bp.route('/surveys/<int:survey_id>/cancel', methods=['POST'])
@login_required
@require_permission('satisfaction.edit')
def cancel_survey(survey_id):
    """Cancel survey"""
    survey = Survey.query.get_or_404(survey_id)
    survey.status = 'cancelled'
    db.session.commit()
    
    audit_log('survey.cancelled', survey.id, f"Cancelled survey {survey.survey_no}")
    flash('Survey cancelled successfully', 'success')
    return redirect(url_for('satisfaction.surveys_list'))

@satisfaction_bp.route('/reports')
@login_required
@require_permission('satisfaction.view')
def reports():
    """Satisfaction reports"""
    # Get date range
    start_date = request.args.get('start_date', 
                                 (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d'))
    end_date = request.args.get('end_date', datetime.now().strftime('%Y-%m-%d'))
    
    # Get survey statistics
    stats = Survey.get_survey_statistics(start_date, end_date)
    
    # Get rating distribution
    rating_dist = Survey.get_rating_distribution(start_date, end_date)
    
    # Get NPS distribution
    nps_dist = Survey.get_nps_distribution(start_date, end_date)
    
    return render_template('satisfaction/reports.html',
                         stats=stats,
                         rating_dist=rating_dist,
                         nps_dist=nps_dist,
                         start_date=start_date,
                         end_date=end_date)

# API endpoints
@satisfaction_bp.route('/api/surveys')
@login_required
@require_permission('satisfaction.view')
def api_surveys():
    """Get surveys for API"""
    page = request.args.get('page', 1, type=int)
    limit = request.args.get('limit', 20, type=int)
    
    surveys = Survey.query.order_by(Survey.survey_date.desc()).paginate(
        page=page, per_page=limit, error_out=False)
    
    return jsonify({
        'surveys': [{
            'id': s.id,
            'survey_no': s.survey_no,
            'patient_name': s.patient.full_name if s.patient else None,
            'survey_type': s.survey_type,
            'survey_date': s.survey_date.isoformat(),
            'overall_rating': s.overall_rating,
            'status': s.status
        } for s in surveys.items],
        'total': surveys.total,
        'pages': surveys.pages,
        'current_page': surveys.page
    })

@satisfaction_bp.route('/api/statistics')
@login_required
@require_permission('satisfaction.view')
def api_statistics():
    """Get satisfaction statistics"""
    days = request.args.get('days', 30, type=int)
    
    # Get trends
    trends = Survey.get_satisfaction_trends(days=days)
    
    # Get NPS score
    nps_score = Survey.calculate_nps_score()
    
    # Get average rating
    avg_rating = Survey.query.with_entities(db.func.avg(Survey.overall_rating)).scalar() or 0
    
    return jsonify({
        'trends': trends,
        'nps_score': nps_score,
        'average_rating': round(avg_rating, 1)
    })

@satisfaction_bp.route('/api/patient/<int:patient_id>/surveys')
@login_required
@require_permission('satisfaction.view')
def api_patient_surveys(patient_id):
    """Get surveys for specific patient"""
    surveys = Survey.get_patient_surveys(patient_id)
    
    return jsonify({
        'surveys': [{
            'id': s.id,
            'survey_no': s.survey_no,
            'survey_type': s.survey_type,
            'survey_date': s.survey_date.isoformat(),
            'overall_rating': s.overall_rating,
            'status': s.status
        } for s in surveys]
    })
