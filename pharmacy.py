"""
Pharmacy routes for medication management
"""
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app import db
from app.models.pharmacy import Drug, Prescription, PrescriptionItem, Inventory, StockMove
from app.models.visits import Visit
from app.models.patients import Patient
from app.security import require_permission, audit_log
from datetime import datetime, timedelta
import json

pharmacy_bp = Blueprint('pharmacy', __name__)

@pharmacy_bp.route('/')
@login_required
@require_permission('prescription_read')
def index():
    """Pharmacy dashboard"""
    today = datetime.now().date()
    
    # Get pending prescriptions
    pending_prescriptions = Prescription.get_pending_prescriptions()
    
    # Get low stock drugs
    low_stock_drugs = Drug.get_low_stock_drugs()
    
    # Get expiring inventory
    expiring_items = Inventory.get_expiring_items(days=30)
    
    # Get recent stock moves
    recent_moves = StockMove.query.order_by(StockMove.created_at.desc()).limit(10).all()
    
    return render_template('pharmacy/index.html',
                         pending_prescriptions=pending_prescriptions,
                         low_stock_drugs=low_stock_drugs,
                         expiring_items=expiring_items,
                         recent_moves=recent_moves)

@pharmacy_bp.route('/prescriptions')
@login_required
@require_permission('prescription_read')
def prescriptions():
    """Prescriptions list"""
    status = request.args.get('status', 'pending')
    
    if status == 'pending':
        prescriptions = Prescription.get_pending_prescriptions()
    elif status == 'dispensed':
        prescriptions = Prescription.query.filter_by(status='dispensed')\
                                        .order_by(Prescription.dispensed_at.desc())\
                                        .limit(50).all()
    else:
        prescriptions = Prescription.query.order_by(Prescription.created_at.desc())\
                                        .limit(50).all()
    
    return render_template('pharmacy/prescriptions.html', prescriptions=prescriptions, status=status)

@pharmacy_bp.route('/prescriptions/<int:prescription_id>')
@login_required
@require_permission('prescription_read')
def prescription_detail(prescription_id):
    """Prescription detail"""
    prescription = Prescription.query.get_or_404(prescription_id)
    
    # Get prescription items
    items = prescription.items.all()
    
    return render_template('pharmacy/prescription_detail.html', 
                         prescription=prescription, items=items)

