from django.contrib import admin
from .models import ApiToken, SyncLog

admin.site.register(ApiToken)
admin.site.register(SyncLog)
