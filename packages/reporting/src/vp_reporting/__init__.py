"""PDF/HTML reports with citations.

Architecture layer L6 (see docs/ARCHITECTURE.md §2.1)."""

from vp_reporting.html_report import Band, Citation, Range, Report, render_report

__all__ = ["Band", "Citation", "Range", "Report", "render_report"]