@pharmacy_bp.route('/prescriptions/<int:prescription_id>/dispense', methods=['GET', 'POST'])
@login_required
@require_permission('prescription_dispense')
def dispense_prescription(prescription_id):
    """Dispense prescription"""
    prescription = Prescription.query.get_or_404(prescription_id)
    
    if prescription.status != 'signed':
        flash('Only signed prescriptions can be dispensed.', 'error')
        return redirect(url_for('pharmacy.prescription_detail', prescription_id=prescription_id))
    
    if request.method == 'POST':
        try:
            # Process each item
            for item in prescription.items:
                qty_to_dispense = int(request.form.get(f'qty_{item.id}', 0))
                
                if qty_to_dispense > 0:
                    # Check if we have enough stock
                    available_stock = item.drug.total_stock
                    
                    if qty_to_dispense > available_stock:
                        flash(f'Insufficient stock for {item.drug.full_name}. Available: {available_stock}', 'error')
                        return redirect(url_for('pharmacy.dispense_prescription', prescription_id=prescription_id))
                    
                    # Dispense the item
                    if item.dispense_item(qty_to_dispense):
                        # Remove stock from inventory
                        for inventory_item in item.drug.inventory_items:
                            if inventory_item.on_hand > 0:
                                qty_to_remove = min(qty_to_dispense, inventory_item.on_hand)
                                inventory_item.remove_stock(qty_to_remove)
                                qty_to_dispense -= qty_to_remove
                                
                                # Create stock move record
                                stock_move = StockMove(
                                    drug_id=item.drug_id,
                                    qty=-qty_to_remove,
                                    move_type='out',
                                    ref='Prescription Dispensing',
                                    ref_id=prescription_id,
                                    notes=f'Dispensed for prescription {prescription_id}',
                                    created_by_id=current_user.id
                                )
                                db.session.add(stock_move)
                                
                                if qty_to_dispense <= 0:
                                    break
            
            # Mark prescription as dispensed
            prescription.dispense_prescription()
            
            db.session.commit()
            
            audit_log('prescription_dispense', 'Prescription', prescription.id, 
                     after_data={'dispensed_at': datetime.utcnow().isoformat()})
            
            flash('Prescription dispensed successfully!', 'success')
            return redirect(url_for('pharmacy.prescription_detail', prescription_id=prescription_id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error dispensing prescription: {str(e)}', 'error')
    
    return render_template('pharmacy/dispense_prescription.html', prescription=prescription)

@pharmacy_bp.route('/inventory')
@login_required
@require_permission('inventory_manage')
def inventory():
    """Pharmacy inventory management"""
    # Get all active drugs
    drugs = Drug.get_active_drugs()
    
    # Get low stock items
    low_stock_items = Inventory.get_low_stock_items()
    
    # Get expiring items
    expiring_items = Inventory.get_expiring_items(days=30)
    
    return render_template('pharmacy/inventory.html',
                         drugs=drugs,
                         low_stock_items=low_stock_items,
                         expiring_items=expiring_items)

@pharmacy_bp.route('/inventory/<int:drug_id>')
@login_required
@require_permission('inventory_manage')
def drug_inventory(drug_id):
    """Drug inventory detail"""
    drug = Drug.query.get_or_404(drug_id)
    inventory_items = drug.inventory_items.all()
    stock_moves = StockMove.get_drug_moves(drug_id)
    
    return render_template('pharmacy/drug_inventory.html',
                         drug=drug,
                         inventory_items=inventory_items,
                         stock_moves=stock_moves)

@pharmacy_bp.route('/inventory/<int:drug_id>/add', methods=['GET', 'POST'])
@login_required
@require_permission('inventory_manage')
def add_stock(drug_id):
    """Add stock to inventory"""
    drug = Drug.query.get_or_404(drug_id)
    
    if request.method == 'POST':
        try:
            qty = int(request.form.get('qty'))
            batch_no = request.form.get('batch_no')
            expiry_dt = datetime.strptime(request.form.get('expiry_dt'), '%Y-%m-%d').date()
            cost_price = float(request.form.get('cost_price', 0))
            selling_price = float(request.form.get('selling_price', 0))
            location_id = int(request.form.get('location_id'))
            
            # Find or create inventory item
            inventory_item = Inventory.query.filter_by(
                drug_id=drug_id,
                location_id=location_id
            ).first()
            
            if not inventory_item:
                inventory_item = Inventory(
                    drug_id=drug_id,
                    location_id=location_id,
                    on_hand=0,
                    reorder_level=int(request.form.get('reorder_level', 0)),
                    reorder_qty=int(request.form.get('reorder_qty', 0)),
                    selling_price=selling_price
                )
                db.session.add(inventory_item)
            
            # Add stock
            inventory_item.add_stock(qty, batch_no, expiry_dt, cost_price)
            
            # Create stock move record
            stock_move = StockMove(
                drug_id=drug_id,
                qty=qty,
                move_type='in',
                ref='Manual Entry',
                batch_no=batch_no,
                expiry_dt=expiry_dt,
                cost_price=cost_price,
                notes=request.form.get('notes'),
                created_by_id=current_user.id
            )
            db.session.add(stock_move)
            
            db.session.commit()
            
            audit_log('inventory_add', 'Inventory', inventory_item.id, 
                     after_data={'qty_added': qty})
            
            flash(f'Added {qty} units to inventory!', 'success')
            return redirect(url_for('pharmacy.drug_inventory', drug_id=drug_id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error adding stock: {str(e)}', 'error')
    
    # Get departments for location selection
    from app.models.departments import Department
    departments = Department.get_support_departments()
    
    return render_template('pharmacy/add_stock.html', drug=drug, departments=departments)

@pharmacy_bp.route('/inventory/<int:drug_id>/adjust', methods=['GET', 'POST'])
@login_required
@require_permission('inventory_manage')
def adjust_stock(drug_id):
    """Adjust stock levels"""
    drug = Drug.query.get_or_404(drug_id)
    
    if request.method == 'POST':
        try:
            qty = int(request.form.get('qty'))
            adjustment_type = request.form.get('adjustment_type')  # 'add' or 'subtract'
            location_id = int(request.form.get('location_id'))
            reason = request.form.get('reason')
            
            # Find inventory item
            inventory_item = Inventory.query.filter_by(
                drug_id=drug_id,
                location_id=location_id
            ).first()
            
            if not inventory_item:
                flash('Inventory item not found for this location.', 'error')
                return redirect(url_for('pharmacy.drug_inventory', drug_id=drug_id))
            
            # Adjust stock
            if adjustment_type == 'add':
                inventory_item.add_stock(qty)
                move_type = 'adjust'
                move_qty = qty
            else:
                if inventory_item.remove_stock(qty):
                    move_type = 'adjust'
                    move_qty = -qty
                else:
                    flash('Insufficient stock for adjustment.', 'error')
                    return redirect(url_for('pharmacy.drug_inventory', drug_id=drug_id))
            
            # Create stock move record
            stock_move = StockMove(
                drug_id=drug_id,
                qty=move_qty,
                move_type=move_type,
                ref='Stock Adjustment',
                notes=f'{reason} - {adjustment_type} {qty} units',
                created_by_id=current_user.id
            )
            db.session.add(stock_move)
            
            db.session.commit()
            
            audit_log('inventory_adjust', 'Inventory', inventory_item.id, 
                     after_data={'adjustment': f'{adjustment_type} {qty}'})
            
            flash(f'Stock adjusted successfully!', 'success')
            return redirect(url_for('pharmacy.drug_inventory', drug_id=drug_id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error adjusting stock: {str(e)}', 'error')
    
    # Get departments for location selection
    from app.models.departments import Department
    departments = Department.get_support_departments()
    
    return render_template('pharmacy/adjust_stock.html', drug=drug, departments=departments)

@pharmacy_bp.route('/drugs')
@login_required
@require_permission('inventory_manage')
def drugs():
    """Drug list"""
    search = request.args.get('search', '')
    
    if search:
        drugs = Drug.search_drugs(search)
    else:
        drugs = Drug.get_active_drugs()
    
    return render_template('pharmacy/drugs.html', drugs=drugs, search=search)

@pharmacy_bp.route('/drugs/new', methods=['GET', 'POST'])
@login_required
@require_permission('inventory_manage')
def new_drug():
    """Create new drug"""
    if request.method == 'POST':
        try:
            # Create drug
            drug = Drug(
                atc_code=request.form.get('atc_code'),
                name=request.form.get('name'),
                generic_name=request.form.get('generic_name'),
                strength=request.form.get('strength'),
                form=request.form.get('form'),
                pack_size=request.form.get('pack_size'),
                manufacturer=request.form.get('manufacturer'),
                active_ingredient=request.form.get('active_ingredient'),
                therapeutic_class=request.form.get('therapeutic_class'),
                storage_conditions=request.form.get('storage_conditions')
            )
            
            db.session.add(drug)
            db.session.commit()
            
            audit_log('drug_create', 'Drug', drug.id, 
                     after_data=drug.to_dict())
            
            flash('Drug created successfully!', 'success')
            return redirect(url_for('pharmacy.drug_inventory', drug_id=drug.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error creating drug: {str(e)}', 'error')
    
    return render_template('pharmacy/new_drug.html')

@pharmacy_bp.route('/drugs/<int:drug_id>/edit', methods=['GET', 'POST'])
@login_required
@require_permission('inventory_manage')
def edit_drug(drug_id):
    """Edit drug"""
    drug = Drug.query.get_or_404(drug_id)
    
    if request.method == 'POST':
        try:
            before_data = drug.to_dict()
            
            # Update drug fields
            drug.atc_code = request.form.get('atc_code')
            drug.name = request.form.get('name')
            drug.generic_name = request.form.get('generic_name')
            drug.strength = request.form.get('strength')
            drug.form = request.form.get('form')
            drug.pack_size = request.form.get('pack_size')
            drug.manufacturer = request.form.get('manufacturer')
            drug.active_ingredient = request.form.get('active_ingredient')
            drug.therapeutic_class = request.form.get('therapeutic_class')
            drug.storage_conditions = request.form.get('storage_conditions')
            
            db.session.commit()
            
            audit_log('drug_update', 'Drug', drug.id, 
                     before_data=before_data, after_data=drug.to_dict())
            
            flash('Drug updated successfully!', 'success')
            return redirect(url_for('pharmacy.drug_inventory', drug_id=drug.id))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating drug: {str(e)}', 'error')
    
    return render_template('pharmacy/edit_drug.html', drug=drug)

# API endpoints
@pharmacy_bp.route('/api/drugs/search')
@login_required
@require_permission('prescription_read')
def api_drug_search():
    """Search drugs via AJAX"""
    query = request.args.get('q', '')
    if len(query) < 2:
        return jsonify([])
    
    drugs = Drug.search_drugs(query, limit=10)
    return jsonify([{
        'id': d.id,
        'name': d.full_name,
        'generic_name': d.generic_name,
        'strength': d.strength,
        'form': d.form,
        'total_stock': d.total_stock
    } for d in drugs])

@pharmacy_bp.route('/api/prescriptions/pending')
@login_required
@require_permission('prescription_read')
def api_pending_prescriptions():
    """Get pending prescriptions for AJAX"""
    prescriptions = Prescription.get_pending_prescriptions()
    return jsonify([{
        'id': p.id,
        'patient_name': p.visit.patient.full_name if p.visit and p.visit.patient else None,
        'prescriber_name': p.prescriber.name if p.prescriber else None,
        'total_items': p.total_items,
        'signed_at': p.signed_at.isoformat() if p.signed_at else None
    } for p in prescriptions])

@pharmacy_bp.route('/api/inventory/low-stock')
@login_required
@require_permission('inventory_manage')
def api_low_stock():
    """Get low stock items for AJAX"""
    low_stock_drugs = Drug.get_low_stock_drugs()
    return jsonify([{
        'id': d.id,
        'name': d.full_name,
        'total_stock': d.total_stock,
        'reorder_level': d.get_lowest_reorder_level()
    } for d in low_stock_drugs])
