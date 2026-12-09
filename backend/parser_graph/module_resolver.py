"""Python module-path and relative-import resolver anchored to repo package roots."""

from pathlib import PurePosixPath
from typing import Iterable, Optional


class ModulePathResolver:
    """Maps repository file paths to dotted Python module names and resolves relative imports."""

    def __init__(self, python_rel_paths: Iterable[str]) -> None:
        self.rel_paths: list[str] = sorted(set(python_rel_paths))
        self.source_roots: list[str] = self._detect_source_roots(self.rel_paths)
        self.path_to_module: dict[str, str] = {}
        self.module_to_path: dict[str, str] = {}
        self.package_modules: set[str] = set()

        for rel_path in self.rel_paths:
            mod_name = self.rel_path_to_module(rel_path)
            self.path_to_module[rel_path] = mod_name
            self.module_to_path[mod_name] = rel_path
            if PurePosixPath(rel_path).name == "__init__.py":
                self.package_modules.add(mod_name)

    @staticmethod
    def _detect_source_roots(rel_paths: list[str]) -> list[str]:
        """Detect `src/` style package roots while always keeping repo root `""`."""
        roots: set[str] = {""}
        for rp in rel_paths:
            parts = PurePosixPath(rp).parts
            if len(parts) >= 3 and parts[0] in {"src", "lib", "backend"} and parts[2] == "__init__.py":
                roots.add(parts[0])
        return sorted(roots, key=len, reverse=True)

    def rel_path_to_module(self, rel_path: str) -> str:
        """Convert e.g. `src/pkg/core/security.py` -> `pkg.core.security`."""
        trimmed = rel_path
        for root in self.source_roots:
            if root and rel_path.startswith(f"{root}/"):
                trimmed = rel_path[len(root) + 1 :]
                break

        p = PurePosixPath(trimmed)
        parts = list(p.parts)
        if not parts:
            return ""
        if parts[-1] == "__init__.py":
            parts = parts[:-1]
        else:
            parts[-1] = p.stem
        return ".".join(parts)

    def resolve_import_module(
        self,
        current_rel_path: str,
        current_module: str,
        module: Optional[str],
        is_relative: bool,
        level: int,
    ) -> Optional[str]:
        """Resolve an import statement's module target, handling relative dots & `__init__.py`."""
        if not is_relative or level == 0:
            return module

        is_pkg_init = PurePosixPath(current_rel_path).name == "__init__.py"
        if is_pkg_init:
            pkg_parts = current_module.split(".") if current_module else []
            up_steps = max(0, level - 1)
        else:
            pkg_parts = current_module.split(".")[:-1] if current_module else []
            up_steps = max(0, level - 1)

        if up_steps > len(pkg_parts):
            return module

        base_parts = pkg_parts[: len(pkg_parts) - up_steps] if up_steps else pkg_parts
        if module:
            base_parts.extend(module.split("."))
        return ".".join(p for p in base_parts if p) or None

    def is_internal_module(self, module_name: Optional[str]) -> bool:
        """Return True if `module_name` corresponds to a repository Python file or package."""
        if not module_name:
            return False
        if module_name in self.module_to_path or module_name in self.package_modules:
            return True
        prefix = f"{module_name}."
        return any(m.startswith(prefix) for m in self.module_to_path)
