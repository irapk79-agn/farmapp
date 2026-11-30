from django.db import models
from django.utils import timezone
#from django import forms
from django.core.exceptions import ValidationError

DURATION_CHOICES = [
     ('', '— Select duration —'),
     ('25-40 days (~1 month)', '25–40 days (~1 month)'),
     ('2 months', '2 months'),
     ('3 months', '3 months'),
     ('4 months', '4 months'),
     ('5 months', '5 months'),
     ('6 months', '6 months'),
     ('9 months', '9 months'),
     ('12 months', '12 months'),
     ('perennial', 'Perennial'),
    ]

class Owner(models.Model):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)

    def __str__(self):
        return self.name


class Block(models.Model):
    block_number = models.PositiveIntegerField(unique=True)
    owner = models.ForeignKey(Owner, on_delete=models.SET_NULL,
                              null=True, blank=True, related_name='blocks')
    notes = models.TextField(blank=True)
    
    # --- NEW FINANCIAL FIELDS ---
    """amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=0.00,
        help_text="Total amount invested in this block."
    )

    transaction_type = models.CharField(
        max_length=20, 
        choices=[('FUNDING', 'Funding (In)'), ('EXPENSE', 'Expense (Out)')],
        default='FUNDING',
        verbose_name="Transaction Type",
        help_text="Is this money received from the owner, or money spent on the farm?"
    )
    investment_mode = models.CharField(
        max_length=20, blank=True,
        choices=[
            ('CASH', 'Cash'),
            ('UPI', 'UPI'),
            ('BANK', 'Bank Transfer'),
            ('OTHER', 'Other'),
        ]
    )"""
    # ----------------------------
    expense_category = models.CharField(
        max_length=30, blank=True,
        choices=[
            ('SEEDS', 'Seeds'),
            ('LABOR', 'Labor / Wages'),
            ('FERTILIZER', 'Fertilizer / Pesticides'),
            ('EQUIPMENT', 'Equipment'),
            ('IRRIGATION', 'Irrigation / Water'),
            ('FODDER', 'Fodder / Feed'),
            ('MEDICINE', 'Medicines / Vaccines'),
            ('BREEDING', 'Breeding'),
            ('VET', 'Veterinary Services'),
            ('OTHER', 'Other'),
        ],
        help_text="What was this investment used for? Only fill this if the transaction is an Expense."
    )

    def __str__(self):
        return f"Block {self.block_number}"


