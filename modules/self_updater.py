# modules/self_updater.py - Самообновление Эльмы
import os
import sys
import json
import importlib
import subprocess
from pathlib import Path
from datetime import datetime
from elma_core import BaseModule

class SelfUpdater(BaseModule):
    """Модуль для самообновления Эльмы (добавление новых инструментов и возможностей)"""
    
    def __init__(self, elma):
        super().__init__(elma)
        self.tools_dir = Path(__file__).parent.parent / "tools"
        self.tools_dir.mkdir(exist_ok=True)
        self.backup_dir = self.tools_dir / "_backups"
        self.backup_dir.mkdir(exist_ok=True)
        print("[UPDATER] Модуль самообновления инициализирован")
    
    def get_description(self):
        return "Самообновление: добавление новых инструментов и модулей по запросу"
    
    def get_commands(self):
        return [
            ("/add_tool", "Добавить новый инструмент (опиши что нужно)"),
            ("/reload", "Перезагрузить все модули"),
            ("/status", "Показать статус системы"),
        ]
    
    def handle_command(self, command, args=None):
        if command == "/add_tool":
            return "📝 Опиши, какой инструмент нужен. Например:\n   /add_tool инструмент для работы с Excel"
        elif command == "/reload":
            return self._reload_modules()
        elif command == "/status":
            return self._get_status()
        return None
    
    def analyze_and_upgrade(self, user_request):
        """Анализирует запрос и предлагает добавить недостающие возможности"""
        
        # Получаем список текущих инструментов
        current_tools = []
        if self.elma.chat.fc_module:
            current_tools = [t["function"]["name"] for t in self.elma.chat.fc_module.tools]
        
        analysis_prompt = f"""Анализируй запрос пользователя и определи, можно ли его выполнить текущими инструментами.

Текущие инструменты: {', '.join(current_tools) if current_tools else 'нет'}

Запрос пользователя: "{user_request}"

Ответь ТОЛЬКО JSON в формате:
{{
    "can_do": true/false,
    "missing": "если false - опиши чего не хватает",
    "tool_name": "предлагаемое имя нового инструмента",
    "tool_description": "описание нового инструмента",
    "tool_params": {{"param1": "тип", "param2": "тип"}}
}}

Если can_do = true, остальные поля не нужны.
"""
        
        try:
            response = self.elma.send_sync(analysis_prompt)
            # Очищаем от возможного markdown
            response = response.replace("```json", "").replace("```", "").strip()
            analysis = json.loads(response)
            
            if analysis.get("can_do", False):
                return None
            
            return analysis
        except:
            return None
    
    def create_new_tool(self, tool_spec):
        """Создаёт новый инструмент на основе спецификации"""
        
        tool_name = tool_spec.get("tool_name", "")
        description = tool_spec.get("tool_description", "")
        params = tool_spec.get("tool_params", {})
        
        if not tool_name:
            return "❌ Не удалось определить имя инструмента"
        
        # Генерируем код
        code_prompt = f"""Напиши Python функцию execute() для инструмента '{tool_name}'.

Описание: {description}

Параметры: {params}

Функция должна возвращать результат выполнения в виде строки.
Используй стандартные библиотеки: os, subprocess, pathlib, requests, json.

Верни ТОЛЬКО код функции, без пояснений.
Пример формата:
def execute(param1, param2=None):
    # реализация
    return result
"""
        
        code = self.elma.send_sync(code_prompt)
        
        if not code or len(code) < 50:
            return "❌ Не удалось сгенерировать код для инструмента"
        
        # Очищаем код от markdown
        code = code.replace("```python", "").replace("```", "").strip()
        
        # Сохраняем файл инструмента
        tool_file = self.tools_dir / f"{tool_name}.py"
        
        # Делаем бэкап если файл существует
        if tool_file.exists():
            backup = self.backup_dir / f"{tool_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.py"
            backup.write_text(tool_file.read_text(encoding='utf-8'))
        
        # Записываем новый код
        tool_file.write_text(code, encoding='utf-8')
        
        # Обновляем tools.json
        tools_json_path = Path(__file__).parent.parent / "tools.json"
        
        if tools_json_path.exists():
            with open(tools_json_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
        else:
            config = {"tools": []}
        
        # Добавляем новый инструмент
        new_tool = {
            "type": "function",
            "function": {
                "name": tool_name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
            }
        }
        
        # Добавляем параметры
        for param_name, param_type in params.items():
            new_tool["function"]["parameters"]["properties"][param_name] = {
                "type": param_type if param_type != "str" else "string",
                "description": f"Параметр {param_name}"
            }
            new_tool["function"]["parameters"]["required"].append(param_name)
        
        config["tools"].append(new_tool)
        
        with open(tools_json_path, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
        
        # Перезагружаем модули
        self._reload_modules()
        
        return f"✅ Инструмент '{tool_name}' создан и загружен!\n   Описание: {description}"
    
    def _reload_modules(self):
        """Перезагружает модули без перезапуска программы"""
        result = self.elma.core.scan_and_load_modules()
        
        # Переподключаем function_calling
        fc_module = self.elma.core.get_module("function_calling")
        if fc_module:
            self.elma.chat.set_fc_module(fc_module)
        
        return "✅ Модули перезагружены"
    
    def _get_status(self):
        """Показывает статус системы"""
        modules = list(self.elma.core.modules.keys())
        
        tools_count = 0
        tools_list = []
        if self.elma.chat.fc_module:
            tools_count = len(self.elma.chat.fc_module.tools)
            tools_list = [t["function"]["name"] for t in self.elma.chat.fc_module.tools]
        
        return f"""
📊 СТАТУС ЭЛЬМЫ
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🤖 Модель: {self.elma.chat.model}
📦 Модули: {', '.join(modules) if modules else 'нет'}
🔧 Инструментов: {tools_count}
   {', '.join(tools_list[:10]) if tools_list else 'нет'}
📁 Папка инструментов: {self.tools_dir}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""
    
    def auto_upgrade(self, user_request):
        """Автоматическое самообновление по запросу пользователя"""
        
        # Анализируем запрос
        analysis = self.analyze_and_upgrade(user_request)
        
        if analysis is None:
            return None
        
        # Предлагаем добавить инструмент
        missing = analysis.get("missing", "")
        tool_name = analysis.get("tool_name", "")
        
        print(f"\n🔧 Эльма: У меня нет возможности '{missing}'")
        print(f"   Хотите добавить инструмент '{tool_name}'? (да/нет)")
        
        return {
            "need_upgrade": True,
            "missing": missing,
            "tool_name": tool_name,
            "tool_description": analysis.get("tool_description", "")
        }


def main():
    """Тест модуля"""
    print("Модуль SelfUpdater загружен")
    
if __name__ == "__main__":
    main()