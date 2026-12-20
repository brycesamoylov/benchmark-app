"""Normalized academic, operational, and financial fact models."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SourceFactMixin:
    """Shared organization snapshot and provenance fields for imported facts."""

    dataset_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset_versions.id"), nullable=False, index=True
    )
    school_id: Mapped[UUID | None] = mapped_column(ForeignKey("schools.id"), index=True)
    district_id: Mapped[UUID | None] = mapped_column(ForeignKey("districts.id"), index=True)
    isd_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("intermediate_school_districts.id"), index=True
    )
    student_group_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("student_groups.id"), index=True
    )
    school_code: Mapped[str | None] = mapped_column(String(10))
    district_code: Mapped[str | None] = mapped_column(String(10))
    isd_code: Mapped[str | None] = mapped_column(String(10))
    reporting_scope: Mapped[str | None] = mapped_column(String(20), index=True)
    source_entity_type: Mapped[str | None] = mapped_column(String(100))
    school_year: Mapped[str] = mapped_column(String(9), nullable=False, index=True)
    source_record_key: Mapped[str] = mapped_column(String(255), nullable=False)
    source_row_number: Mapped[int | None] = mapped_column(Integer)
    suppression_code: Mapped[str | None] = mapped_column(String(50))
    source_value_statuses: Mapped[dict[str, str] | None] = mapped_column(JSON)


class AssessmentResult(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """A normalized assessment result for an organization and subgroup."""

    __tablename__ = "assessment_results"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_assessment_results_source_record"
        ),
        Index(
            "ix_assessment_results_lookup",
            "school_id",
            "school_year",
            "assessment_name",
            "subject",
            "grade_level",
        ),
    )

    assessment_name: Mapped[str] = mapped_column(String(100), nullable=False)
    subject: Mapped[str] = mapped_column(String(100), nullable=False)
    grade_level: Mapped[str | None] = mapped_column(String(20))
    tested_count: Mapped[int | None] = mapped_column(Integer)
    proficient_count: Mapped[int | None] = mapped_column(Integer)
    participation_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    average_scale_score: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    percent_proficient: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    performance_level: Mapped[str | None] = mapped_column(String(100))
    source_display_values: Mapped[dict[str, str] | None] = mapped_column(JSON)


class AttendanceRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """Attendance and chronic-absence measures for a reporting scope."""

    __tablename__ = "attendance"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_attendance_source_record"
        ),
        Index("ix_attendance_lookup", "school_id", "school_year", "student_group_id"),
    )

    attendance_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    chronic_absenteeism_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    students_count: Mapped[int | None] = mapped_column(Integer)
    chronically_absent_count: Mapped[int | None] = mapped_column(Integer)
    chronically_absent_attendance_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    not_chronically_absent_count: Mapped[int | None] = mapped_column(Integer)
    not_chronically_absent_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    not_chronically_absent_attendance_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    days_possible: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    days_attended: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))


class GraduationRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """Graduation cohort results, including four-, five-, and six-year rates."""

    __tablename__ = "graduation"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_graduation_source_record"
        ),
        Index("ix_graduation_lookup", "school_id", "school_year", "cohort_length"),
    )

    cohort_year: Mapped[str | None] = mapped_column(String(9))
    cohort_length: Mapped[int] = mapped_column(Integer, nullable=False)
    cohort_count: Mapped[int | None] = mapped_column(Integer)
    graduate_count: Mapped[int | None] = mapped_column(Integer)
    off_track_continuing_count: Mapped[int | None] = mapped_column(Integer)
    other_completer_count: Mapped[int | None] = mapped_column(Integer)
    graduation_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))


class DropoutRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """Dropout counts and rates for a graduation cohort."""

    __tablename__ = "dropout"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_dropout_source_record"
        ),
        Index("ix_dropout_lookup", "school_id", "school_year", "cohort_length"),
    )

    cohort_year: Mapped[str | None] = mapped_column(String(9))
    cohort_length: Mapped[int] = mapped_column(Integer, nullable=False)
    cohort_count: Mapped[int | None] = mapped_column(Integer)
    dropout_count: Mapped[int | None] = mapped_column(Integer)
    dropout_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))


class EnrollmentRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """Enrollment, grade-level, and mobility measures."""

    __tablename__ = "enrollment"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_enrollment_source_record"
        ),
        Index(
            "ix_enrollment_lookup", "school_id", "school_year", "grade_level", "student_group_id"
        ),
    )

    grade_level: Mapped[str | None] = mapped_column(String(20))
    enrollment_count: Mapped[int | None] = mapped_column(Integer)
    full_time_equivalent: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    mobility_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    resident_status: Mapped[str | None] = mapped_column(String(100))


class DemographicRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """A normalized demographic count and share."""

    __tablename__ = "demographics"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_demographics_source_record"
        ),
        Index("ix_demographics_lookup", "school_id", "school_year", "student_group_id"),
    )

    grade_level: Mapped[str | None] = mapped_column(String(20))
    student_count: Mapped[int | None] = mapped_column(Integer)
    percent_of_students: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    economically_disadvantaged_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))


class FinanceRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """A district or school financial measure."""

    __tablename__ = "finance"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_finance_source_record"
        ),
        Index("ix_finance_lookup", "district_id", "school_year", "category", "fund_code"),
    )

    fiscal_year: Mapped[str] = mapped_column(String(9), nullable=False)
    category: Mapped[str] = mapped_column(String(150), nullable=False)
    fund_code: Mapped[str | None] = mapped_column(String(50))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    per_pupil_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))


class StaffRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """Staff counts, experience, ratios, and qualification measures."""

    __tablename__ = "staff"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", "source_record_key", name="uq_staff_source_record"),
        Index("ix_staff_lookup", "school_id", "school_year", "staff_category"),
    )

    staff_category: Mapped[str] = mapped_column(String(150), nullable=False)
    headcount: Mapped[int | None] = mapped_column(Integer)
    full_time_equivalent: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    average_years_experience: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    student_to_staff_ratio: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))
    certification_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))


class CourseworkRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """Course enrollment, completion, and instructor measures."""

    __tablename__ = "coursework"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_coursework_source_record"
        ),
        Index("ix_coursework_lookup", "school_id", "school_year", "course_subject"),
    )

    course_name: Mapped[str | None] = mapped_column(String(255))
    course_subject: Mapped[str] = mapped_column(String(150), nullable=False)
    grade_level: Mapped[str | None] = mapped_column(String(20))
    enrolled_count: Mapped[int | None] = mapped_column(Integer)
    completed_count: Mapped[int | None] = mapped_column(Integer)
    completion_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    instructor_count: Mapped[int | None] = mapped_column(Integer)


class CollegeReadinessRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """A postsecondary-readiness, AP, or college-enrollment measure."""

    __tablename__ = "college_readiness"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id",
            "source_record_key",
            name="uq_college_readiness_source_record",
        ),
        Index("ix_college_readiness_lookup", "school_id", "school_year", "metric_name"),
    )

    metric_name: Mapped[str] = mapped_column(String(150), nullable=False)
    participant_count: Mapped[int | None] = mapped_column(Integer)
    success_count: Mapped[int | None] = mapped_column(Integer)
    metric_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    unit: Mapped[str | None] = mapped_column(String(50))


class SchoolIndexRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """One official building-level School Index result for a school year."""

    __tablename__ = "school_index"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_school_index_source_record"
        ),
        Index("ix_school_index_lookup", "school_year", "district_code", "school_code"),
        Index("ix_school_index_search", "school_year", "building_name"),
        *(
            CheckConstraint(
                f"{column} IS NULL OR ({column} >= 0 AND {column} <= 100)",
                name=f"valid_{column}",
            )
            for column in (
                "overall_index",
                "growth_index",
                "proficiency_index",
                "graduation_index",
                "el_progress_index",
                "school_quality_index",
                "subject_participation_index",
                "el_participation_index",
            )
        ),
    )

    building_name: Mapped[str] = mapped_column(String(255), nullable=False)
    district_name: Mapped[str] = mapped_column(String(255), nullable=False)
    isd_name: Mapped[str] = mapped_column(String(255), nullable=False)
    charter_authorizer: Mapped[str | None] = mapped_column(String(255))
    charter_management: Mapped[str | None] = mapped_column(String(255))
    actual_grade_list: Mapped[str | None] = mapped_column(String(255))
    educational_settings: Mapped[str | None] = mapped_column(String(500))
    school_emphasis: Mapped[str | None] = mapped_column(String(100))
    school_status: Mapped[str] = mapped_column(String(50), nullable=False)
    close_date: Mapped[date | None] = mapped_column(Date)
    overall_index: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    growth_index: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    proficiency_index: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    graduation_index: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    el_progress_index: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    school_quality_index: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    subject_participation_index: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    el_participation_index: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    support_category_name: Mapped[str] = mapped_column(String(100), nullable=False)
    support_category_reason: Mapped[str | None] = mapped_column(Text)
    support_category_subgroup_list: Mapped[str | None] = mapped_column(Text)
    support_category_new_or_repeated: Mapped[str | None] = mapped_column(String(50))
    source_metadata: Mapped[dict[str, object] | None] = mapped_column(JSON)


class CTERecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """Career and Technical Education participation and completion."""

    __tablename__ = "cte"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", "source_record_key", name="uq_cte_source_record"),
        Index("ix_cte_lookup", "school_id", "school_year", "program_name"),
    )

    program_name: Mapped[str] = mapped_column(String(255), nullable=False)
    career_cluster: Mapped[str | None] = mapped_column(String(150))
    participant_count: Mapped[int | None] = mapped_column(Integer)
    completer_count: Mapped[int | None] = mapped_column(Integer)
    completion_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))


class DualEnrollmentRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """Dual-enrollment and early-middle-college participation."""

    __tablename__ = "dual_enrollment"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_dual_enrollment_source_record"
        ),
        Index("ix_dual_enrollment_lookup", "school_id", "school_year", "program_type"),
    )

    program_type: Mapped[str] = mapped_column(String(150), nullable=False)
    participant_count: Mapped[int | None] = mapped_column(Integer)
    course_count: Mapped[int | None] = mapped_column(Integer)
    credits_attempted: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    credits_earned: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))


class DisciplineRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """Discipline incident and affected-student measures."""

    __tablename__ = "discipline"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_discipline_source_record"
        ),
        Index("ix_discipline_lookup", "school_id", "school_year", "incident_type"),
    )

    incident_type: Mapped[str] = mapped_column(String(150), nullable=False)
    action_type: Mapped[str | None] = mapped_column(String(150))
    incident_count: Mapped[int | None] = mapped_column(Integer)
    student_count: Mapped[int | None] = mapped_column(Integer)
    incident_rate: Mapped[Decimal | None] = mapped_column(Numeric(9, 4))


class TeacherCountRecord(UUIDPrimaryKeyMixin, TimestampMixin, SourceFactMixin, Base):
    """Teacher headcount and full-time-equivalent totals by category."""

    __tablename__ = "teacher_counts"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_key", name="uq_teacher_counts_source_record"
        ),
        Index("ix_teacher_counts_lookup", "school_id", "school_year", "teacher_category"),
    )

    teacher_category: Mapped[str] = mapped_column(String(150), nullable=False)
    headcount: Mapped[int | None] = mapped_column(Integer)
    full_time_equivalent: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    notes: Mapped[str | None] = mapped_column(Text)
