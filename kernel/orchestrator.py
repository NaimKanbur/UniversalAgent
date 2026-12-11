# UniversalAgent Kernel Orchestrator
# Görev döngüsü, hata imzası (hash) ve Dead-Loop Kırıcı

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from .contract import TaskContract, TaskState
from .policy import PolicyEngine
from .patcher import Patcher
from .verifier import Verifier
from .router import ModelRouter
from .journal import Journal


class DeadLoopBreaker:
    def __init__(self, max_repeats: int = 3):
        self.max_repeats = max_repeats
        self.error_history: List[str] = []

    def compute_error_signature(self, error_message: str) -> str:
        """Hata mesajının imzasını (SHA-256 hash) hesaplar."""
        clean_msg = "".join(error_message.split()).lower()
        return hashlib.sha256(clean_msg.encode("utf-8")).hexdigest()[:16]

    def record_and_check(self, error_message: str) -> Tuple[bool, str]:
        """
        Aynı hatanın max_repeats kez tekrarlanıp tekrarlanmadığını kontrol eder.
        Döner: (dead_loop_var_mi, açıklama)
        """
        sig = self.compute_error_signature(error_message)
        self.error_history.append(sig)

        # Son eklenen hatalar arasında aynı imza kaç kez var?
        count = self.error_history.count(sig)
        if count >= self.max_repeats:
            return True, f"Dead-Loop Kırıcı Tetiklendi: Aynı hata imzası ({sig}) {count} kez tekrarlandı."

        return False, "Dead-loop tespit edilmedi."

    def reset(self):
        self.error_history.clear()


class Orchestrator:
    def __init__(self, workspace_dir: Path):
        self.workspace_dir = Path(workspace_dir).resolve()
        self.journal = Journal(self.workspace_dir)
        self.policy = PolicyEngine(self.workspace_dir)
        self.patcher = Patcher(self.policy)
        self.verifier = Verifier(self.workspace_dir, self.policy)
        self.router = ModelRouter()
        self.loop_breaker = DeadLoopBreaker(max_repeats=3)

    def execute_task(self, contract: TaskContract) -> Tuple[bool, str]:
        """
        Görev sözleşmesini baştan sona çalıştıran ana orchestrator döngüsü.
        Durum Makinesi, Router, Patcher, Verifier ve Dead-Loop Kırıcıyı koordine eder.
        """
        contract.transition_to(TaskState.PLANNING, reason="Görev planlama başlatıldı")
        self.journal.log_event("task_started", {"task_id": contract.task_id, "goal": contract.goal})

        # 1. Router ile planlama yeteneği çağrısı
        plan_resp = self.router.call_model("reasoning", f"Plan goal: {contract.goal}")
        self.journal.log_event("agent_planning", {"response": plan_resp})

        contract.transition_to(TaskState.EXECUTING, reason="Kodlama/Uygulama aşamasına geçildi")
        
        # İlk git commit (temiz başlangıç noktası)
        self.journal.git_commit(f"Pre-execution commit for task {contract.task_id}")

        steps_taken = 0
        tests = contract.acceptance_criteria.get("tests", [])

        while steps_taken < contract.max_steps:
            steps_taken += 1

            # 2. Router ile kodlama yeteneği çağrısı
            code_resp = self.router.call_model("code", f"Execute step {steps_taken} for goal: {contract.goal}")
            self.journal.log_event("agent_execution_step", {"step": steps_taken, "response": code_resp})

            # 3. Verifier ile testleri çalıştır ve doğrula
            contract.transition_to(TaskState.VERIFYING, reason=f"Adım {steps_taken} sonrası doğrulama")
            success, message = self.verifier.run_tests(tests)

            if success:
                contract.transition_to(TaskState.COMPLETED, reason="Tüm testler başarıyla geçti.")
                self.journal.git_commit(f"Task {contract.task_id} completed successfully")
                self.journal.log_event("task_completed", {"task_id": contract.task_id, "steps": steps_taken})
                return True, f"Görev başarıyla tamamlandı ({steps_taken} adımda)."
            else:
                # Başarısızlık durumu ve Dead-Loop kontrolü
                loop_detected, loop_msg = self.loop_breaker.record_and_check(message)
                self.journal.log_event("verification_failed", {"step": steps_taken, "error": message, "dead_loop": loop_detected})

                if loop_detected:
                    contract.transition_to(TaskState.ROLLED_BACK, reason=loop_msg)
                    self.journal.git_rollback()
                    self.journal.log_event("task_rolled_back", {"reason": loop_msg})
                    return False, f"Görev başarısız ve durduruldu: {loop_msg} (Git Rollback yapıldı)."

                # Geri dön ve tekrar dene
                contract.transition_to(TaskState.EXECUTING, reason="Hata alındı, tekrar deneniyor")

        contract.transition_to(TaskState.FAILED, reason="Maksimum adım sınırına ulaşıldı.")
        self.journal.log_event("task_failed", {"reason": "max_steps_reached"})
        return False, f"Görev başarısız: Maksimum adım sınırına ({contract.max_steps}) ulaşıldı."
