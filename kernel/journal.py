# UniversalAgent Kernel Journal
# events.jsonl kayıt tutucu ve git rollback yöneticisi

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


class Journal:
    def __init__(self, workspace_dir: Path, log_file_name: str = "events.jsonl"):
        self.workspace_dir = Path(workspace_dir).resolve()
        self.agent_dir = self.workspace_dir / ".agent"
        self.agent_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.agent_dir / log_file_name
        self._ensure_git_repo()

    def _ensure_git_repo(self):
        git_dir = self.workspace_dir / ".git"
        if not git_dir.exists():
            try:
                subprocess.run(["git", "init"], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
                subprocess.run(["git", "config", "user.name", "UniversalAgent"], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
                subprocess.run(["git", "config", "user.email", "agent@universal.local"], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            except Exception:
                pass
        # Ensure git identity is set even if repo already exists
        try:
            subprocess.run(["git", "config", "user.name", "UniversalAgent"], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            subprocess.run(["git", "config", "user.email", "agent@universal.local"], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        except Exception:
            pass

    def log_event(self, event_type: str, data: Dict[str, Any]) -> Dict[str, Any]:
        # Ensure data values are JSON serializable (convert bytes to str if needed)
        safe_data = {}
        for k, v in data.items():
            if isinstance(v, bytes):
                safe_data[k] = v.decode("utf-8", errors="ignore")
            else:
                safe_data[k] = v

        event = {
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "type": event_type,
            "data": safe_data
        }
        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def git_commit(self, message: str) -> Optional[str]:
        try:
            subprocess.run(["git", "add", "."], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            status_res = subprocess.run(["git", "status", "--porcelain"], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            if not status_res.stdout.strip():
                return None
            subprocess.run(["git", "commit", "-m", message], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            hash_res = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            commit_hash = hash_res.stdout.strip()
            self.log_event("git_commit", {"message": message, "commit_hash": commit_hash})
            return commit_hash
        except subprocess.CalledProcessError as e:
            err_msg = e.stderr.decode("utf-8", errors="ignore") if isinstance(e.stderr, bytes) else str(e.stderr)
            self.log_event("git_commit_error", {"message": message, "error": err_msg})
            return None

    def git_rollback(self, commit_hash: Optional[str] = None) -> bool:
        try:
            check_commits = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
            if check_commits.returncode != 0:
                subprocess.run(["git", "checkout", "."], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
                subprocess.run(["git", "clean", "-fd"], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
                self.log_event("git_rollback", {"target": "initial_state", "output": "cleaned uncommitted changes"})
                return True

            target = commit_hash if commit_hash else "HEAD~1"
            res = subprocess.run(["git", "reset", "--hard", target], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            subprocess.run(["git", "clean", "-fd"], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
            self.log_event("git_rollback", {"target": target, "output": res.stdout.strip()})
            return True
        except subprocess.CalledProcessError as e:
            err_msg = e.stderr.decode("utf-8", errors="ignore") if isinstance(e.stderr, bytes) else str(e.stderr)
            self.log_event("git_rollback_error", {"target": commit_hash, "error": err_msg})
            return False

    def get_diff(self) -> str:
        try:
            res = subprocess.run(["git", "diff"], cwd=str(self.workspace_dir), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
            return res.stdout
        except subprocess.CalledProcessError:
            return ""


