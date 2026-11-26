from django.contrib.auth import get_user_model
from django.db import transaction

from requests_app.models import ServiceRequest, WorkOrder

User = get_user_model()
item = ServiceRequest.objects.filter(
    status=ServiceRequest.Status.OPEN, work_order__isnull=True
).first()
technician = User.objects.get(username="technician1")
before_status = item.status
before_count = WorkOrder.objects.filter(service_request=item).count()
try:
    with transaction.atomic():
        WorkOrder.objects.create(service_request=item, technician=technician)
        item.status = ServiceRequest.Status.ASSIGNED
        item.save(update_fields=["status", "updated_at"])
        raise RuntimeError("Deliberate failure for rollback test")
except RuntimeError as exc:
    print(exc)
item.refresh_from_db()
after_count = WorkOrder.objects.filter(service_request=item).count()
print("status:", before_status, "->", item.status)
print("work orders:", before_count, "->", after_count)