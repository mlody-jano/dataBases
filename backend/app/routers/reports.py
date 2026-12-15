"""Raporty: T9 (zapełnienie magazynu), T10 (statystyki wypożyczeń). Role według WNF.12."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.db import get_conn, run
from app.errors import responses
from app.security import REPORT_ROLES, require_role

router = APIRouter(prefix="/reports", tags=["Raporty"])


@router.get("/storage", summary="T9. Raport zapełnienia magazynów", responses=responses(401, 403))
def storage_report(user: dict = Depends(require_role(*REPORT_ROLES)), conn=Depends(get_conn)):
    """T9 (WB.17): zapytanie rekurencyjne po drzewie storage_locations, liczba pudeł,
    pełnych pudeł i dokumentów w każdym magazynie."""
    return run(conn, "t9_storage_report").fetchall()


@router.get("/loans", summary="T10. Statystyki wypożyczeń według wydziałów", responses=responses(401, 403, 422))
def loan_stats(year: Annotated[int, Query(ge=2000, le=2100, description="Domyślnie bieżący rok")] = None,
               min_loans: Annotated[int, Query(ge=1)] = 1,
               user: dict = Depends(require_role(*REPORT_ROLES)), conn=Depends(get_conn)):
    """T10 (WB.19): GROUP BY wydział, HAVING min_loans."""
    return run(conn, "t10_loan_stats", year=year or date.today().year, min_loans=min_loans).fetchall()
