"""Compatibility export for the shell-command classifier used by the read profiler."""
from .reads import classify_command, command_paths

__all__ = ("classify_command", "command_paths")
