"""Reject direct student identifier fields before normalizing or archiving imports.

This schema guard is additional protection, not proof of a source's provenance.
Only reviewed aggregate sources may be supplied to Benchmark.
"""

import re

_STUDENT_FIELDS = frozenset(
    {
        "studentname",
        "studentfirstname",
        "studentlastname",
        "studentid",
        "studentnumber",
        "studentidentifier",
        "studentuniqueid",
        "localstudentid",
        "stateid",
        "stateeducationid",
        "stateeducationalidentifier",
        "uic",
        "birthdate",
        "dateofbirth",
        "dob",
        "email",
        "emailaddress",
        "studentemail",
        "phone",
        "phonenumber",
        "ssn",
        "first_name",
        "last_name",
        "firstname",
        "lastname",
        "studentaddress",
        "fullname",
        "address",
        "studentrecords",
        "stateassignedstudentid",
        "studentstateid",
    }
)


def reject_student_fields(headers):
    for name in headers:
        key = re.sub(r"[^a-z0-9]", "", str(name).casefold())
        if key in _STUDENT_FIELDS or key.startswith(
            ("studentid", "studentname", "studentbirth", "studentemail")
        ):
            raise ValueError("Student-level fields are not accepted. Supply aggregate-only data.")


def reject_payload_student_fields(content, filename):
    """Inspect only headers before a received aggregate payload can be spooled/archived."""
    from io import BytesIO, StringIO
    import csv
    from pathlib import Path

    if Path(filename).suffix.lower() == ".csv":
        reject_student_fields(next(csv.reader(StringIO(content.decode("utf-8-sig"))), ()))
    elif Path(filename).suffix.lower() == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
        try:
            for sheet in workbook.worksheets:
                reject_student_fields(
                    next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
                )
        finally:
            workbook.close()
