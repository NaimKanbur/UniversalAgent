# Uçtan Uca Faz 4 Test Betiği (test_faz4.py)
# .env, git/secret koruması, Gemini Yönetici -> Groq İşçi hiyerarşisi, token kota ve PROGRESS_SUMMARY.md özetini test eder.

import os
import shutil
import unittest
from pathlib import Path

from kernel.router import ModelRouter, quota_tracker, load_env, ComplexityRouter
from kernel.policy import PolicyEngine
from kernel.contract import TaskContract
from kernel.orchestrator import Orchestrator


class TestFaz4AdvancedUpgrade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = Path("workspace").resolve()
        cls.workspace.mkdir(parents=True, exist_ok=True)
        cls.policy = PolicyEngine(cls.workspace)
        cls.router = ModelRouter()

    def test_01_env_and_security_firewall(self):
        print("\n[FAZ4 TEST 1] .env kurulumu, git-ignore ve Policy güvenlik duvarı testi...")
        
        # 1. .env dosyası .env.example'dan otomatik oluşmuş olmalı
        env_file = Path(".env")
        ex_file = Path(".env.example")
        if ex_file.exists():
            self.assertTrue(env_file.exists(), ".env dosyası mevcut olmalıdır.")

        # 2. git check-ignore .env kontrolü
        res = shutil.which("git")
        if res:
            import subprocess
            check = subprocess.run(["git", "check-ignore", ".env"], capture_output=True, text=True)
            self.assertEqual(check.returncode, 0, ".env dosyası git tarafından yoksayılmalıdır (ignored).")

        # 3. PolicyEngine üzerinden .env veya hassas dosyalarda may_modify = False olmalı
        allowed, reason = self.policy.may_modify(self.workspace.parent / ".env")
        self.assertFalse(allowed)
        self.assertTrue("Ajan Güvenlik Duvarı" in reason or "dışındadır" in reason)
        print("[FAZ4 TEST 1] Başarılı!")

    def test_02_hierarchy_router_and_quota(self):
        print("\n[FAZ4 TEST 2] Gemini Yönetici -> Groq İşçi hiyerarşisi ve Token Kota yöneticisi testi...")
        
        initial_tokens = quota_tracker.total_tokens_used

        # Yönetici (reasoning) çağrısı -> Gemini / Manager
        plan_resp = self.router.call_model("reasoning", "Plan a distributed database system architecture.")
        self.assertIsInstance(plan_resp, str)

        # İşçi (code) çağrısı -> Groq / Worker
        code_resp = self.router.call_model("code", "Write a python function for binary search.")
        self.assertIsInstance(code_resp, str)

        # Token kotalarının arttığını doğrula
        self.assertGreater(quota_tracker.total_tokens_used, initial_tokens)
        self.assertTrue(quota_tracker.check_quota())
        print("[FAZ4 TEST 2] Başarılı!")

    def test_03_progress_summary_generation(self):
        print("\n[FAZ4 TEST 3] PROGRESS_SUMMARY.md canlı özet raporu testi...")
        
        test_test = self.workspace / "test_summary_dummy.py"
        test_test.write_text(
            "import unittest\n"
            "class TestDummy(unittest.TestCase):\n"
            "    def test_pass(self):\n"
            "        self.assertEqual(10, 10)\n",
            encoding="utf-8"
        )

        contract_data = {
            "task_id": "task_faz4_01",
            "goal": "Test progress summary and hierarchy orchestration",
            "may_modify": ["workspace/dummy.py"],
            "acceptance_criteria": {
                "tests": [str(test_test)]
            },
            "constraints": {
                "max_steps": 2
            }
        }

        contract = TaskContract(contract_data)
        orchestrator = Orchestrator(self.workspace)
        success, msg = orchestrator.execute_task(contract)
        self.assertTrue(success, msg)

        # PROGRESS_SUMMARY.md dosyasının oluştuğunu ve içeriğini doğrula (Kök dizinde veya workspace içinde aranabilir)
        summary_file = Path("PROGRESS_SUMMARY.md")
        if not summary_file.exists():
            summary_file = self.workspace / "PROGRESS_SUMMARY.md"
        self.assertTrue(summary_file.exists(), "PROGRESS_SUMMARY.md dosyası oluşturulmalıdır.")
        summary_content = summary_file.read_text(encoding="utf-8")
        self.assertIn("UniversalAgent", summary_content)
        self.assertIn("Genel Proje Durumu", summary_content)
        self.assertIn("task_faz4_01", summary_content)
        print("[FAZ4 TEST 3] Başarılı!")



if __name__ == "__main__":
    unittest.main()
