"""JavaScript & TypeScript module-path and import specifier resolver."""

import json
from pathlib import PurePosixPath
from typing import Iterable, Optional

JS_TS_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")


class JsModulePathResolver:
    """Resolves relative and tsconfig-aliased JS/TS imports to repository file paths."""

    def __init__(
        self,
        js_ts_rel_paths: Iterable[str],
        tsconfig_bytes: Optional[bytes] = None,
    ) -> None:
        self.rel_paths: list[str] = sorted(set(js_ts_rel_paths))
        self.rel_path_set: set[str] = set(self.rel_paths)
        self.path_to_module: dict[str, str] = {
            rp: self.rel_path_to_module(rp) for rp in self.rel_paths
        }
        self.module_to_path: dict[str, str] = {}
        for rp, mod in self.path_to_module.items():
            self.module_to_path.setdefault(mod, rp)
        self.alias_prefixes = self._parse_tsconfig_paths(tsconfig_bytes)

    @staticmethod
    def _parse_tsconfig_paths(tsconfig_bytes: Optional[bytes]) -> list[tuple[str, str]]:
        if not tsconfig_bytes:
            return []
        try:
            text = tsconfig_bytes.decode("utf-8", errors="replace")
            # Strip simple single-line // comments if present in tsconfig.json
            cleaned = "\n".join(
                line for line in text.splitlines() if not line.lstrip().startswith("//")
            )
            data = json.loads(cleaned)
            compiler_opts = data.get("compilerOptions", {})
            base_url = str(compiler_opts.get("baseUrl", ".")).strip("./")
            paths_map = compiler_opts.get("paths", {}) or {}
            aliases: list[tuple[str, str]] = []
            for pattern, targets in paths_map.items():
                if not targets:
                    continue
                prefix = pattern[:-1] if pattern.endswith("*") else pattern
                target = str(targets[0])
                target_prefix = target[:-1] if target.endswith("*") else target
                target_prefix = target_prefix.lstrip(".").strip("/")
                if base_url and base_url != ".":
                    target_prefix = f"{base_url}/{target_prefix}".strip("/")
                aliases.append((prefix, target_prefix))
            return sorted(aliases, key=lambda item: len(item[0]), reverse=True)
        except Exception:
            return []

    @staticmethod
    def rel_path_to_module(rel_path: str) -> str:
        """Convert e.g. `src/components/Navbar.tsx` -> `src/components/Navbar`."""
        p = PurePosixPath(rel_path)
        stem = p.stem
        if stem == "index" and p.parent != PurePosixPath("."):
            return p.parent.as_posix()
        parent = "" if p.parent == PurePosixPath(".") else f"{p.parent.as_posix()}/"
        return f"{parent}{stem}"

    def resolve_specifier(self, current_rel_path: str, specifier: str) -> Optional[str]:
        """Resolve an import/require specifier to an internal `rel_path` if present."""
        spec = specifier.strip()
        if not spec:
            return None

        candidate_bases: list[str] = []
        if spec.startswith("./") or spec.startswith("../") or spec == ".":
            cur_dir = PurePosixPath(current_rel_path).parent
            joined = PurePosixPath(cur_dir, spec).as_posix()
            # Normalize .. and . segments in posix path
            parts: list[str] = []
            for seg in joined.split("/"):
                if seg in {"", "."}:
                    continue
                if seg == "..":
                    if parts:
                        parts.pop()
                else:
                    parts.append(seg)
            candidate_bases.append("/".join(parts))
        else:
            for alias_prefix, target_prefix in self.alias_prefixes:
                if spec.startswith(alias_prefix):
                    rest = spec[len(alias_prefix) :].lstrip("/")
                    candidate_bases.append(
                        f"{target_prefix}/{rest}".strip("/") if target_prefix else rest
                    )
                    break

        for base in candidate_bases:
            if base in self.rel_path_set:
                return base
            for ext in JS_TS_EXTENSIONS:
                if f"{base}{ext}" in self.rel_path_set:
                    return f"{base}{ext}"
            for ext in JS_TS_EXTENSIONS:
                idx_candidate = f"{base}/index{ext}" if base else f"index{ext}"
                if idx_candidate in self.rel_path_set:
                    return idx_candidate
        return None
