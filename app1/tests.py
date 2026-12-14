from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Department, RecruiterProfile, Skill, StudentProfile, UserProfile

User = get_user_model()


class CampusConnectAPITests(APITestCase):
    def setUp(self):
        self.dept = Department.objects.create(name="Computer Science", code="CSE")
        self.skill = Skill.objects.create(name="Python")

        self.admin_user = User.objects.create_superuser(
            username="admin1", email="admin1@example.com", password="password123"
        )

        self.officer = User.objects.create_user(
            username="officer1", email="officer1@example.com", password="password123"
        )
        UserProfile.objects.create(user=self.officer, role=UserProfile.Role.PLACEMENT_OFFICER)

        self.recruiter_user = User.objects.create_user(
            username="recruiter1", email="recruiter1@example.com", password="password123"
        )
        UserProfile.objects.create(user=self.recruiter_user, role=UserProfile.Role.RECRUITER)
        self.recruiter = RecruiterProfile.objects.create(
            user=self.recruiter_user, company_name="Acme Corp", is_verified=False
        )

        self.student_user = User.objects.create_user(
            username="student1",
            email="student1@example.com",
            first_name="Asha",
            password="password123",
        )
        UserProfile.objects.create(user=self.student_user, role=UserProfile.Role.STUDENT)
        self.student = StudentProfile.objects.create(
            user=self.student_user,
            roll_number="CS2026001",
            department=self.dept,
            cgpa=8.5,
            backlogs=0,
            graduation_year=2026,
        )
        self.student.skills.add(self.skill)

    def test_register_login_by_username_and_email_and_me(self):
        res = self.client.post(
            "/api/auth/register/",
            {
                "username": "newstudent",
                "email": "new@example.com",
                "first_name": "Rohan",
                "password": "password123",
                "role": "STUDENT",
            },
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIn("token", res.data)

        # Login with username
        login_res = self.client.post(
            "/api/auth/login/",
            {"username": "newstudent", "password": "password123"},
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)

        # Login with email
        email_login = self.client.post(
            "/api/auth/login/",
            {"username": "new@example.com", "password": "password123"},
        )
        self.assertEqual(email_login.status_code, status.HTTP_200_OK)

        # /api/auth/me/
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {email_login.data['token']}")
        me_res = self.client.get("/api/auth/me/")
        self.assertEqual(me_res.status_code, status.HTTP_200_OK)
        self.assertEqual(me_res.data["first_name"], "Rohan")

    def test_forgot_and_reset_password(self):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode

        forgot_res = self.client.post(
            "/api/auth/forgot-password/", {"email": "student1@example.com"}
        )
        self.assertEqual(forgot_res.status_code, status.HTTP_200_OK)

        uid = urlsafe_base64_encode(force_bytes(self.student_user.pk))
        token = default_token_generator.make_token(self.student_user)
        reset_res = self.client.post(
            "/api/auth/reset-password/",
            {"uid": uid, "token": token, "new_password": "newpassword123"},
        )
        self.assertEqual(reset_res.status_code, status.HTTP_200_OK)

        login_res = self.client.post(
            "/api/auth/login/",
            {"username": "student1", "password": "newpassword123"},
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)

    def test_student_profile_update(self):
        self.client.force_authenticate(user=self.student_user)
        res = self.client.patch(
            "/api/student/profile/",
            {"cgpa": "9.10", "backlogs": 0},
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["cgpa"], "9.10")

    def test_end_to_end_placement_flow(self):
        # Officer verifies recruiter
        self.client.force_authenticate(user=self.officer)
        verify_res = self.client.post(
            f"/api/recruiters/{self.recruiter.id}/verify/", {"is_verified": True}
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertTrue(verify_res.data["is_verified"])

        # Recruiter posts job
        self.recruiter_user.refresh_from_db()
        self.client.force_authenticate(user=self.recruiter_user)
        job_res = self.client.post(
            "/api/jobs/",
            {
                "title": "Backend Engineer",
                "description": "Django & DRF role",
                "location": "Remote",
                "package_lpa": "12.00",
                "min_cgpa": "7.50",
                "max_backlogs": 0,
                "allowed_departments": [self.dept.id],
                "required_skills": [self.skill.id],
                "deadline": (timezone.now() + timedelta(days=10)).isoformat(),
            },
            format="json",
        )
        self.assertEqual(job_res.status_code, status.HTTP_201_CREATED)
        job_id = job_res.data["id"]

        # Officer approves job
        self.client.force_authenticate(user=self.officer)
        approve_res = self.client.post(f"/api/jobs/{job_id}/approve/", {"status": "APPROVED"})
        self.assertEqual(approve_res.status_code, status.HTTP_200_OK)

        # Student sees job as eligible and applies
        self.client.force_authenticate(user=self.student_user)
        list_res = self.client.get("/api/jobs/")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertTrue(list_res.data[0]["is_eligible"])

        app_res = self.client.post("/api/applications/", {"job": job_id})
        self.assertEqual(app_res.status_code, status.HTTP_201_CREATED)
        app_id = app_res.data["id"]

        # Recruiter shortlists & schedules interview
        self.client.force_authenticate(user=self.recruiter_user)
        status_res = self.client.patch(
            f"/api/applications/{app_id}/status/", {"status": "SHORTLISTED"}
        )
        self.assertEqual(status_res.status_code, status.HTTP_200_OK)

        iv_res = self.client.post(
            "/api/interviews/",
            {
                "application": app_id,
                "scheduled_at": (timezone.now() + timedelta(days=2)).isoformat(),
                "mode": "ONLINE",
                "location_or_link": "https://meet.example.com/123",
            },
        )
        self.assertEqual(iv_res.status_code, status.HTTP_201_CREATED)

        # Admin provisions an officer user
        self.client.force_authenticate(user=self.admin_user)
        admin_res = self.client.post(
            "/api/admin/users/",
            {
                "username": "officer2",
                "email": "officer2@example.com",
                "password": "password123",
                "role": "PLACEMENT_OFFICER",
            },
        )
        self.assertEqual(admin_res.status_code, status.HTTP_201_CREATED)

        # Officer checks analytics
        self.client.force_authenticate(user=self.officer)
        analytics_res = self.client.get("/api/analytics/")
        self.assertEqual(analytics_res.status_code, status.HTTP_200_OK)
        self.assertEqual(analytics_res.data["total_applications"], 1)
        self.assertEqual(analytics_res.data["scheduled_interviews"], 1)
        self.assertIn("department_stats", analytics_res.data)
        self.assertIn("recruiter_stats", analytics_res.data)

        # Admin adds & removes a department
        self.client.force_authenticate(user=self.admin_user)
        dept_res = self.client.post("/api/departments/", {"name": "Electronics", "code": "ECE"})
        self.assertEqual(dept_res.status_code, status.HTTP_201_CREATED)
        del_res = self.client.delete(f"/api/departments/{dept_res.data['id']}/")
        self.assertEqual(del_res.status_code, status.HTTP_204_NO_CONTENT)

    def test_all_template_routes_render(self):
        routes = [
            "/",
            "/login/",
            "/student/",
            "/student/jobs/",
            "/student/applications/",
            "/student/profile/",
            "/recruiter/",
            "/officer/",
            "/admin-dashboard/",
            "/analytics/",
            "/logout/",
        ]
        for route in routes:
            res = self.client.get(route)
            self.assertEqual(res.status_code, status.HTTP_200_OK, f"Route failed: {route}")
