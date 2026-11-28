from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from ..models import Category, ServiceRequest, WorkOrder
from ..services import service_request_assign


class WorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user("owner", password="pass12345")
        self.other = User.objects.create_user("other", password="pass12345")
        self.manager = User.objects.create_user("manager", password="pass12345", is_staff=True)
        self.tech = User.objects.create_user("tech", password="pass12345", is_staff=True)
        self.category = Category.objects.create(name="Facilities")
        self.item = self.make_request(self.owner, "Projector does not display")

    def make_request(self, requester, title):
        return ServiceRequest.objects.create(
            requester=requester, category=self.category, title=title,
            description="Test description.", location="Room B12", priority=3,
        )

    def test_non_staff_assignment_returns_403_and_creates_no_work_order(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("requests:assign", args=[self.item.id]), {"technician": self.tech.id}
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(WorkOrder.objects.count(), 0)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, ServiceRequest.Status.OPEN)

    def test_staff_assignment_creates_one_work_order_and_sets_assigned(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("requests:assign", args=[self.item.id]), {"technician": self.tech.id}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(WorkOrder.objects.filter(service_request=self.item).count(), 1)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, ServiceRequest.Status.ASSIGNED)
        self.assertEqual(self.item.work_order.technician, self.tech)

    def test_resolution_without_assignment_leaves_request_unchanged(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("requests:resolve", args=[self.item.id]), {"work_notes": "Fixed it."}
        )
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, ServiceRequest.Status.OPEN)
        self.assertIsNone(self.item.resolved_at)
        self.assertEqual(WorkOrder.objects.count(), 0)

    def test_assigned_technician_resolution_changes_both_models(self):
        service_request_assign(item=self.item, technician=self.tech, actor=self.manager)
        self.client.force_login(self.tech)
        response = self.client.post(
            reverse("requests:resolve", args=[self.item.id]),
            {"work_notes": "Replaced the HDMI cable."},
        )
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, ServiceRequest.Status.RESOLVED)
        self.assertIsNotNone(self.item.resolved_at)
        self.assertEqual(self.item.resolution_summary, "Replaced the HDMI cable.")
        work_order = WorkOrder.objects.get(service_request=self.item)
        self.assertEqual(work_order.work_notes, "Replaced the HDMI cable.")
        self.assertIsNotNone(work_order.completed_at)

    def test_filtered_pagination_preserves_q_and_status(self):
        for number in range(12):
            self.make_request(self.owner, f"Pagination test {number:02d}")
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse("requests:list"), {"q": "Pagination", "status": "open", "page": 2}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["page_obj"].number, 2)
        self.assertEqual(len(response.context["page_obj"]), 2)
        self.assertEqual(response.context["query"], "Pagination")
        self.assertEqual(response.context["selected_status"], "open")
        self.assertEqual(response.context["querystring"], "q=Pagination&status=open")

    def test_summary_counts_only_visible_requests(self):
        self.make_request(self.other, "Other user request one")
        self.make_request(self.other, "Other user request two")
        self.client.force_login(self.owner)
        owner_summary = self.client.get(reverse("requests:list")).context["summary"]
        self.assertEqual(owner_summary["open"], 1)
        self.client.force_login(self.manager)
        staff_summary = self.client.get(reverse("requests:list")).context["summary"]
        self.assertEqual(staff_summary["open"], 3)
