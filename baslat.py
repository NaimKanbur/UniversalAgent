# UniversalAgent Startup Script (baslat.py)
# Uygulamayı, API ve canlı kontrol paneli arayüzünü tek komutla başlatır.

import sys
import webbrowser
import threading
import time
from pathlib import Path

# Workspace dizini kontrolü
workspace = Path("workspace")
if not workspace.exists():
    workspace.mkdir(parents=True, exist_ok=True)
    print("[Başlat] 'workspace/' klasörü oluşturuldu.")

from ui_server import run_server


def open_browser(port: int):
    time.sleep(1.2)
    url = f"http://localhost:{port}"
    print(f"[Başlat] Tarayıcı açılıyor: {url}")
    webbrowser.open(url)


if __name__ == "__main__":
    port = 8080
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            pass

    print("=" * 60)
    print("  UniversalAgent - Faz 3 Canlı Kontrol Paneli ve Çekirdek")
    print("=" * 60)

    # Tarayıcıyı arka planda aç
    threading.Thread(target=open_browser, args=(port,), daemon=True).start()

    # Sunucuyu başlat
    try:
        run_server(port)
    except Exception as e:
        print(f"[Hata] Sunucu başlatılamadı: {e}")
        sys.exit(1)
