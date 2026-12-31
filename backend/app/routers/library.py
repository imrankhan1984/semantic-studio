"""
================================================================================
FILE: backend/app/routers/library.py
================================================================================

SUMMARY
    GET /api/library/search: Home's search inside every ontology and project
    (library-search, U-14).

BASIC IDEA
    HTTP only. What is searched, and when it is read, is library_search.py's.
    A plain `def`, so it runs in the threadpool: a first search may read a few
    index files.

INPUTS / INPUT SOURCES
    - `q`, 2 to 200 characters.

EXPECTED OUTPUT
    - {"groups": [{ontologyId, name, project, doc, file, total, hits}],
       "pending": files still being read, "failed": names not read}.
================================================================================
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from ..library_search import MAX_QUERY, MIN_QUERY, library_search

router = APIRouter(prefix="/api/library", tags=["library"])


@router.get("/search")
def search_library(q: str = Query(min_length=MIN_QUERY, max_length=MAX_QUERY)) -> dict:
    return library_search.search(q)
