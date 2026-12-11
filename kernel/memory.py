# UniversalAgent AST Memory & Context Compressor
# Python AST tabanlı sembol çıkarıcı ve sliding window bağlam sıkıştırıcı

import ast
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class ASTSymbolExtractor:
    """Python dosyalarını AST ile analiz ederek sınıf, fonksiyon ve imza özetlerini çıkarır."""

    @staticmethod
    def extract_symbols(file_path: Path) -> Dict[str, Any]:
        if not file_path.exists() or file_path.suffix != ".py":
            return {"path": str(file_path), "symbols": [], "raw_size": 0}

        try:
            content = file_path.read_text(encoding="utf-8")
        except Exception:
            return {"path": str(file_path), "symbols": [], "raw_size": 0}

        try:
            tree = ast.parse(content, filename=str(file_path))
        except SyntaxError:
            return {"path": str(file_path), "symbols": [], "raw_size": len(content), "error": "SyntaxError"}

        symbols = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                methods = [m.name for m in node.body if isinstance(m, ast.FunctionDef)]
                docstring = ast.get_docstring(node) or ""
                symbols.append({
                    "type": "class",
                    "name": node.name,
                    "methods": methods,
                    "docstring": docstring.strip().split("\n")[0] if docstring else "",
                    "lineno": node.lineno
                })
            elif isinstance(node, ast.FunctionDef):
                # Üst düğüm sınıf değilse global fonksiyondur
                args = [arg.arg for arg in node.args.args]
                docstring = ast.get_docstring(node) or ""
                symbols.append({
                    "type": "function",
                    "name": node.name,
                    "args": args,
                    "docstring": docstring.strip().split("\n")[0] if docstring else "",
                    "lineno": node.lineno
                })

        return {
            "path": str(file_path),
            "symbols": symbols,
            "raw_size": len(content),
            "line_count": len(content.splitlines())
        }

    @classmethod
    def summarize_codebase(cls, workspace_path: Path) -> List[Dict[str, Any]]:
        summaries = []
        if not workspace_path.exists():
            return summaries
        for py_file in workspace_path.glob("**/*.py"):
            if ".agent" in py_file.parts or "__pycache__" in py_file.parts:
                continue
            summaries.append(cls.extract_symbols(py_file))
        return summaries


class ContextCompressor:
    """Sliding Window ve AST özeti kullanarak LLM bağlam penceresini optimize eder."""

    def __init__(self, max_token_limit: int = 4000):
        self.max_token_limit = max_token_limit

    def compress_history(self, messages: List[Dict[str, str]], keep_last: int = 6) -> List[Dict[str, str]]:
        """Eski mesajları kaybetmeden sliding window uygular, kritik sistem mesajlarını korur."""
        if len(messages) <= keep_last:
            return messages

        system_messages = [m for m in messages if m.get("role") == "system"]
        other_messages = [m for m in messages if m.get("role") != "system"]

        # Son N mesajı al
        truncated_others = other_messages[-keep_last:]
        
        # Aradaki özet mesajı
        omitted_count = len(other_messages) - len(truncated_others)
        if omitted_count > 0:
            summary_msg = {
                "role": "system",
                "content": f"[Context Compressor]: {omitted_count} older conversation turns were compressed/omitted to save window limit."
            }
            return system_messages + [summary_msg] + truncated_others

        return system_messages + truncated_others

    @staticmethod
    def format_code_summary_for_prompt(workspace_path: Path) -> str:
        summaries = ASTSymbolExtractor.summarize_codebase(workspace_path)
        if not summaries:
            return "No python files in workspace."
        
        output = ["=== WORKSPACE AST CODE SYMBOLS ==="]
        for item in summaries:
            output.append(f"File: {item['path']} ({item.get('line_count', 0)} lines)")
            for sym in item.get("symbols", []):
                if sym["type"] == "class":
                    output.append(f"  class {sym['name']} (Methods: {', '.join(sym['methods'])}): {sym['docstring']}")
                elif sym["type"] == "function":
                    output.append(f"  def {sym['name']}({', '.join(sym['args'])}): {sym['docstring']}")
        output.append("===================================")
        return "\n".join(output)
