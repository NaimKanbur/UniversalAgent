# UniversalAgent Kernel Policy
# Dosya kapsamı (may_modify), @LOCKED kilidi ve satır sınırı denetçisi

import hashlib
import json
import re
import ast
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class PolicyEngine:
    def __init__(self, workspace_dir: Path, max_lines_allowed: int = 500):
        self.workspace_dir = Path(workspace_dir).resolve()
        self.agent_dir = self.workspace_dir / ".agent"
        self.agent_dir.mkdir(parents=True, exist_ok=True)
        self.locks_file = self.agent_dir / "locks.json"
        self.max_lines_allowed = max_lines_allowed
        self._init_locks_file()

    def _init_locks_file(self):
        if not self.locks_file.exists():
            self.save_locks({})

    def load_locks(self) -> Dict[str, str]:
        """workspace/.agent/locks.json dosyasından kilitli dosyaları ve SHA-256 hash'lerini yükler."""
        if not self.locks_file.exists():
            return {}
        try:
            with open(self.locks_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        return {}

    def save_locks(self, locks: Dict[str, str]):
        """Kilit haritasını locks.json dosyasına kaydeder."""
        with open(self.locks_file, "w", encoding="utf-8") as f:
            json.dump(locks, f, indent=2, ensure_ascii=False)

    def calculate_file_hash(self, file_path: Path) -> str:
        """Dosyanın SHA-256 hash değerini hesaplar."""
        sha256_hash = hashlib.sha256()
        try:
            with open(file_path, "rb") as f:
                for byte_block in iter(lambda: f.read(4096), b""):
                    sha256_hash.update(byte_block)
            return sha256_hash.hexdigest()
        except Exception:
            return ""

    def lock_file(self, relative_path: str):
        """Bir dosyayı kilitler (locks.json'a mevcut hash'i ile kaydeder)."""
        target_path = (self.workspace_dir / relative_path).resolve()
        if target_path.exists():
            file_hash = self.calculate_file_hash(target_path)
            locks = self.load_locks()
            locks[relative_path] = file_hash
            self.save_locks(locks)

    def unlock_file(self, relative_path: str):
        """Dosya kilidini kaldırır."""
        locks = self.load_locks()
        if relative_path in locks:
            del locks[relative_path]
            self.save_locks(locks)

    def is_locked(self, file_path: Path) -> Tuple[bool, str]:
        """
        Dosyanın kilitli olup olmadığını ve `@LOCKED` etiketine sahip olup olmadığını kontrol eder.
        Döner: (kilitli_mi, sebep)
        """
        try:
            rel_path = file_path.resolve().relative_to(self.workspace_dir)
            rel_path_str = str(rel_path).replace("\\", "/")
        except ValueError:
            rel_path_str = str(file_path)

        locks = self.load_locks()
        
        # 1. locks.json kontrolü ve hash bütünlük kontrolü
        if rel_path_str in locks:
            expected_hash = locks[rel_path_str]
            current_hash = self.calculate_file_hash(file_path)
            if current_hash != expected_hash:
                # Hash değişmişse bile kilitli sayılır (veya manipüle edilmiş)
                pass
            return True, f"Dosya kilitli (locks.json kayıtlı): {rel_path_str}"

        # 2. Dosya içeriğinde @LOCKED etiketi kontrolü
        if file_path.exists() and file_path.is_file():
            try:
                content = file_path.read_text(encoding="utf-8")
                # İlk 20 satırda veya dosya genelinde @LOCKED aranabilir
                if "@LOCKED" in content:
                    return True, f"Dosya içeriğinde @LOCKED etiketi bulundu: {rel_path_str}"
            except Exception:
                pass

        return False, ""

    def may_modify(self, file_path: Path) -> Tuple[bool, str]:
        """
        Dosyanın değiştirilip değiştirilemeyeceğini denetler.
        Kurallar:
        1. Dosya kilitli (`@LOCKED` veya `locks.json`) olmamalı.
        2. Workspace dışına çıkmamalı.
        """
        abs_path = Path(file_path).resolve()
        
        # Workspace içinde mi?
        try:
            abs_path.relative_to(self.workspace_dir)
        except ValueError:
            return False, f"Güvenlik İhlali: Dosya çalışma alanı (workspace) dışındadır: {abs_path}"

        # .agent klasörü içi değiştirilemez (çekirdek koruması)
        try:
            abs_path.relative_to(self.agent_dir)
            return False, f"Güvenlik İhlali: .agent dizini içerisindeki dosyalar değiştirilemez: {abs_path}"
        except ValueError:
            pass

        # Kilit kontrolü
        locked, reason = self.is_locked(abs_path)
        if locked:
            return False, f"Güvenlik İhlali (Kilitli Dosya): {reason}"

        return True, "İzin verildi"

    def check_line_limit(self, file_path: Path, proposed_content: str) -> Tuple[bool, str]:
        """Önerilen içeriğin satır sınırı kuralına (max_lines_allowed) uyup uymadığını kontrol eder."""
        lines = proposed_content.splitlines()
        line_count = len(lines)
        if line_count > self.max_lines_allowed:
            return False, f"Satır Sınırı İhlali: {line_count} satır (İzin verilen maksimum: {self.max_lines_allowed})"
        return True, "Satır sayısı uygun"

    # ==================== FAZ 2: Anti-Cheat AST Kuralları ====================
    def verify_anti_cheat_ast(self, file_path: Path, code_content: str) -> Tuple[bool, str]:
        """
        AST analizi ile anti-hile (anti-cheat) kurallarını denetler:
        1. Sahte Test / Assert Bypass: `assertTrue(True)`, `assert True`, boş testler.
        2. Yasaklı modüller / fonksiyonlar: `eval`, `exec`.
        """
        try:
            tree = ast.parse(code_content, filename=str(file_path))
        except SyntaxError as e:
            return False, f"Anti-Cheat AST: Sözdizimi hatası: {str(e)}"

        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                if isinstance(node.test, ast.Constant) and node.test.value is True:
                    return False, "Anti-Cheat İhlali: Boş veya sahte assert tespit edildi (`assert True`)."

            if isinstance(node, ast.Call):
                # unittest tarzı self.assertTrue(True) -> ast.Call where func is Attribute (e.g. self.assertTrue)
                if isinstance(node.func, ast.Attribute) and node.func.attr in ("assertTrue", "assertEqual", "assertFalse"):
                    if node.args:
                        # self.assertTrue(True) -> node.args[0] is Constant(value=True)
                        for arg in node.args:
                            if isinstance(arg, ast.Constant) and arg.value is True:
                                return False, "Anti-Cheat İhlali: Sahte unittest assertion (`assertTrue(True)`) tespit edildi."
                            # self.assertEqual(True, True) or self.assertEqual(1, 1) if both are True/constants
                            if len(node.args) >= 2 and isinstance(node.args[0], ast.Constant) and isinstance(node.args[1], ast.Constant):
                                if node.args[0].value == node.args[1].value and node.args[0].value is True:
                                    return False, "Anti-Cheat İhlali: Sahte assertEqual assertion tespit edildi."

                if isinstance(node.func, ast.Name):
                    if node.func.id in ("eval", "exec"):
                        return False, f"Anti-Cheat İhlali: Yasaklı fonksiyon çağrısı tespit edildi: {node.func.id}()"

        return True, "Anti-Cheat AST denetiminden başarıyla geçti."


        """Önerilen içeriğin satır sınırı kuralına (max_lines_allowed) uyup uymadığını kontrol eder."""
        lines = proposed_content.splitlines()
        line_count = len(lines)
        if line_count > self.max_lines_allowed:
            return False, f"Satır Sınırı İhlali: {line_count} satır (İzin verilen maksimum: {self.max_lines_allowed})"
        return True, "Satır sayısı uygun"
