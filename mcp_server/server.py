"""HR & IT Helpdesk MCP server.

Exposes parameterised, read-mostly tools over PostgreSQL via FastMCP (SSE transport, port 8001).
No tool accepts raw SQL: every query is a fixed statement with bound parameters, and all
inputs are validated before they reach the database.
"""
from __future__ import annotations

import logging
import os
import re
import time
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import psycopg2
from psycopg2.extras import RealDictCursor
from mcp.server.fastmcp import FastMCP

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("helpdesk-mcp")

DB_CONFIG = {
    "host": os.getenv("POSTGRES_HOST", "postgres"),
    "port": int(os.getenv("POSTGRES_PORT", "5432")),
    "dbname": os.getenv("POSTGRES_DB", "helpdesk"),
    "user": os.getenv("POSTGRES_USER", "helpdesk"),
    "password": os.getenv("POSTGRES_PASSWORD", "helpdesk_pw"),
    "connect_timeout": 5,
}

EMPLOYEE_ID_RE = re.compile(r"^E\d{3}$")
CATEGORIES = {
    "it": "IT",
    "hr": "HR",
    "leave": "Leave",
    "expense": "Expense",
    "access": "Access",
    "hardware": "Hardware",
    "payroll": "Payroll",
    "other": "Other",
}
PRIORITIES = {"low", "medium", "high", "urgent"}

mcp = FastMCP(
    "helpdesk-db",
    host=os.getenv("MCP_HOST", "0.0.0.0"),
    port=int(os.getenv("MCP_PORT", "8001")),
)


# --------------------------------------------------------------------------- helpers
@contextmanager
def get_cursor(commit: bool = False):
    """Open a short-lived connection (with retries) and yield a dict cursor."""
    conn = None
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            conn = psycopg2.connect(**DB_CONFIG)
            break
        except psycopg2.OperationalError as exc:
            last_error = exc
            log.warning("DB connection attempt %d failed: %s", attempt + 1, exc)
            time.sleep(1.5)
    if conn is None:
        raise RuntimeError(f"Database unavailable: {last_error}")
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            yield cur
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _jsonable(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def _clean_id(employee_id: str) -> tuple[str | None, dict | None]:
    cleaned = (employee_id or "").strip().upper()
    if not EMPLOYEE_ID_RE.match(cleaned):
        return None, {"error": f"Invalid employee_id '{employee_id}'. Expected a format like E102."}
    return cleaned, None


def _employee_exists(cur, employee_id: str) -> bool:
    cur.execute("SELECT 1 FROM employees WHERE employee_id = %s", (employee_id,))
    return cur.fetchone() is not None


# --------------------------------------------------------------------------- tools
@mcp.tool()
def get_employee_leave_balance(employee_id: str) -> dict:
    """Get the remaining annual and sick leave days and carry-forward eligibility for ONE employee.

    Args:
        employee_id: Employee ID such as "E102".
    """
    emp_id, err = _clean_id(employee_id)
    if err:
        return err
    try:
        with get_cursor() as cur:
            cur.execute(
                """
                SELECT e.employee_id, e.name, l.annual_leave_left, l.sick_leave_left,
                       l.carry_forward_eligible
                FROM employees e
                JOIN leave_balances l ON l.employee_id = e.employee_id
                WHERE e.employee_id = %s
                """,
                (emp_id,),
            )
            row = cur.fetchone()
    except Exception as exc:
        log.exception("get_employee_leave_balance failed")
        return {"error": f"Database error: {exc}"}
    if not row:
        return {"error": f"No leave record found for employee {emp_id}."}
    return _jsonable(dict(row))


@mcp.tool()
def get_employee_assets(employee_id: str) -> dict:
    """List the IT assets (laptop, monitor, phone, headset...) issued to ONE employee.

    Args:
        employee_id: Employee ID such as "E101".
    """
    emp_id, err = _clean_id(employee_id)
    if err:
        return err
    try:
        with get_cursor() as cur:
            if not _employee_exists(cur, emp_id):
                return {"error": f"Employee {emp_id} not found."}
            cur.execute(
                """
                SELECT asset_id, device_type, model, serial_number, issued_date
                FROM it_assets
                WHERE employee_id = %s
                ORDER BY issued_date, asset_id
                """,
                (emp_id,),
            )
            rows = cur.fetchall()
    except Exception as exc:
        log.exception("get_employee_assets failed")
        return {"error": f"Database error: {exc}"}
    return _jsonable({"employee_id": emp_id, "assets": [dict(r) for r in rows]})


@mcp.tool()
def get_employee_profile(employee_id: str) -> dict:
    """Get the profile of ONE employee: name, department, role, email, phone, manager, join date.

    Args:
        employee_id: Employee ID such as "E102".
    """
    emp_id, err = _clean_id(employee_id)
    if err:
        return err
    try:
        with get_cursor() as cur:
            cur.execute(
                """
                SELECT e.employee_id, e.name, e.department, e.role, e.email, e.phone,
                       e.manager_id, m.name AS manager_name, e.join_date
                FROM employees e
                LEFT JOIN employees m ON m.employee_id = e.manager_id
                WHERE e.employee_id = %s
                """,
                (emp_id,),
            )
            row = cur.fetchone()
    except Exception as exc:
        log.exception("get_employee_profile failed")
        return {"error": f"Database error: {exc}"}
    if not row:
        return {"error": f"Employee {emp_id} not found."}
    return _jsonable(dict(row))


@mcp.tool()
def create_ticket(employee_id: str, category: str, summary: str, priority: str = "medium") -> dict:
    """Create a helpdesk ticket for an employee.

    Args:
        employee_id: Employee ID such as "E102".
        category: One of IT, HR, Leave, Expense, Access, Hardware, Payroll, Other.
        summary: Short description of the problem or request (5-500 characters).
        priority: One of low, medium, high, urgent. Defaults to medium.
    """
    emp_id, err = _clean_id(employee_id)
    if err:
        return err
    canonical_category = CATEGORIES.get((category or "").strip().lower())
    if not canonical_category:
        return {"error": f"Invalid category '{category}'. Allowed: {', '.join(CATEGORIES.values())}."}
    clean_summary = re.sub(r"\s+", " ", (summary or "")).strip()
    if not 5 <= len(clean_summary) <= 500:
        return {"error": "Summary must be between 5 and 500 characters."}
    clean_priority = (priority or "medium").strip().lower()
    if clean_priority not in PRIORITIES:
        return {"error": f"Invalid priority '{priority}'. Allowed: {', '.join(sorted(PRIORITIES))}."}

    try:
        with get_cursor(commit=True) as cur:
            if not _employee_exists(cur, emp_id):
                return {"error": f"Employee {emp_id} not found."}
            cur.execute(
                """
                INSERT INTO tickets (employee_id, category, summary, priority)
                VALUES (%s, %s, %s, %s)
                RETURNING ticket_id, status, created_at
                """,
                (emp_id, canonical_category, clean_summary, clean_priority),
            )
            row = cur.fetchone()
    except Exception as exc:
        log.exception("create_ticket failed")
        return {"error": f"Database error: {exc}"}
    return _jsonable(
        {
            "ticket_id": f"TKT-{row['ticket_id']:04d}",
            "employee_id": emp_id,
            "category": canonical_category,
            "summary": clean_summary,
            "priority": clean_priority,
            "status": row["status"],
            "created_at": row["created_at"],
        }
    )


if __name__ == "__main__":
    log.info("Starting helpdesk MCP server (SSE) on %s:%s", mcp.settings.host, mcp.settings.port)
    mcp.run(transport="sse")
