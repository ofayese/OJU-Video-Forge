import re
from pathlib import Path

p = Path(r"tests\test_inference_providers.py")
s = p.read_text(encoding="utf-8")

s = s.replace(
    'monkeypatch.setattr(adapters, "get_settings", llama_selected)',
    "patch_settings(monkeypatch, llama_selected())",
)
s = s.replace(
    'monkeypatch.setattr(adapters, "get_settings", settings_for)',
    "patch_settings(monkeypatch, settings_for())",
)

pattern = re.compile(
    r'monkeypatch\.setattr\(\s*adapters,\s*"get_settings",\s*'
    r"(llama_selected|settings_for)\(([^()]*)\)\s*\)",
    re.S,
)


def repl(m):
    fn, args = m.group(1), " ".join(m.group(2).split())
    return f"patch_settings(monkeypatch, {fn}({args}))"


s, n = pattern.subn(repl, s)
p.write_text(s, encoding="utf-8")
print("multiline replacements:", n)
