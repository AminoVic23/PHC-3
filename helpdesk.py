"""
Helpdesk routes for ticket management
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app import db
from app.models.helpdesk import Ticket
from app.models.staff import Staff
from app.security import require_permission, audit_log
from datetime import datetime, timedelta
import json

helpdesk_bp = Blueprint('helpdesk', __name__)

@helpdesk_bp.route('/')
@login_required
@require_permission('ticket_read')
def index():
    """Helpdesk dashboard"""
    today = datetime.now().date()
    
    # Ticket statistics
    open_tickets = Ticket.query.filter_by(status='open').count()
    assigned_tickets = Ticket.query.filter_by(status='assigned').count()
    resolved_today = Ticket.query.filter(
        Ticket.status == 'resolved',
        db.func.date(Ticket.resolved_at) == today
    ).count()
    
    # My tickets (if not admin)
    if not current_user.has_permission('ticket_assign'):
        my_tickets = Ticket.query.filter_by(opened_by_staff_id=current_user.id)\
                                .order_by(Ticket.created_at.desc()).limit(10).all()
    else:
        my_tickets = []
    
    # Assigned to me
    assigned_to_me = Ticket.query.filter_by(assigned_to=current_user.id)\
                                .filter(Ticket.status.in_(['assigned', 'in_progress']))\
                                .order_by(Ticket.created_at.desc()).limit(10).all()
    
    # Recent tickets
    recent_tickets = Ticket.query.order_by(Ticket.created_at.desc()).limit(10).all()
    
    return render_template('helpdesk/index.html',
                         open_tickets=open_tickets,
                         assigned_tickets=assigned_tickets,
                         resolved_today=resolved_today,
                         my_tickets=my_tickets,
                         assigned_to_me=assigned_to_me,
                         recent_tickets=recent_tickets)

@helpdesk_bp.route('/tickets')
@login_required
@require_permission('ticket_read')
def tickets():
    """Tickets list"""
    status = request.args.get('status', 'all')
    priority = request.args.get('priority', 'all')
    
    # Build query
    query = Ticket.query
    
    if status != 'all':
        query = query.filter_by(status=status)
    if priority != 'all':
        query = query.filter_by(priority=priority)
    
    # Filter by user permissions
    if not current_user.has_permission('ticket_assign'):
        # Regular users can only see their own tickets
        query = query.filter_by(opened_by_staff_id=current_user.id)
    
    tickets = query.order_by(Ticket.created_at.desc()).limit(50).all()
    
    return render_template('helpdesk/tickets.html', tickets=tickets, status=status, priority=priority)

@helpdesk_bp.route('/tickets/new', methods=['GET', 'POST'])
@login_required
@require_permission('ticket_create')
def new_ticket():
    """Create new ticket"""
    if request.method == 'POST':
        try:
            # Create ticket
            ticket = Ticket(
                title=request.form.get('title'),
                description=request.form.get('description'),
                category=request.form.get('category'),
                priority=request.form.get('priority', 'medium'),
                opened_by_staff_id=current_user.id
            )
            
            db.session.add(ticket)
            db.session.commit()
            
            audit_log('ticket_create', 'Ticket', ticket.id, 
                     after_data=ticket.to_dict())
            
            flash('Ticket created successfully!', 'success')
            return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error creating ticket: {str(e)}', 'error')
    
    return render_template('helpdesk/new_ticket.html')

@helpdesk_bp.route('/tickets/<int:ticket_id>')
@login_required
@require_permission('ticket_read')
def ticket_detail(ticket_id):
    """Ticket detail"""
    ticket = Ticket.query.get_or_404(ticket_id)
    
    # Check if user can view this ticket
    if not current_user.has_permission('ticket_assign') and ticket.opened_by_staff_id != current_user.id:
        flash('You can only view your own tickets.', 'error')
        return redirect(url_for('helpdesk.tickets'))
    
    return render_template('helpdesk/ticket_detail.html', ticket=ticket)

@helpdesk_bp.route('/tickets/<int:ticket_id>/edit', methods=['GET', 'POST'])
@login_required
@require_permission('ticket_update')
def edit_ticket(ticket_id):
    """Edit ticket"""
    ticket = Ticket.query.get_or_404(ticket_id)
    
    # Check if user can edit this ticket
    if not current_user.has_permission('ticket_assign') and ticket.opened_by_staff_id != current_user.id:
        flash('You can only edit your own tickets.', 'error')
        return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))
    
    if request.method == 'POST':
        try:
            before_data = ticket.to_dict()
            
            # Update ticket fields
            ticket.title = request.form.get('title')
            ticket.description = request.form.get('description')
            ticket.category = request.form.get('category')
            ticket.priority = request.form.get('priority')
            
            db.session.commit()
            
            audit_log('ticket_update', 'Ticket', ticket.id, 
                     before_data=before_data, after_data=ticket.to_dict())
            
            flash('Ticket updated successfully!', 'success')
            return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating ticket: {str(e)}', 'error')
    
    return render_template('helpdesk/edit_ticket.html', ticket=ticket)

@helpdesk_bp.route('/tickets/<int:ticket_id>/assign', methods=['POST'])
@login_required
@require_permission('ticket_assign')
def assign_ticket(ticket_id):
    """Assign ticket to staff member"""
    ticket = Ticket.query.get_or_404(ticket_id)
    
    if ticket.status not in ['open', 'assigned']:
        flash('Only open or assigned tickets can be reassigned.', 'error')
        return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))
    
    try:
        before_data = ticket.to_dict()
        
        assigned_to_id = request.form.get('assigned_to')
        if assigned_to_id:
            ticket.assigned_to = int(assigned_to_id)
            ticket.status = 'assigned'
            ticket.assigned_at = datetime.utcnow()
        else:
            ticket.assigned_to = None
            ticket.status = 'open'
            ticket.assigned_at = None
        
        db.session.commit()
        
        audit_log('ticket_assign', 'Ticket', ticket.id, 
                 before_data=before_data, after_data=ticket.to_dict())
        
        flash('Ticket assigned successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error assigning ticket: {str(e)}', 'error')
    
    return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))

@helpdesk_bp.route('/tickets/<int:ticket_id>/start', methods=['POST'])
@login_required
@require_permission('ticket_update')
def start_ticket(ticket_id):
    """Start working on ticket"""
    ticket = Ticket.query.get_or_404(ticket_id)
    
    # Check if user can work on this ticket
    if not current_user.has_permission('ticket_assign') and ticket.assigned_to != current_user.id:
        flash('You can only work on tickets assigned to you.', 'error')
        return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))
    
    if ticket.status != 'assigned':
        flash('Only assigned tickets can be started.', 'error')
        return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))
    
    try:
        before_data = ticket.to_dict()
        ticket.status = 'in_progress'
        ticket.started_at = datetime.utcnow()
        db.session.commit()
        
        audit_log('ticket_start', 'Ticket', ticket.id, 
                 before_data=before_data, after_data=ticket.to_dict())
        
        flash('Ticket started successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error starting ticket: {str(e)}', 'error')
    
    return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))

@helpdesk_bp.route('/tickets/<int:ticket_id>/resolve', methods=['POST'])
@login_required
@require_permission('ticket_resolve')
def resolve_ticket(ticket_id):
    """Resolve ticket"""
    ticket = Ticket.query.get_or_404(ticket_id)
    
    # Check if user can resolve this ticket
    if not current_user.has_permission('ticket_assign') and ticket.assigned_to != current_user.id:
        flash('You can only resolve tickets assigned to you.', 'error')
        return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))
    
    if ticket.status not in ['assigned', 'in_progress']:
        flash('Only assigned or in-progress tickets can be resolved.', 'error')
        return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))
    
    try:
        before_data = ticket.to_dict()
        ticket.status = 'resolved'
        ticket.resolved_at = datetime.utcnow()
        ticket.resolution_notes = request.form.get('resolution_notes')
        db.session.commit()
        
        audit_log('ticket_resolve', 'Ticket', ticket.id, 
                 before_data=before_data, after_data=ticket.to_dict())
        
        flash('Ticket resolved successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error resolving ticket: {str(e)}', 'error')
    
    return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))

@helpdesk_bp.route('/tickets/<int:ticket_id>/close', methods=['POST'])
@login_required
@require_permission('ticket_resolve')
def close_ticket(ticket_id):
    """Close ticket"""
    ticket = Ticket.query.get_or_404(ticket_id)
    
    # Check if user can close this ticket
    if not current_user.has_permission('ticket_assign') and ticket.opened_by_staff_id != current_user.id:
        flash('You can only close your own tickets.', 'error')
        return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))
    
    if ticket.status != 'resolved':
        flash('Only resolved tickets can be closed.', 'error')
        return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))
    
    try:
        before_data = ticket.to_dict()
        ticket.status = 'closed'
        ticket.closed_at = datetime.utcnow()
        db.session.commit()
        
        audit_log('ticket_close', 'Ticket', ticket.id, 
                 before_data=before_data, after_data=ticket.to_dict())
        
        flash('Ticket closed successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error closing ticket: {str(e)}', 'error')
    
    return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))

@helpdesk_bp.route('/tickets/<int:ticket_id>/comment', methods=['POST'])
@login_required
@require_permission('ticket_update')
def add_comment(ticket_id):
    """Add comment to ticket"""
    ticket = Ticket.query.get_or_404(ticket_id)
    
    # Check if user can comment on this ticket
    if not current_user.has_permission('ticket_assign') and ticket.opened_by_staff_id != current_user.id and ticket.assigned_to != current_user.id:
        flash('You can only comment on tickets you opened or are assigned to.', 'error')
        return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))
    
    try:
        comment_text = request.form.get('comment')
        if comment_text:
            # Add comment to ticket (assuming there's a comments field or relationship)
            if not ticket.comments:
                ticket.comments = []
            
            comment = {
                'text': comment_text,
                'author_id': current_user.id,
                'author_name': current_user.name,
                'timestamp': datetime.utcnow().isoformat()
            }
            
            ticket.comments.append(comment)
            db.session.commit()
            
            audit_log('ticket_comment', 'Ticket', ticket.id, 
                     after_data={'comment': comment})
            
            flash('Comment added successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error adding comment: {str(e)}', 'error')
    
    return redirect(url_for('helpdesk.ticket_detail', ticket_id=ticket_id))

# API endpoints
@helpdesk_bp.route('/api/tickets/open')
@login_required
@require_permission('ticket_read')
def api_open_tickets():
    """Get open tickets for AJAX"""
    query = Ticket.query.filter_by(status='open')
    
    # Filter by user permissions
    if not current_user.has_permission('ticket_assign'):
        query = query.filter_by(opened_by_staff_id=current_user.id)
    
    tickets = query.order_by(Ticket.created_at.desc()).limit(10).all()
    
    return jsonify([{
        'id': t.id,
        'title': t.title,
        'priority': t.priority,
        'category': t.category,
        'opened_by': t.opened_by.name if t.opened_by else None,
        'created_at': t.created_at.isoformat() if t.created_at else None
    } for t in tickets])

@helpdesk_bp.route('/api/staff/available')
@login_required
@require_permission('ticket_assign')
def api_available_staff():
    """Get available staff for ticket assignment"""
    staff = Staff.query.filter_by(active=True).order_by(Staff.name).all()
    
    return jsonify([{
        'id': s.id,
        'name': s.name,
        'department': s.department.name if s.department else None,
        'role': s.role.name if s.role else None
    } for s in staff])
