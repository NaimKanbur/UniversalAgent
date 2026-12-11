# UniversalAgent Kernel Patcher
# Tekil (exact-match) Search/Replace yama motoru

import ast
from pathlib import Path
from typing import Tuple
from .policy import PolicyEngine


class Patcher:
    def __init__(self, policy_engine: PolicyEngine):
        self.policy = policy_engine

    def apply_patch(self, file_path: Path, search_block: str, replace_block: str) -> Tuple[bool, str]:
        """
        Belirtilen dosyaya exact-match (tam eşleşmeli) Search/Replace yaması uygular.
        Önce policy kontrollerini (may_modify, line_limit) gerçekleştirir.
        """
        target_path = Path(file_path).resolve()

        # 1. Policy Kontrolü (Dosya değiştirilebilir mi?)
        allowed, reason = self.policy.may_modify(target_path)
        if not allowed:
            return False, f"Yama reddedildi: {reason}"

        # Dosya yoksa yeni dosya oluşturulabilir mi? (search_block boş ise)
        if not target_path.exists():
            if search_block.strip() == "":
                # Yeni dosya oluşturma
                parent = target_path.parent
                parent.mkdir(parents=True, exist_ok=True)
                
                # Line limit kontrolü
                ok, limit_reason = self.policy.check_line_limit(target_path, replace_block)
                if not ok:
                    return False, f"Yama reddedildi: {limit_reason}"

                try:
                    target_path.write_text(replace_block, encoding="utf-8")
                    return True, "Yeni dosya başarıyla oluşturuldu."
                except Exception as e:
                    return False, f"Dosya oluşturma hatası: {str(e)}"
            else:
                return False, f"Yama reddedildi: Dosya mevcut değil ve arama bloğu boş değil: {target_path}"

        try:
            content = target_path.read_text(encoding="utf-8")
        except Exception as e:
            return False, f"Dosya okuma hatası: {str(e)}"

        # 2. Exact-match arama
        # Satır sonu karakterleri farkını (CRLF / LF) normalize ederek arama yapalım
        norm_content = content.replace("\r\n", "\n")
        norm_search = search_block.replace("\r\n", "\n")
        norm_replace = replace_block.replace("\r\n", "\n")

        if norm_search not in norm_content:
            return False, "Yama reddedildi: Exact-match (tam eşleşme) bulunamadı. search_block dosyada birebir eşleşmiyor."

        # Tekil (single occurrence) kontrolü: Birden fazla geçiyorsa belirsizliği önlemek için reddedebiliriz
        count = norm_content.count(norm_search)
        if count > 1:
            return False, f"Yama reddedildi: Arama bloğu dosyada {count} kez geçiyor. Tekil (unique) eşleşme gereklidir."

        # Yeni içeriği oluştur
        new_content = norm_content.replace(norm_search, norm_replace, 1)

        # 3. Line Limit Kontrolü
        ok, limit_reason = self.policy.check_line_limit(target_path, new_content)
        if not ok:
            return False, f"Yama reddedildi: {limit_reason}"

        # 4. Python dosyası ise Syntax (AST) kontrolü
        if target_path.suffix == ".py":
            try:
                ast.parse(new_content)
            except SyntaxError as se:
                return False, f"Yama reddedildi: Python sözdizimi (SyntaxError) hatası oluştu: {str(se)}"

        # 5. Dosyaya yaz
        try:
            target_path.write_text(new_content, encoding="utf-8")
            return True, "Yama başarıyla uygulandı."
        except Exception as e:
            return False, f"Dosya yazma hatası: {str(e)}"
