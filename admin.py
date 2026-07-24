from django.contrib import admin
from .models import User, DriverProfile, Order

@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'phone', 'role', 'created_at')

@admin.register(DriverProfile)
class DriverProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'car_model', 'car_number', 'status', 'balance')

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'order_type', 'city', 'price', 'status', 'created_at')
    list_filter = ('order_type', 'city', 'status')