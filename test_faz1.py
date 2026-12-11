# Uçtan Uca Faz 1 Test Betiği (test_faz1.py)
# Tüm güvenlik duvarı kurallarını, journal, policy ve patcher bileşenlerini test eder.

import shutil
import unittest
from pathlib import Path

from kernel.journal import Journal
from kernel.policy import PolicyEngine
from kernel.patcher import Patcher


class TestFaz1SecurityAndCore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = Path("workspace").resolve()
        # Test workspace'ini temizle ve yeniden oluştur (Windows file handle lock önlemi için ignore_errors)
        if cls.workspace.exists():
            for item in cls.workspace.iterdir():
                if item.name != ".agent":
                    if item.is_dir():
                        shutil.rmtree(item, ignore_errors=True)
                    else:
                        try:
                            item.unlink()
                        except Exception:
                            pass
        else:
            cls.workspace.mkdir(parents=True, exist_ok=True)

        cls.journal = Journal(cls.workspace)
        cls.policy = PolicyEngine(cls.workspace, max_lines_allowed=10)
        cls.patcher = Patcher(cls.policy)

    def setUp(self):
        # Her test öncesi locks temizliği
        self.policy.save_locks({})

    def test_01_journal_logging_and_git(self):
        print("\n[TEST 1] Journal ve Git Commmit / Rollback testi çalışıyor...")
        
        # Örnek bir dosya oluşturalım
        test_file = self.workspace / "sample.py"
        test_file.write_text("print('Hello UniversalAgent')\n", encoding="utf-8")
        
        # Journal log testi
        event = self.journal.log_event("test_event", {"detail": "faz1 test"})
        self.assertEqual(event["type"], "test_event")
        self.assertTrue(self.journal.log_file.exists())

        # Git commit testi
        commit_hash = self.journal.git_commit("Initial commit for sample.py")
        self.assertIsNotNone(commit_hash)

        # Dosyayı değiştirelim
        test_file.write_text("print('Modified content')\n", encoding="utf-8")
        diff_output = self.journal.get_diff()
        self.assertIn("Modified content", diff_output)

        # Rollback testi
        success = self.journal.git_rollback(commit_hash)
        self.assertTrue(success)
        self.assertEqual(test_file.read_text(encoding="utf-8"), "print('Hello UniversalAgent')\n")
        print("[TEST 1] Başarılı!")


    def test_02_policy_may_modify_and_locks(self):
        print("\n[TEST 2] Policy kilit (@LOCKED) ve kapsam denetimi testi çalışıyor...")
        
        protected_file = self.workspace / "core_config.py"
        protected_file.write_text("# @LOCKED\nDEBUG = True\n", encoding="utf-8")

        # 1. @LOCKED etiketli dosya değiştirilememeli
        allowed, reason = self.policy.may_modify(protected_file)
        self.assertFalse(allowed)
        self.assertIn("@LOCKED", reason)

        # 2. locks.json ile kilitlenen dosya değiştirilememeli
        normal_file = self.workspace / "utils.py"
        normal_file.write_text("def add(a, b): return a + b\n", encoding="utf-8")
        
        allowed, _ = self.policy.may_modify(normal_file)
        self.assertTrue(allowed)

        # Dosyayı kilitle
        self.policy.lock_file("utils.py")
        allowed, reason = self.policy.may_modify(normal_file)
        self.assertFalse(allowed)
        self.assertIn("locks.json", reason)

        # Kilidi kaldır
        self.policy.unlock_file("utils.py")
        allowed, _ = self.policy.may_modify(normal_file)
        self.assertTrue(allowed)
        print("[TEST 2] Başarılı!")

    def test_03_policy_line_limit(self):
        print("\n[TEST 3] Satır sınırı denetçisi testi çalışıyor...")
        
        limit_file = self.workspace / "long_file.py"
        # max_lines_allowed = 10 olarak ayarlanmıştı
        long_content = "\n".join([f"line {i}" for i in range(15)]) + "\n"
        
        ok, reason = self.policy.check_line_limit(limit_file, long_content)
        self.assertFalse(ok)
        self.assertIn("Satır Sınırı İhlali", reason)

        short_content = "print('short')\n"
        ok, _ = self.policy.check_line_limit(limit_file, short_content)
        self.assertTrue(ok)
        print("[TEST 3] Başarılı!")

    def test_04_patcher_exact_match_and_syntax(self):
        print("\n[TEST 4] Patcher (Search/Replace, Syntax ve Line Limit) testi çalışıyor...")
        
        target = self.workspace / "calc.py"
        initial_code = "def multiply(a, b):\n    return a * b\n"
        target.write_text(initial_code, encoding="utf-8")

        # 1. Başarılı yama testi
        search = "return a * b"
        replace = "result = a * b\n    return result"
        success, msg = self.patcher.apply_patch(target, search, replace)
        self.assertTrue(success, msg)
        self.assertIn("result = a * b", target.read_text(encoding="utf-8"))

        # 2. Hatalı exact-match testi (Eşleşmeyen search bloğu)
        success, msg = self.patcher.apply_patch(target, "non_existent_code", "pass")
        self.assertFalse(success)
        self.assertIn("Exact-match", msg)

        # 3. Python SyntaxError (Syntax) kontrolü testi
        bad_syntax_replace = "def invalid_syntax(a, b\n    return a"
        success, msg = self.patcher.apply_patch(target, "def multiply(a, b):", bad_syntax_replace)
        self.assertFalse(success)
        self.assertIn("SyntaxError", msg)

        print("[TEST 4] Başarılı!")


if __name__ == "__main__":
    unittest.main()
