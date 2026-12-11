# UniversalAgent UI Server
# Python standart http.server tabanlı canlı API ve arayüz sunucusu

import os
import json
import subprocess
from pathlib import Path
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

from kernel.router import ModelRouter
from kernel.memory import ASTSymbolExtractor
from kernel.contract import TaskContract, TaskState
from kernel.orchestrator import Orchestrator
from kernel.policy import PolicyEngine
from kernel.journal import Journal


class UIRequestHandler(SimpleHTTPRequestHandler):
    router = ModelRouter()
    workspace = Path("workspace").resolve()

    def do_GET(self):
        parsed_url = urlparse(self.path)
        path = parsed_url.path

        if path in ("/", "/index.html"):
            index_path = Path(__file__).resolve().parent / "ui" / "index.html"
            try:
                content = index_path.read_text(encoding="utf-8")
                response_bytes = content.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(response_bytes)))
                self.end_headers()
                self.wfile.write(response_bytes)
            except Exception as e:
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(f"File not found: {e}".encode("utf-8"))
            return

        elif path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        
        elif path == "/api/status":
            policy = PolicyEngine(self.workspace)
            locks = policy.load_locks()
            locked_count = len(locks)
            provider_statuses = self.router.get_provider_statuses()
            self.send_json({
                "status": "ok",
                "version": "3.0",
                "workspace": str(self.workspace),
                "locked_count": locked_count,
                "providers": provider_statuses
            })
            return

        elif path == "/api/tree":
            policy = PolicyEngine(self.workspace)
            locks = policy.load_locks()

            def build_tree(dir_path: Path):
                items = []
                try:
                    for child in sorted(dir_path.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
                        if child.name.startswith(".") or child.name == "__pycache__":
                            continue
                        rel_path = str(child.relative_to(self.workspace)).replace("\\", "/")
                        if child.is_dir():
                            items.append({
                                "name": child.name,
                                "path": rel_path,
                                "type": "dir",
                                "children": build_tree(child)
                            })
                        else:
                            is_locked = rel_path in locks or "@LOCKED" in child.read_text(encoding="utf-8", errors="ignore")
                            items.append({
                                "name": child.name,
                                "path": rel_path,
                                "type": "file",
                                "locked": is_locked
                            })
                except Exception:
                    pass
                return items

            tree_data = build_tree(self.workspace)
            self.send_json({"tree": tree_data, "workspace": str(self.workspace)})
            return

        elif path == "/api/file":
            file_path_param = query_params.get("path", [""])[0]
            if not file_path_param:
                self.send_json({"error": "Path parameter required"}, status=400)
                return
            
            target_path = (self.workspace / file_path_param).resolve()
            try:
                target_path.relative_to(self.workspace)
            except ValueError:
                self.send_json({"error": "Invalid path outside workspace"}, status=403)
                return

            if not target_path.exists() or not target_path.is_file():
                self.send_json({"error": "File not found"}, status=404)
                return

            try:
                content = target_path.read_text(encoding="utf-8", errors="ignore")
                journal = Journal(self.workspace)
                diff = journal.get_diff()
                policy = PolicyEngine(self.workspace)
                locked, lock_reason = policy.is_locked(target_path)

                self.send_json({
                    "path": file_path_param,
                    "content": content,
                    "diff": diff,
                    "locked": locked,
                    "lock_reason": lock_reason
                })
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
            return

        elif path == "/api/events":
            agent_dir = self.workspace / ".agent"
            events_file = agent_dir / "events.jsonl"
            events = []
            if events_file.exists():
                try:
                    lines = events_file.read_text(encoding="utf-8", errors="ignore").splitlines()
                    for line in lines[-50:]:
                        if line.strip():
                            events.append(json.loads(line))
                except Exception:
                    pass

            current_state = "IDLE"
            active_model = "claude-3-5-sonnet"
            if events:
                for ev in reversed(events):
                    if ev.get("type") in ("task_started", "agent_planning", "agent_execution_step", "verification_failed", "task_completed", "task_failed", "task_rolled_back"):
                        data = ev.get("data", {})
                        if "state" in data:
                            current_state = data["state"]
                        elif ev.get("type") == "task_started":
                            current_state = "PLANNING"
                        elif ev.get("type") == "agent_planning":
                            current_state = "PLANNING"
                        elif ev.get("type") == "agent_execution_step":
                            current_state = "EXECUTING"
                        elif ev.get("type") == "verification_failed":
                            current_state = "VERIFYING"
                        elif ev.get("type") == "task_completed":
                            current_state = "COMPLETED"
                        elif ev.get("type") == "task_rolled_back":
                            current_state = "ROLLED_BACK"
                        elif ev.get("type") == "task_failed":
                            current_state = "FAILED"
                        break

            self.send_json({
                "events": events,
                "current_state": current_state,
                "active_model": active_model
            })
            return

        elif path == "/api/memory":
            try:
                ast_summary = ASTSymbolExtractor.summarize_codebase(self.workspace)
                self.send_json({"ast_summary": ast_summary})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
            return

        elif path == "/api/files":
            files = []
            if self.workspace.exists():
                for p in self.workspace.glob("**/*"):
                    if p.is_file() and ".agent" not in p.parts:
                        files.append(str(p.relative_to(self.workspace)))
            
            ast_summary = ASTSymbolExtractor.summarize_codebase(self.workspace)
            self.send_json({"files": files, "ast_summary": ast_summary})
            return

        elif path == "/api/run-tests":
            try:
                # Test faz1 ve faz2 yi çalıştır
                result = subprocess.run(["python", "test_faz1.py"], capture_output=True, text=True, timeout=30)
                out = result.stdout + "\n" + result.stderr
                self.send_json({"status": "completed", "output": out})
            except Exception as e:
                self.send_json({"status": "error", "output": str(e)}, status=500)
            return

        # Statik dosyalar için normal sunucu
        return super().do_GET()

    def do_POST(self):
        parsed_url = urlparse(self.path)
        path = parsed_url.path
        
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length)
        try:
            data = json.loads(body.decode('utf-8')) if body else {}
        except Exception:
            data = {}

        if path == "/api/chat":
            capability = data.get("capability", "code")
            prompt = data.get("prompt", "Hello")
            try:
                response = self.router.call_model(capability, prompt)
                self.send_json({"status": "success", "response": response, "provider": capability})
            except Exception as e:
                self.send_json({"status": "error", "response": str(e)}, status=500)
            return

        elif path == "/api/run-task":
            goal = data.get("goal", "Default task")
            target_dir = data.get("target_dir", str(self.workspace))
            
            def run_task_background():
                try:
                    ws = Path(target_dir).resolve()
                    ws.mkdir(parents=True, exist_ok=True)
                    contract_data = {
                        "task_id": f"task_{int(threading.get_ident())}",
                        "goal": goal,
                        "may_modify": [],
                        "acceptance_criteria": {"tests": []}
                    }
                    contract = TaskContract(contract_data)
                    orchestrator = Orchestrator(ws)
                    orchestrator.execute_task(contract)
                except Exception as e:
                    print(f"[Orchestrator Thread Error] {e}")

            t = threading.Thread(target=run_task_background, daemon=True)
            t.start()

            self.send_json({
                "status": "started",
                "message": f"Görev arka planda başlatıldı: {goal}"
            })
            return

        self.send_json({"error": "Not Found"}, status=404)

    def send_json(self, data: dict, status: int = 200):
        response_bytes = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(response_bytes)))
        self.end_headers()
        self.wfile.write(response_bytes)

    def log_message(self, format, *args):
        # Konsol kirliliğini azaltmak için sessizleştir veya özelleştir
        print(f"[UI Server] {self.address_string()} - - {format%args}")


def run_server(port: int = 8080):
    server_address = ('', port)
    httpd = HTTPServer(server_address, UIRequestHandler)
    print(f"\n[UniversalAgent] Canlı Kontrol Paneli Sunucusu başlatıldı!")
    print(f"-> Tarayıcıda açın: http://localhost:{port}")
    print(f"-> Çıkış için CTRL+C tuşlarına basın.\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[UniversalAgent] Sunucu kapatılıyor...")
        httpd.server_close()


if __name__ == "__main__":
    run_server(8080)
