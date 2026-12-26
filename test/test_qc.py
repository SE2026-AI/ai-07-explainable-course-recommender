"""tools/qc.py chọn đúng kiểm tra, bắt file ngoài phạm vi và khóa bí mật. Không cần database."""
from tools.qc import SECRET, checks_for, out_of_scope


def names(files):
    return [" ".join(command[1:]) for _, command in checks_for(files)]


def test_ngoai_pham_vi():
    files = ["src/web/src/App.tsx", "src/rules/status.py"]
    assert out_of_scope(files, ["src/web/*"]) == ["src/rules/status.py"]


def test_chon_kiem_tra_theo_file_da_doi():
    web = ["test", "run lint", "run check:api", "run build"]
    python = ["-m ruff check .", "-m pytest -q"]
    assert names(["src/web/src/App.tsx"]) == web
    assert names(["src/rules/status.py"]) == python
    assert names(["docs/api/openapi.json"]) == python + web
    assert names(["README.md", "docs/ui/web-1-api-client.md"]) == []


def test_bat_khoa_bi_mat():
    assert SECRET.search("+TOKEN=" + "ghp_" + "a" * 36)     # ghép chuỗi để QC không tự bắt file này
    assert not SECRET.search("+POSTGRES_PASSWORD=coursereco")