class Row(models.Model):
    STATUS_CHOICES = [
        ('PLOWING', 'Plowing'),
        ('SEEDING', 'Seeding'),
        ('WATERING', 'Watering'),
        ('READY_TO_HARVEST', 'Ready to Harvest'),
        ('HARVESTED', 'Harvested'),
    ]
    count_per_plantation = models.CharField(
        max_length=50, blank=True,
        help_text="e.g. 100 plants, 101 rows"
    )
    yield_per_plantation = models.CharField(
        max_length=50, blank=True,
        help_text="e.g. 300 kg, 202 bunches"
    )
    rate = models.DecimalField(
        max_digits=10, decimal_places=2,
        null=True, blank=True,
        help_text="Rate per unit (e.g. 20 for ₹20/kg)"
    )
    duration = models.CharField(
        max_length=30, choices=DURATION_CHOICES, blank=True
    )
    
    @property
    def numeric_yield(self):
        """Extract the first number from yield_per_plantation (e.g. '300 kg' -> 300)."""
        import re
        if not self.yield_per_plantation:
            return None
        match = re.search(r'(\d+(?:\.\d+)?)', str(self.yield_per_plantation))
        return float(match.group(1)) if match else None

    @property
    def revenue_per_plantation(self):
        """Rate × Yield — returns None if either is missing."""
        if self.rate is None or self.numeric_yield is None:
            return None
        return float(self.rate) * self.numeric_yield

    @property
    def revenue_display(self):
        """Formatted revenue string for templates."""
        r = self.revenue_per_plantation
        if r is None:
            return '—'
        return f"₹{r:,.2f}" 
    PLANT_ICONS = {
        'mango': '🥭',
        'coconut': '🌴',
        'coconut tree': '🌴',
        'banana': '🍌',
        'tomato': '🍅',
        'potato': '🥔',
        'onion': '🧅',
        'carrot': '🥕',
        'corn': '🌽',
        'maize': '🌽',
        'rice': '🌾',
        'paddy': '🌾',
        'wheat': '🌾',
        'sugarcane': '🎋',
        'tea': '🍃',
        'coffee': '☕',
        'grape': '🍇',
        'grapes': '🍇',
        'apple': '🍎',
        'orange': '🍊',
        'lemon': '🍋',
        'watermelon': '🍉',
        'strawberry': '🍓',
        'pepper': '🌶️',
        'chilli': '🌶️',
        'chili': '🌶️',
        'brinjal': '🍆',
        'eggplant': '🍆',
        'cucumber': '🥒',
        'pumpkin': '🎃',
        'groundnut': '🥜',
        'peanut': '🥜',
        'sunflower': '🌻',
        'rose': '🌹',
        'flower': '🌸',
        'tulsi': '🌿',
        'herb': '🌿',
    }

    
    @property
    def plant_icon(self):
        if not self.plant_type:
            return '🌱'   # default seedling
        key = self.plant_type.strip().lower()
        # Try exact match first
        if key in self.PLANT_ICONS:
            return self.PLANT_ICONS[key]
        # Then try substring match (e.g. "mango tree" → mango)
        for name, icon in self.PLANT_ICONS.items():
            if name in key:
                return icon
        return '🌱' 

    @property
    def days_since_seeding(self):
        from django.utils import timezone
        if not self.seeding_date:
            return None
        return (timezone.now().date() - self.seeding_date).days

    block = models.ForeignKey(Block, on_delete=models.CASCADE, related_name='rows')
    row_number = models.PositiveIntegerField()
    plant_type = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PLOWING')
    planted_date = models.DateField(null=True, blank=True)
    harvest_date = models.DateField(null=True, blank=True)
    seeding_date = models.DateField(null=True, blank=True)

    class Meta:
        unique_together = ('block', 'row_number')
        ordering = ['block__block_number', 'row_number']

    def __str__(self):
        return f"B{self.block.block_number}-R{self.row_number} ({self.status})"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Remember the original status when the object is loaded from the database
        self._original_status = self.status
    
    def save(self, *args, **kwargs):
        from django.utils import timezone
        
        # 1. Auto-stamp seeding_date ONLY when transitioning INTO 'SEEDING' from another status
        if self.status == 'SEEDING' and self._original_status != 'SEEDING':
            self.seeding_date = timezone.now().date()

        # 2. Detect if we are transitioning INTO 'HARVESTED'
        is_new_harvest = (self.status == 'HARVESTED' and self._original_status != 'HARVESTED')

        super().save(*args, **kwargs)

        # 3. Create the HarvestRecord automatically
        if is_new_harvest:
            from .models import HarvestRecord # Avoid circular import
            days = None
            if self.seeding_date:
                days = (timezone.now().date() - self.seeding_date).days
                
            HarvestRecord.objects.create(
                block=self.block,
                row_number=self.row_number,
                plant_type=self.plant_type,
                count_per_plantation=self.count_per_plantation,
                yield_per_plantation=self.yield_per_plantation,
                duration=self.duration,
                rate=self.rate,
                revenue=self.revenue_per_plantation,
                seeding_date=self.seeding_date,
                days_to_harvest=days,
                harvested_by="System/Admin",
            )
            
        # 4. Update the remembered status so subsequent saves work correctly
        self._original_status = self.status

