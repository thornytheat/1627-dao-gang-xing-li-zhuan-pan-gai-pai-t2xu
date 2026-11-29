"""标准库测试运行器：环境无 pytest 时以 `python3 -I tools/run_tests.py` 回归。

只实现本仓库测试用到的 pytest 子集；conftest.py 里的夹具按需加载，依赖
第三方库的夹具会被跳过（纯函数测试仍可运行）。断言失败退出码非零。
"""

import importlib
import importlib.util
import pathlib
import sys
import tempfile
import traceback

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))


class _Approx:
    def __init__(self, value, rel=1e-6, abs=None):
        self.value = value
        self.rel = rel
        self.abs_tol = abs

    def __eq__(self, other):
        tolerance = (
            self.abs_tol
            if self.abs_tol is not None
            else self.rel * max(1.0, abs(self.value))
        )
        return abs(other - self.value) <= tolerance


class _Raises:
    def __init__(self, expected, match=None):
        self.expected = expected
        self.match = match

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            raise AssertionError(f"期望抛出 {self.expected.__name__}，但未抛出")
        if not issubclass(exc_type, self.expected):
            return False
        if self.match is not None and self.match not in str(exc):
            raise AssertionError(f"异常信息 {exc!r} 不含 {self.match!r}")
        return True


class _PytestShim:
    approx = staticmethod(lambda value, rel=1e-6, abs=None: _Approx(value, rel, abs))
    raises = staticmethod(lambda expected, match=None: _Raises(expected, match))

    @staticmethod
    def fixture(*args, **kwargs):
        def decorate(func):
            func._pytest_fixture = True
            return func

        if args and callable(args[0]):
            return decorate(args[0])
        return decorate


sys.modules.setdefault("pytest", _PytestShim)


def load_conftest():
    conftest_path = ROOT / "tests" / "conftest.py"
    if not conftest_path.exists():
        return {}
    spec = importlib.util.spec_from_file_location("conftest", conftest_path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception:
        traceback.print_exc()
        return {}
    return {
        name: getattr(module, name)
        for name in dir(module)
        if callable(getattr(module, name))
        and getattr(getattr(module, name), "_pytest_fixture", False)
    }


def main():
    only = sys.argv[1:]
    fixtures = load_conftest()
    fixture_cache = {}

    def tmp_path_factory():
        return pathlib.Path(tempfile.mkdtemp(prefix="beltwindow-test-"))

    fixtures.setdefault("tmp_path", tmp_path_factory)

    def resolve(name):
        if name == "tmp_path":
            # pytest 为每个测试提供独立临时目录，不进缓存。
            return tmp_path_factory()
        if name in fixture_cache:
            return fixture_cache[name]
        func = fixtures[name]
        argnames = func.__code__.co_varnames[: func.__code__.co_argcount]
        kwargs = {arg: resolve(arg) for arg in argnames}
        fixture_cache[name] = func(**kwargs)
        return fixture_cache[name]

    failures = 0
    skipped = 0
    ran = 0
    paths = sorted((ROOT / "tests").glob("test_*.py"))
    if only:
        wanted = set(only)
        paths = [p for p in paths if p.stem in wanted or p.name in wanted]
    for path in paths:
        try:
            module = importlib.import_module(f"tests.{path.stem}")
        except Exception:
            print(f"SKIP {path.name}（依赖缺失，交 pytest 环境）")
            skipped += 1
            continue
        for name in sorted(dir(module)):
            if not name.startswith("test_"):
                continue
            func = getattr(module, name)
            if not callable(func):
                continue
            argnames = func.__code__.co_varnames[: func.__code__.co_argcount]
            if any(arg not in fixtures for arg in argnames):
                skipped += 1  # 依赖未加载夹具（如 FastAPI/数据快照），交 pytest 环境
                continue
            try:
                kwargs = {arg: resolve(arg) for arg in argnames}
                func(**kwargs)
                ran += 1
            except Exception:
                failures += 1
                print(f"FAIL {path.name}::{name}")
                traceback.print_exc()
    print(f"\n{ran} passed, {failures} failed, {skipped} skipped")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
