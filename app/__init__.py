"""
PNOS Connector Framework

Enterprise connector integration framework for AI Operating System.
"""

__version__ = "1.0.0"
__author__ = "PNOS Team"

from app.config import Settings, get_settings

__all__ = ["Settings", "get_settings", "__version__"]