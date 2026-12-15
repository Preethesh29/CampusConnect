from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import (
    Application,
    Department,
    Interview,
    JobPosting,
    RecruiterProfile,
    Skill,
    StudentProfile,
    UserProfile,
)

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    phone = serializers.CharField(source="profile.phone", read_only=True, default="")

    class Meta:
        model = User
        fields = ("id", "username", "email", "first_name", "last_name", "role", "phone", "is_active")

    def get_role(self, obj):
        profile = getattr(obj, "profile", None)
        if profile:
            return profile.role
        return "ADMIN" if obj.is_superuser else "STUDENT"


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    role = serializers.ChoiceField(
        choices=UserProfile.Role.choices,
        default=UserProfile.Role.STUDENT,
    )
    phone = serializers.CharField(required=False, allow_blank=True, default="")

    class Meta:
        model = User
        fields = (
            "username",
            "email",
            "password",
            "first_name",
            "last_name",
            "role",
            "phone",
        )

    def create(self, validated_data):
        role = validated_data.pop("role", UserProfile.Role.STUDENT)
        phone = validated_data.pop("phone", "")
        user = User.objects.create_user(**validated_data)
        UserProfile.objects.create(user=user, role=role, phone=phone)
        return user


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ("id", "name", "code")


class SkillSerializer(serializers.ModelSerializer):
    class Meta:
        model = Skill
        fields = ("id", "name")


class StudentProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    department_detail = DepartmentSerializer(source="department", read_only=True)
    skills_detail = SkillSerializer(source="skills", many=True, read_only=True)

    class Meta:
        model = StudentProfile
        fields = (
            "id",
            "user",
            "roll_number",
            "department",
            "department_detail",
            "cgpa",
            "backlogs",
            "graduation_year",
            "skills",
            "skills_detail",
            "resume",
        )


class RecruiterProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = RecruiterProfile
        fields = (
            "id",
            "user",
            "company_name",
            "company_website",
            "designation",
            "is_verified",
        )
        read_only_fields = ("is_verified",)


def check_student_eligibility(student: StudentProfile, job: JobPosting) -> tuple[bool, str]:
    if student.cgpa < job.min_cgpa:
        return False, f"Minimum CGPA required is {job.min_cgpa}."
    if student.backlogs > job.max_backlogs:
        return False, f"Maximum allowed backlogs is {job.max_backlogs}."
    allowed_depts = job.allowed_departments.all()
    if allowed_depts.exists() and student.department not in allowed_depts:
        return False, "Your department is not eligible for this posting."
    required_skills = set(job.required_skills.values_list("id", flat=True))
    if required_skills:
        student_skills = set(student.skills.values_list("id", flat=True))
        if not required_skills.issubset(student_skills):
            return False, "You do not have all required skills for this posting."
    return True, "Eligible"


class JobPostingSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="recruiter.company_name", read_only=True)
    is_eligible = serializers.SerializerMethodField()

    class Meta:
        model = JobPosting
        fields = (
            "id",
            "recruiter",
            "company_name",
            "title",
            "description",
            "location",
            "package_lpa",
            "min_cgpa",
            "max_backlogs",
            "allowed_departments",
            "required_skills",
            "deadline",
            "status",
            "jd_file",
            "created_at",
            "is_eligible",
        )
        read_only_fields = ("recruiter", "status", "created_at")

    def get_is_eligible(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return None
        student = getattr(request.user, "student_profile", None)
        if not student:
            return None
        eligible, _ = check_student_eligibility(student, obj)
        return eligible


class ApplicationSerializer(serializers.ModelSerializer):
    student_roll = serializers.CharField(source="student.roll_number", read_only=True)
    student_resume = serializers.SerializerMethodField()
    job_title = serializers.CharField(source="job.title", read_only=True)
    company_name = serializers.CharField(source="job.recruiter.company_name", read_only=True)

    class Meta:
        model = Application
        fields = (
            "id",
            "student",
            "student_roll",
            "student_resume",
            "job",
            "job_title",
            "company_name",
            "status",
            "applied_at",
            "updated_at",
        )
        read_only_fields = ("student", "status", "applied_at", "updated_at")

    def get_student_resume(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return None
        role = getattr(getattr(request.user, "profile", None), "role", None)
        if role == "RECRUITER":
            if obj.resume:
                return obj.resume.url
            if obj.student.resume:
                return obj.student.resume.url
        return None


class InterviewSerializer(serializers.ModelSerializer):
    job_title = serializers.CharField(source="application.job.title", read_only=True)
    student_roll = serializers.CharField(source="application.student.roll_number", read_only=True)

    class Meta:
        model = Interview
        fields = (
            "id",
            "application",
            "job_title",
            "student_roll",
            "scheduled_at",
            "mode",
            "location_or_link",
            "result",
            "feedback",
        )
