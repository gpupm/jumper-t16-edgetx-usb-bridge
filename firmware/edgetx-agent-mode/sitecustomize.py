# Build-environment hook for the EdgeTX code generators on Windows.
# EdgeTX's generate_datacopy.py parses headers with libclang; on Linux it uses the
# system headers. Here we append a target and include paths (from the env var
# EDGETX_CLANG_EXTRA_ARGS, ';'-separated) so libclang uses the ARM toolchain headers.
import os

_extra = os.environ.get("EDGETX_CLANG_EXTRA_ARGS")
if _extra:
    try:
        import clang.cindex as _ci

        _orig_parse = _ci.Index.parse

        def _parse(self, path, args=None, *a, **kw):
            return _orig_parse(self, path, list(args or []) + [x for x in _extra.split(";") if x], *a, **kw)

        _ci.Index.parse = _parse
    except Exception:
        pass