class HarvestRecord(models.Model):
    """
    A permanent snapshot of a row at the time it was harvested.
    Created automatically when a row's status is set to HARVESTED.
    """
    block = models.ForeignKey(Block, on_delete=models.CASCADE, related_name='harvest_records')
    row_number = models.PositiveIntegerField()

    plant_type = models.CharField(max_length=100, blank=True)
    count_per_plantation = models.CharField(max_length=50, blank=True)
    yield_per_plantation = models.CharField(max_length=50, blank=True)
    duration = models.CharField(max_length=30, blank=True)
    rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    seeding_date = models.DateField(null=True, blank=True)
    days_to_harvest = models.PositiveIntegerField(null=True, blank=True)

    # Snapshot of computed revenue at harvest time (so it doesn't change if rate changes later)
    revenue = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    harvest_date = models.DateField(auto_now_add=True)
    harvested_by = models.CharField(max_length=100, blank=True)
    receipt = models.FileField(
    upload_to='receipts/', 
    null=True, 
    blank=True, 
    help_text="Upload a photo or PDF of the harvest receipt."
    )

    class Meta:
        ordering = ['-harvest_date', 'block__block_number', 'row_number']

    def __str__(self):
        return f"B{self.block.block_number}-R{self.row_number} harvested {self.harvest_date}"

class Transaction(models.Model):
    block = models.ForeignKey(Block, on_delete=models.CASCADE, related_name='transactions', null=True, blank=True)
    date = models.DateField(default=timezone.now)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    # Add the link to Livestock
    livestock = models.ForeignKey('Livestock', on_delete=models.CASCADE, related_name='transactions', null=True, blank=True)
    
    TRANSACTION_TYPES = [
        ('FUNDING', 'Funding (In)'),
        ('EXPENSE', 'Expense (Out)'),
    ]
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPES, default='FUNDING')
    
    investment_mode = models.CharField(
        max_length=20, blank=True,
        choices=[('CASH', 'Cash'), ('UPI', 'UPI'), ('BANK', 'Bank Transfer'), ('OTHER', 'Other')]
    )
    expense_category = models.CharField(
        max_length=30, blank=True,
        choices=[
            # Crop categories
            ('SEEDS', 'Seeds'),
            ('LABOR', 'Labor / Wages'),
            ('FERTILIZER', 'Fertilizer / Pesticides'),
            ('IRRIGATION', 'Irrigation / Water'),
            ('EQUIPMENT', 'Equipment'),
            # Livestock categories
            ('FODDER', 'Fodder / Feed'),
            ('MEDICINE', 'Medicines / Vaccines'),
            ('BREEDING', 'Breeding'),
            ('VET', 'Veterinary Services'),
            # Shared
            ('OTHER', 'Other'),
        ]
    )
    notes = models.CharField(max_length=255, blank=True)
    def clean(self):
        super().clean()
        if not self.block and not self.livestock:
            raise ValidationError("A transaction must be linked to a Block or Livestock.")
        if self.block and self.livestock:
            raise ValidationError("A transaction cannot be linked to both a Block and Livestock.")
        # Validation: If Funding, category must be empty
        if self.transaction_type == 'FUNDING' and self.expense_category:
            raise ValidationError({
                'expense_category': "Expense Category can only be set if the Transaction Type is 'Expense'. Please clear it or change the type."
            })
        
        # Validation: If Expense, category should ideally be chosen (optional but good practice)
        if self.transaction_type == 'EXPENSE' and not self.expense_category:
            raise ValidationError({
                'expense_category': "Please select an Expense Category for this expense."
            })

    class Meta:
        ordering = ['-date', '-id']

    def __str__(self):
        if not self.pk:
            return "New Transaction"

        if self.block:
            target = f"Block {self.block.block_number}"
        elif self.livestock:
            target = f"Livestock: {self.livestock.name}"
        else:
            target = "Unassigned"
            
        return f"{self.transaction_type} ₹{self.amount} for {target}"


class Livestock(models.Model):
    LIVESTOCK_TYPES = [
        ('CATTLE', 'Cattle (Cows/Buffaloes)'),
        ('HORSE', 'Horse Stable'),
        ('POULTRY', 'Hen Shed'),
        ('CHOW', 'Chow Shed (Fodder)'),
        ('OTHER', 'Other'),
    ]

    name = models.CharField(max_length=100, help_text="e.g. Cow Shed A, Hen House 1")
    livestock_type = models.CharField(max_length=20, choices=LIVESTOCK_TYPES)
    owner = models.ForeignKey(Owner, on_delete=models.SET_NULL, null=True, blank=True, related_name='livestock')
    
    count = models.PositiveIntegerField(default=0, help_text="Number of animals currently in this shed")
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"{self.get_livestock_type_display()} - {self.name}"