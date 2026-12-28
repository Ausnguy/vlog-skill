"""vlogkit: turn a folder of trip footage into a finished vlog. See references/editing.md."""
from .core import Project
from .edit import Edit

__all__ = ["Project", "Edit"]
