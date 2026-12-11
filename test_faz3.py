# Uçtan Uca Faz 3 Test Betiği (test_faz3.py)
# AST bellek sıkıştırıcı, Model Router fallback ve UI Sunucu uç noktalarını test eder.

import unittest
import urllib.request
import json
import threading
import time
from pathlib import Path

from kernel.memory import ASTSymbolExtractor, ContextCompressor
from kernel.router import ModelRouter
from ui_server import UIRequestHandler, HTTPServer


class TestFaz3Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = Path("workspace").resolve()
        cls.workspace.mkdir(parents=True, exist_ok=True)
        
        # Test için örnek python dosyası oluştur
        cls.sample_py = cls.workspace / "math_utils.py"
        cls.sample_py.write_text(
            '"""Math utilities module."""\n\n'
            'class Calculator:\n'
            '    """Simple calculator class."""\n'
            '    def add(self, a, b):\n'
            '        """Adds two numbers."""\n'
            '        return a + b\n\n'
            'def multiply(x, y):\n'
            '    return x * y\n',
            encoding="utf-8"
        )

        # UI Sunucusunu test için ayrı thread'de başlat
        cls.server_port = 8091
        cls.server = HTTPServer(('127.0.0.1', cls.server_port), UIRequestHandler)
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()
        time.sleep(0.5) # Sunucunun ayağa kalkmasını bekle

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        if cls.sample_py.exists():
            try:
                cls.sample_py.unlink()
            except Exception:
                pass

    def test_01_ast_symbol_extractor(self):
        print("\n[FAZ3 TEST 1] AST Sembol Çıkarıcı testi çalışıyor...")
        result = ASTSymbolExtractor.extract_symbols(self.sample_py)
        self.assertEqual(result["path"], str(self.sample_py))
        
        symbols = result["symbols"]
        class_sym = next((s for s in symbols if s["name"] == "Calculator"), None)
        self.assertIsNotNone(class_sym)
        self.assertEqual(class_sym["type"], "class")
        self.assertIn("add", class_sym["methods"])

        func_sym = next((s for s in symbols if s["name"] == "multiply"), None)
        self.assertIsNotNone(func_sym)
        self.assertEqual(func_sym["type"], "function")
        self.assertEqual(func_sym["args"], ["x", "y"])
        print("[FAZ3 TEST 1] Başarılı!")

    def test_02_context_compressor(self):
        print("\n[FAZ3 TEST 2] Sliding Window Bağlam Sıkıştırıcı testi çalışıyor...")
        compressor = ContextCompressor(max_token_limit=1000)
        
        messages = [
            {"role": "system", "content": "You are UniversalAgent."},
            {"role": "user", "content": "Msg 1"},
            {"role": "assistant", "content": "Ans 1"},
            {"role": "user", "content": "Msg 2"},
            {"role": "assistant", "content": "Ans 2"},
            {"role": "user", "content": "Msg 3"},
            {"role": "assistant", "content": "Ans 3"},
            {"role": "user", "content": "Msg 4"}
        ]

        compressed = compressor.compress_history(messages, keep_last=4)
        # Sistem mesajı korunmalı ve eski mesajlar özetlenmeli
        self.assertEqual(compressed[0]["role"], "system")
        self.assertIn("UniversalAgent", compressed[0]["content"])
        self.assertTrue(len(compressed) <= 6)
        print("[FAZ3 TEST 2] Başarılı!")

    def test_03_model_router_and_fallback(self):
        print("\n[FAZ3 TEST 3] Model Router ve Fallback Mekanizması testi çalışıyor...")
        router = ModelRouter()
        
        # Geçersiz API anahtarlarıyla gerçek sağlayıcılar hata verecek ve mock fallback devreye girecektir.
        response = router.call_model("code", "Write a hello world function in python.")
        self.assertIsInstance(response, str)
        self.assertTrue(len(response) > 0)
        print(f"[FAZ3 TEST 3] Yönlendirici Yanıtı: {response[:80]}...")
        print("[FAZ3 TEST 3] Başarılı!")

    def test_04_ui_server_endpoints(self):
        print("\n[FAZ3 TEST 4] UI Sunucu REST uç noktaları testi çalışıyor...")
        base_url = f"http://127.0.0.1:{self.server_port}"

        # 1. /api/status testi
        req = urllib.request.Request(f"{base_url}/api/status")
        with urllib.request.urlopen(req, timeout=5) as res:
            data = json.loads(res.read().decode("utf-8"))
            self.assertEqual(data["status"], "ok")
            self.assertEqual(data["version"], "3.0")

        # 2. /api/files testi
        req = urllib.request.Request(f"{base_url}/api/files")
        with urllib.request.urlopen(req, timeout=5) as res:
            data = json.loads(res.read().decode("utf-8"))
            self.assertIn("files", data)
            self.assertIn("ast_summary", data)

        # 3. /api/chat testi (POST)
        chat_data = json.dumps({"capability": "code", "prompt": "test prompt"}).encode("utf-8")
        req = urllib.request.Request(f"{base_url}/api/chat", data=chat_data, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as res:
            data = json.loads(res.read().decode("utf-8"))
            self.assertEqual(data["status"], "success")
            self.assertIn("response", data)

        # 4. / root uç noktası testi (200 OK ve text/html)
        req = urllib.request.Request(f"{base_url}/")
        with urllib.request.urlopen(req, timeout=5) as res:
            self.assertEqual(res.status, 200)
            self.assertIn("text/html", res.headers.get("Content-Type", ""))
            html_content = res.read().decode("utf-8")
            self.assertIn("UniversalAgent", html_content)

        # 5. /favicon.ico testi (204 No Content)
        req = urllib.request.Request(f"{base_url}/favicon.ico")
        with urllib.request.urlopen(req, timeout=5) as res:
            self.assertEqual(res.status, 204)

        print("[FAZ3 TEST 4] Başarılı!")


if __name__ == "__main__":
    unittest.main()
