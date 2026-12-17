from django.contrib import admin

from .models import Alert, Asset, AuditLog, FicheProduct, Lot, LotDocumentMatch, LotEvent, LotTransformation, OcrJob, ProductAlias

for model in (FicheProduct, ProductAlias, Lot, Asset, Alert, OcrJob, LotEvent, LotTransformation, LotDocumentMatch, AuditLog):
    admin.site.register(model)
