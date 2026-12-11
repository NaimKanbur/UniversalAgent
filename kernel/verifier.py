# UniversalAgent Kernel Verifier
# Gate protokolü, sahte test yakalayıcı (Anti-Cheat) ve güvenilir test runner

import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List, Tuple
from .policy import PolicyEngine


class Verifier:
    def __init__(self, workspace_dir: Path, policy_engine: PolicyEngine):
        self.workspace_dir = Path(workspace_dir).resolve()
        self.policy = policy_engine

    def verify_tests_integrity(self, test_file_paths: List[str]) -> Tuple[bool, str]:
        """
        Gate Protokolü & Anti-Cheat:
        Test dosyalarının içeriklerini AST ile tarayarak sahte/bypass testleri yakalar.
        """
        for test_rel in test_file_paths:
            # Absolute or relative to workspace
            test_path = Path(test_rel)
            if not test_path.is_absolute():
                test_path = (self.workspace_dir / test_rel).resolve()

            if not test_path.exists():
                return False, f"Verifikasyon Hatası: Test dosyası bulunamadı: {test_rel}"

            try:
                code_content = test_path.read_text(encoding="utf-8")
            except Exception as e:
                return False, f"Test dosyası okunamadı ({test_rel}): {str(e)}"

            ok, reason = self.policy.verify_anti_cheat_ast(test_path, code_content)
            if not ok:
                return False, f"Gate Protokolü Reddi ({test_rel}): {reason}"

        return True, "Tüm test dosyaları anti-cheat ve bütünlük kontrolünden geçti."

    def run_tests(self, test_file_paths: List[str]) -> Tuple[bool, str]:
        """
        Güvenilir test runner: Belirtilen test dosyalarını güvenli subprocess ortamında çalıştırır.
        """
        ok, msg = self.verify_tests_integrity(test_file_paths)
        if not ok:
            return False, f"Test Çalıştırılamadı (Bütünlük İhlali): {msg}"

        for test_rel in test_file_paths:
            test_path = Path(test_rel)
            if not test_path.is_absolute():
                test_path = (self.workspace_dir / test_rel).resolve()

            try:
                cmd = [sys.executable, "-m", "unittest", str(test_path)]
                result = subprocess.run(
                    cmd,
                    cwd=str(self.workspace_dir),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=30
                )

                if result.returncode != 0:
                    output = result.stdout + "\n" + result.stderr
                    return False, f"Test Başarısız ({test_rel}):\n{output}"
            except subprocess.TimeoutExpired:
                return False, f"Test Zaman Aşımı (Timeout): {test_rel}"
            except Exception as e:
                return False, f"Test Çalıştırma İstisnası ({test_rel}): {str(e)}"

        return True, "Tüm testler başarıyla geçti."

