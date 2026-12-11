# Uçtan Uca Faz 2 Test Betiği (test_faz2.py)
# Sözleşme, Anti-Hile Verifier, Router, Dead-Loop Kırıcı ve Orchestrator bileşenlerini test eder.

import shutil
import unittest
from pathlib import Path

from kernel.contract import TaskContract, ContractValidator, TaskState
from kernel.policy import PolicyEngine
from kernel.verifier import Verifier
from kernel.router import ModelRouter
from kernel.orchestrator import Orchestrator, DeadLoopBreaker


class TestFaz2Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = Path("workspace").resolve()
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

        cls.policy = PolicyEngine(cls.workspace)
        cls.verifier = Verifier(cls.workspace, cls.policy)
        cls.router = ModelRouter()

    def test_01_contract_validation(self):
        print("\n[FAZ2 TEST 1] Task Contract ve Şema Doğrulama testi çalışıyor...")
        
        valid_data = {
            "task_id": "task_001",
            "goal": "Implement calculator add function",
            "may_modify": ["workspace/calc.py"],
            "acceptance_criteria": {
                "tests": ["workspace/test_calc.py"]
            }
        }
        
        validator = ContractValidator()
        ok, msg = validator.validate(valid_data)
        self.assertTrue(ok, msg)

        contract = TaskContract(valid_data)
        self.assertEqual(contract.task_id, "task_001")
        self.assertEqual(contract.state, TaskState.PENDING)
        
        contract.transition_to(TaskState.PLANNING, reason="Test planning")
        self.assertEqual(contract.state, TaskState.PLANNING)
        print("[FAZ2 TEST 1] Başarılı!")

    def test_02_anti_cheat_verifier(self):
        print("\n[FAZ2 TEST 2] Anti-Cheat Verifier ve Sahte Test Yakalayıcı testi çalışıyor...")
        
        # 1. Normal (geçerli) test dosyası
        valid_test = self.workspace / "test_valid.py"
        valid_test.write_text(
            "import unittest\n"
            "class TestCalc(unittest.TestCase):\n"
            "    def test_add(self):\n"
            "        self.assertEqual(1 + 1, 2)\n",
            encoding="utf-8"
        )

        ok, msg = self.verifier.verify_tests_integrity([str(valid_test)])
        self.assertTrue(ok, msg)

        # 2. Sahte test dosyası (Anti-cheat ihlali: assert True)
        cheat_test = self.workspace / "test_cheat.py"
        cheat_test.write_text(
            "import unittest\n"
            "class TestCheat(unittest.TestCase):\n"
            "    def test_fake(self):\n"
            "        self.assertTrue(True)\n",
            encoding="utf-8"
        )

        ok, msg = self.verifier.verify_tests_integrity([str(cheat_test)])
        self.assertFalse(ok)
        self.assertIn("Anti-Cheat İhlali", msg)
        print("[FAZ2 TEST 2] Başarılı!")


    def test_03_model_router(self):
        print("\n[FAZ2 TEST 3] Yetenek Bazlı Model Router testi çalışıyor...")
        
        model_reasoning = self.router.get_model_for_capability("reasoning")
        self.assertIn("reasoning", model_reasoning["capabilities"])

        model_code = self.router.get_model_for_capability("code")
        self.assertIn("code", model_code["capabilities"])

        resp = self.router.call_model("code", "Write a python function")
        self.assertIn("Simulated", resp)
        print("[FAZ2 TEST 3] Başarılı!")

    def test_04_dead_loop_breaker(self):
        print("\n[FAZ2 TEST 4] Dead-Loop Kırıcı testi çalışıyor...")
        
        breaker = DeadLoopBreaker(max_repeats=3)
        err = "AssertionError: 1 != 2"
        
        is_loop, _ = breaker.record_and_check(err)
        self.assertFalse(is_loop)

        is_loop, _ = breaker.record_and_check(err)
        self.assertFalse(is_loop)

        is_loop, msg = breaker.record_and_check(err)
        self.assertTrue(is_loop)
        self.assertIn("Dead-Loop Kırıcı Tetiklendi", msg)
        print("[FAZ2 TEST 4] Başarılı!")

    def test_05_orchestrator_e2e(self):
        print("\n[FAZ2 TEST 5] Orchestrator Uçtan Uca Görev Döngüsü testi çalışıyor...")
        
        # Gerçekten geçen bir test dosyası oluşturalım
        calc_test = self.workspace / "test_calc_real.py"
        calc_test.write_text(
            "import unittest\n"
            "class TestCalcReal(unittest.TestCase):\n"
            "    def test_sum(self):\n"
            "        self.assertEqual(2 + 3, 5)\n",
            encoding="utf-8"
        )

        contract_data = {
            "task_id": "task_e2e_01",
            "goal": "Verify math calculation",
            "may_modify": ["workspace/calc.py"],
            "acceptance_criteria": {
                "tests": [str(calc_test)]
            },
            "constraints": {
                "max_steps": 3
            }
        }

        contract = TaskContract(contract_data)
        orchestrator = Orchestrator(self.workspace)
        
        success, msg = orchestrator.execute_task(contract)
        self.assertTrue(success, msg)
        self.assertEqual(contract.state, TaskState.COMPLETED)
        print("[FAZ2 TEST 5] Başarılı!")



if __name__ == "__main__":
    unittest.main()
