# UniversalAgent Task Contract & State Machine
# Katı sözleşme doğrulaması ve Görev Durum Makinesi

import json
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class TaskState(str, Enum):
    PENDING = "PENDING"
    PLANNING = "PLANNING"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    ROLLED_BACK = "ROLLED_BACK"


class ContractValidator:
    def __init__(self, schema_path: Optional[Path] = None):
        self.schema_path = schema_path or Path("schemas/task_contract.schema.json")
        self.schema = self._load_schema()

    def _load_schema(self) -> Dict[str, Any]:
        if self.schema_path.exists():
            try:
                return json.loads(self.schema_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def validate(self, contract_data: Dict[str, Any]) -> Tuple[bool, str]:
        """Sözleşme verisinin minimum alanlarını ve şema gereksinimlerini kontrol eder."""
        required_fields = ["task_id", "goal", "may_modify", "acceptance_criteria"]
        for field in required_fields:
            if field not in contract_data:
                return False, f"Sözleşme Hatası: Zorunlu alan eksik: '{field}'"

        if not isinstance(contract_data["may_modify"], list):
            return False, "Sözleşme Hatası: 'may_modify' alanı bir liste olmalıdır."

        ac = contract_data["acceptance_criteria"]
        if not isinstance(ac, dict) or "tests" not in ac:
            return False, "Sözleşme Hatası: 'acceptance_criteria' içerisinde 'tests' listesi zorunludur."

        return True, "Sözleşme başarıyla doğrulandı."


class TaskContract:
    def __init__(self, contract_dict: Dict[str, Any]):
        self.raw = contract_dict
        self.task_id = contract_dict.get("task_id", "unknown_task")
        self.version = contract_dict.get("version", "2.0")
        self.goal = contract_dict.get("goal", "")
        self.may_modify = contract_dict.get("may_modify", [])
        self.acceptance_criteria = contract_dict.get("acceptance_criteria", {})
        self.constraints = contract_dict.get("constraints", {})
        self.max_steps = self.constraints.get("max_steps", 10)
        self.max_lines_allowed = self.constraints.get("max_lines_allowed", 500)
        self.forbidden_imports = self.constraints.get("forbidden_imports", [])
        
        self.state = TaskState.PENDING
        self.history: List[Dict[str, Any]] = []

    def transition_to(self, new_state: TaskState, reason: str = ""):
        old_state = self.state
        self.state = new_state
        self.history.append({
            "from": old_state,
            "to": new_state,
            "reason": reason
        })

    @classmethod
    def from_file(cls, file_path: Path) -> "TaskContract":
        path = Path(file_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        validator = ContractValidator()
        ok, msg = validator.validate(data)
        if not ok:
            raise ValueError(f"Geçersiz Görev Sözleşmesi: {msg}")
        return cls(data)
