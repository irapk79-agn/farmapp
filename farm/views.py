from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponseForbidden
from .models import Block, Row, DURATION_CHOICES
from datetime import date, timedelta
from calendar import Calendar
from django.db.models import Sum, Count


def home(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    return redirect('login')


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect('dashboard')
        else:
            messages.error(request, 'Invalid username or password.')

    return render(request, 'farm/login.html')


def logout_view(request):
    logout(request)
    return redirect('login')


def _owner_for_user(user):
    """Match a logged-in user to an Owner by username (case-insensitive)."""
    from .models import Owner
    return Owner.objects.filter(name__iexact=user.username).first()

@login_required
def dashboard(request):
    if request.user.is_superuser or request.user.is_staff:
        qs = Block.objects.prefetch_related('rows').filter(block_number__lte=50)
        visible_blocks = {b.block_number: b for b in qs}
        block_numbers = list(range(1, 50))  
    else:
        owner = _owner_for_user(request.user)
        if owner is None:
            visible_blocks = {}
            block_numbers = [] # No owner, no blocks
            
        else:
            qs = Block.objects.filter(owner=owner, block_number__lte=50).prefetch_related('rows')
            visible_blocks = {b.block_number: b for b in qs}
            block_numbers = [b.block_number for b in qs]   # Owners ONLY see their block numbers

    grid = []
    for n in block_numbers:
        block = visible_blocks.get(n)
        state = None
        if block is not None:
            if block.owner_id:
                state = 'allocated'
            else:
                active = block.rows.exclude(status='PLOWING').exists()
                state = 'cultivating' if active else 'free'  
        grid.append((n, block, state))

    total_blocks_land = 50
    allocated_count = Block.objects.filter(owner__isnull=False).count()
    free_count = total_blocks_land - allocated_count
    cultivating_unowned = sum(1 for _, b, s in grid if s == 'cultivating')

    visible_qs = Block.objects.filter(block_number__in=[n for n, b, _ in grid if b])
    rows_qs = Row.objects.filter(block__in=visible_qs)
    
    status_counts = {
        'PLOWING': rows_qs.filter(status='PLOWING').count(),
        'SEEDING': rows_qs.filter(status='SEEDING').count(),
        'WATERING': rows_qs.filter(status='WATERING').count(),
        'READY_TO_HARVEST': rows_qs.filter(status='READY_TO_HARVEST').count(),
        'HARVESTED': rows_qs.filter(status='HARVESTED').count(),
    }

       # ==========================================
    # FINANCIAL LOGIC (Blocks + Livestock)
    # ==========================================
    from .models import HarvestRecord, Transaction, Livestock
    from django.db.models import Q # Needed to combine filters
    from collections import defaultdict 

    harvests = HarvestRecord.objects.filter(block__in=visible_qs).order_by('-harvest_date')
    
    # 1. Get Livestock for this user
    if request.user.is_superuser or request.user.is_staff:
        livestock_list = Livestock.objects.all()
        # Get transactions for visible blocks OR all livestock
        all_transactions = Transaction.objects.filter(
            Q(block__in=visible_qs) | Q(livestock__isnull=False)
        ).order_by('-date')
    else:
        owner = _owner_for_user(request.user)
        livestock_list = Livestock.objects.filter(owner=owner) if owner else Livestock.objects.none()
        # Get transactions for visible blocks OR their livestock
        all_transactions = Transaction.objects.filter(
            Q(block__in=visible_qs) | Q(livestock__in=livestock_list)
        ).order_by('-date')
    
    # 2. Calculate totals
    total_funding = sum(float(t.amount) for t in all_transactions if t.transaction_type == 'FUNDING')
    total_expenses = sum(float(t.amount) for t in all_transactions if t.transaction_type == 'EXPENSE')
    total_returns = sum(float(h.revenue or 0) for h in harvests)
    
    is_admin = request.user.is_superuser or request.user.is_staff

    if is_admin:
        net_profit = total_funding - total_expenses
    else:
        net_profit = total_returns - total_funding

    transactions_data = []
    
    # 3. Build the Ledger Data
    for t in all_transactions:
        mode = t.get_investment_mode_display() or "Unknown"
        
        # Check if it belongs to a Block or Livestock
        if t.block:
            target_name = f"Block {t.block.block_number}"
            owner_name = t.block.owner.name if t.block.owner else '—'
        else:
            target_name = f"🐄 {t.livestock.name}"
            owner_name = t.livestock.owner.name if t.livestock.owner else '—'

        if t.transaction_type == 'EXPENSE':
            cat = t.get_expense_category_display() or "General"
            desc = f"{cat} paid via {mode}"
            amount = -float(t.amount) 
            is_income = False
        else:
            desc = f"Funding received via {mode}"
            amount = float(t.amount)   
            is_income = True

        transactions_data.append({
            'date': t.date, 
            'block': target_name, 
            'owner_name': owner_name,
            'description': desc,
            'amount': amount,
            'is_income': is_income,                    
            'is_funding': (t.transaction_type == 'FUNDING'), 
            'is_expense': (t.transaction_type == 'EXPENSE'),                  
        })

                
    # Add Harvests
    for h in harvests:
        if h.revenue and h.revenue > 0:
            transactions_data.append({
                'date': h.harvest_date,
                'block': h.block.block_number,
                'owner_name': h.block.owner.name if h.block.owner else '—',
                'description': f"{h.plant_type} (Row {h.row_number})",
                'amount': float(h.revenue),
                'is_income': True,
                'is_funding': False,
                'is_expense': False,
            })
            
    # Sort: Newest dates first. 
    transactions_data.sort(key=lambda x: (str(x['date']), x['is_income']), reverse=True)
    # ==========================================

        # --- LIVESTOCK DATA (Grouped) ---

    """ 
    if request.user.is_superuser or request.user.is_staff:
        raw_livestock = Livestock.objects.all()
      else:
        owner = _owner_for_user(request.user)
        raw_livestock = Livestock.objects.filter(owner=owner) if owner else Livestock.objects.none() 
    """

    # Group by shed name
    livestock_dict = defaultdict(lambda: {
        'name': '',
        'type': '',
        'type_display': '',
        'total_count': 0,
        'owner_details': {}
    })

    for animal in livestock_list:
        key = animal.name
        if not livestock_dict[key]['name']:
            livestock_dict[key]['name'] = animal.name
            livestock_dict[key]['type'] = animal.livestock_type
            livestock_dict[key]['type_display'] = animal.get_livestock_type_display()
        
        livestock_dict[key]['total_count'] += animal.count
        
        # Track how many animals each owner has

        if animal.owner:
            owner_name = animal.owner.name
            livestock_dict[key]['owner_details'][owner_name] = livestock_dict[key]['owner_details'].get(owner_name, 0) + animal.count

    # Convert to a standard list and format the owners
    grouped_livestock = []
    for key, data in livestock_dict.items():
        # Join owner names with a comma if there are multiple
        #owners_list = ", ".join(sorted(data['owners'])) if data['owners'] else "—"
        
        grouped_livestock.append({
            'name': data['name'],
            'type': data['type'],
            'type_display': data['type_display'],
            'count': data['total_count'],
            'owner_details': data['owner_details'],
        })

    context = {
        'grid': grid,
        'status_counts': status_counts,
        'total_blocks': visible_qs.count(),
        'allocated_count': allocated_count,
        'free_count': free_count,
        'cultivating_unowned': cultivating_unowned,
        'livestock_list': grouped_livestock,   
        
        # Pass the financial variables to the template
        'total_funding': total_funding,
        'total_expenses': total_expenses,
        'total_returns': total_returns,
        'net_profit': net_profit,
        'transactions': transactions_data,
    }
    return render(request, 'farm/dashboard.html', context)
@login_required
def block_detail(request, block_number):
    block = get_object_or_404(Block, block_number=block_number)

    is_superuser = request.user.is_superuser
    is_staff = request.user.is_staff

    # Permission to VIEW: superuser, staff, or the owner of this block
    if not (is_superuser or is_staff):
        owner = _owner_for_user(request.user)
        if owner is None or block.owner_id != owner.id:
            return HttpResponseForbidden("You don't have access to this block.")

    # Permission to EDIT: only superuser or staff
    can_edit = is_superuser or is_staff

    if request.method == 'POST':
        if not can_edit:
            return HttpResponseForbidden("Owners cannot update rows.")

        row_id = request.POST.get('row_id')
        new_status = request.POST.get('status')
        plant_type = request.POST.get('plant_type', '').strip()
        count_per = request.POST.get('count_per_plantation', '').strip()
        yield_per = request.POST.get('yield_per_plantation', '').strip()
        duration = request.POST.get('duration', '').strip()
        rate_raw = request.POST.get('rate', '').strip()

        row = get_object_or_404(Row, id=row_id, block=block)
        was_harvested = (row.status == 'HARVESTED')
        old_status = row.status
        
        # Check if staff clicked the "Reset for Next Harvest" button
        if request.POST.get('reset_harvest'):
            row.status = 'WATERING' # Set it back to watering (or PLOWING if you prefer)
            row.harvest_date = None # Clear the previous harvest date
            row.save()
            messages.success(request, f'🔄 Row {row.row_number} reset for the next harvest.')
            return redirect('block_detail', block_number=block_number)
        # --- Track what changed for the history log ---
        changes = []
        if row.status != new_status: changes.append(f"Status to '{new_status}'")
        if row.plant_type != plant_type: changes.append(f"Plant to '{plant_type}'")
        if row.count_per_plantation != count_per: changes.append(f"Count to '{count_per}'")
        if row.yield_per_plantation != yield_per: changes.append(f"Yield to '{yield_per}'")
        if row.duration != duration: changes.append(f"Duration to '{duration}'")
        if str(row.rate or '') != rate_raw: changes.append(f"Rate to '{rate_raw}'")

        # Apply the updates
        if new_status in dict(Row.STATUS_CHOICES):
            row.status = new_status
        row.plant_type = plant_type
        row.count_per_plantation = count_per
        row.yield_per_plantation = yield_per
        row.duration = duration

        if rate_raw == '':
            row.rate = None
        else:
            from decimal import Decimal, InvalidOperation
            try:
                row.rate = Decimal(rate_raw)
            except (InvalidOperation, ValueError):
                messages.error(request, f'Invalid rate "{rate_raw}" for row {row.row_number}.')
                return redirect('block_detail', block_number=block_number)

        row.save()

        # --- Log to Admin History ---
        if changes:
            from .admin import log_row_update
            log_row_update(request, row, f"Updated from portal: {', '.join(changes)}")


        # --- Auto-create a HarvestRecord on transition into HARVESTED ---
        if row.status == 'HARVESTED' and old_status != 'HARVESTED':
            messages.success(request, f'🌾 Row {row.row_number} harvested — history saved!')
        else:
            messages.success(request, f'Row {row.row_number} updated.')
        return redirect('block_detail', block_number=block_number)

    rows = block.rows.all().order_by('row_number')
    #from .models import DURATION_CHOICES
    return render(request, 'farm/block_detail.html', {
        'block': block,
        'rows': rows,
        'status_choices': Row.STATUS_CHOICES,
        'duration_choices': DURATION_CHOICES,
        'can_edit': can_edit,
    })
@login_required
def block_history(request, block_number):
    from .models import HarvestRecord
    block = get_object_or_404(Block, block_number=block_number)

    is_staff_or_admin = request.user.is_superuser or request.user.is_staff
    # Permission: superuser, staff, or block owner
    if not (request.user.is_superuser or request.user.is_staff):
        owner = _owner_for_user(request.user)
        if owner is None or block.owner_id != owner.id:
            return HttpResponseForbidden("You don't have access to this block.")

    # Handle file upload
    if request.method == 'POST':
        if not is_staff_or_admin:
            return HttpResponseForbidden("Only staff can upload receipts.")
        
        record_id = request.POST.get('record_id')
        record = get_object_or_404(HarvestRecord, id=record_id, block=block)
       
        
        
        if request.FILES.get('receipt'):
            record.receipt = request.FILES['receipt']
            record.save()
            messages.success(request, 'Receipt uploaded successfully!')
        else:
            messages.error(request, 'No file selected.')

        return redirect('block_history', block_number=block_number)


    records = HarvestRecord.objects.filter(block=block)

    total_revenue = sum(float(r.revenue or 0) for r in records)

    return render(request, 'farm/block_history.html', {
        'block': block,
        'records': records,
        'total_revenue': total_revenue,
        'record_count': records.count(),
        'can_edit': is_staff_or_admin,
    })
@login_required
def harvest_calendar(request):
    from .models import HarvestRecord

    # Parse year/month from URL or default to today
    today = date.today()
    try:
        year = int(request.GET.get('year', today.year))
        month = int(request.GET.get('month', today.month))
        if not (1 <= month <= 12):
            raise ValueError
    except (ValueError, TypeError):
        year, month = today.year, today.month

    # Determine which blocks this user can see
    if request.user.is_superuser or request.user.is_staff:
        visible_blocks = Block.objects.all()
    else:
        owner = _owner_for_user(request.user)
        visible_blocks = Block.objects.filter(owner=owner) if owner else Block.objects.none()

    # Pull harvests for the visible month
    records = HarvestRecord.objects.filter(
        block__in=visible_blocks,
        harvest_date__year=year,
        harvest_date__month=month,
    ).order_by('harvest_date', 'block__block_number', 'row_number')

    # Group records by day
    records_by_day = {}
    for rec in records:
        records_by_day.setdefault(rec.harvest_date.day, []).append(rec)

    # Build the calendar grid (weeks of days, Mon=0 ... Sun=6)
    cal = Calendar(firstweekday=0)  # 0 = Monday
    month_days = cal.monthdayscalendar(year, month)

    # Month totals
    month_total_records = records.count()
    month_total_revenue = sum(float(r.revenue or 0) for r in records)

    # Prev / next month navigation
    if month == 1:
        prev_year, prev_month = year - 1, 12
    else:
        prev_year, prev_month = year, month - 1
    if month == 12:
        next_year, next_month = year + 1, 1
    else:
        next_year, next_month = year, month + 1

    context = {
        'year': year,
        'month': month,
        'month_name': date(year, month, 1).strftime('%B %Y'),
        'month_days': month_days,
        'records_by_day': records_by_day,
        'month_total_records': month_total_records,
        'month_total_revenue': month_total_revenue,
        'prev_year': prev_year,
        'prev_month': prev_month,
        'next_year': next_year,
        'next_month': next_month,
        'today_day': today.day if (today.year == year and today.month == month) else None,
    }
    return render(request, 'farm/harvest_calendar.html', context)