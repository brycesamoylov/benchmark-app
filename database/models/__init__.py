"""Database model registry.

Importing this module registers every table on :class:`database.base.Base`,
which is required by Alembic autogeneration and metadata-based tests.
"""

from database.models.academics import (
    AssessmentResult,
    AttendanceRecord,
    CollegeReadinessRecord,
    CourseworkRecord,
    CTERecord,
    DemographicRecord,
    DisciplineRecord,
    DropoutRecord,
    DualEnrollmentRecord,
    EnrollmentRecord,
    FinanceRecord,
    GraduationRecord,
    SchoolIndexRecord,
    StaffRecord,
    TeacherCountRecord,
)
from database.models.assessment_trends import (
    AssessmentOrganizationMapping,
    AssessmentSourceKind,
    AssessmentTrendImport,
)
from database.models.contracts import Contract, ContractGoal, GoalFormula, SchoolContract
from database.models.goal_admin import GoalCatalogRevision, GoalRevisionStatus
from database.models.imports import DatasetVersion, HistoricalImport, ImportJob
from database.models.nwea import (
    NWEAAggregate,
    NWEAImportBatch,
    NWEASeason,
    NWEASubject,
    SchoolAlias,
)
from database.models.nwea_results import NWEACalculatorImport, NWEACalculatorResult
from database.models.reference import (
    District,
    IntermediateSchoolDistrict,
    MetricDefinition,
    School,
    StudentGroup,
)
from database.models.school_index import SchoolIndexImport

__all__ = [
    "NWEACalculatorImport",
    "NWEACalculatorResult",
    "AssessmentResult",
    "AssessmentOrganizationMapping",
    "AssessmentSourceKind",
    "AssessmentTrendImport",
    "AttendanceRecord",
    "CollegeReadinessRecord",
    "Contract",
    "ContractGoal",
    "CourseworkRecord",
    "CTERecord",
    "DatasetVersion",
    "DemographicRecord",
    "DisciplineRecord",
    "District",
    "DropoutRecord",
    "DualEnrollmentRecord",
    "EnrollmentRecord",
    "FinanceRecord",
    "GoalFormula",
    "GoalCatalogRevision",
    "GoalRevisionStatus",
    "GraduationRecord",
    "HistoricalImport",
    "ImportJob",
    "IntermediateSchoolDistrict",
    "MetricDefinition",
    "NWEAAggregate",
    "NWEAImportBatch",
    "NWEASeason",
    "NWEASubject",
    "School",
    "SchoolAlias",
    "SchoolContract",
    "SchoolIndexRecord",
    "SchoolIndexImport",
    "StaffRecord",
    "StudentGroup",
    "TeacherCountRecord",
]
