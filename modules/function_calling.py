# modules/function_calling.py - Вызов функций (инструментов) по протоколу AgentAI
import json
import os
import sys
import subprocess
import traceback
import pathlib
from pathlib import Path
from elma_core import BaseModule

class FunctionCalling(BaseModule):
    """Модуль для вызова функций (tools), адаптированный под промпты AgentAI"""
    
    def __init__(self, elma):
        super().__init__(elma)
        self.base_dir = Path("C:/ellma")
        # Локальное окружение для выполнения Python-кода
        self.local_env = {
            "self": self.elma.chat,
            "os": os,
            "sys": sys,
            "json": json,
            "Path": Path,
            "result": ""
        }
        # Переменная для персистентной командной строки (Stateful Shell)
        self.current_work_dir = str(self.base_dir)

    def get_description(self):
        return "Синхронизированный вызов функций AgentAI (python, shell, google_search, http)"

    def get_commands(self):
        return [
            ("/tools_list", "Показать активную конфигурацию инструментов"),
        ]

    def handle_command(self, command, args=None):
        if command == "/tools_list":
            tools_path = self.base_dir / "tools.json"
            if tools_path.exists():
                try:
                    with open(tools_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        names = [t["function"]["name"] for t in data.get("tools", [])]
                        return f"🤖 Активные инструменты из tools.json:\n" + ", ".join(names)
                except Exception as e:
                    return f"❌ Ошибка чтения конфигурации инструментов: {e}"
            return "⚠️ Файл tools.json не найден в корне системы."
        return None

    def handle_tool_call(self, tool_name, arguments):
        """Центральный диспетчер вызова инструментов ядра"""
        name = tool_name.lower()
        
        if name in ["python", "execute_python", "run_python"]:
            code = arguments.get("code") or arguments.get("text") or arguments.get("raw_args")
            return self._execute_python(code)
            
        elif name in ["shell", "execute_shell", "run_terminal_command"]:
            command = arguments.get("command") or arguments.get("input") or arguments.get("raw_args")
            return self._execute_shell(command)
            
        elif name in ["google_search", "web_search"]:
            query = arguments.get("query")
            return "❌ Инструмент google_search временно недоступен."
            
        elif name in ["http", "web_page_get"]:
            url = arguments.get("url")
            return "❌ Инструмент http временно недоступен."
            
        else:
            return f"❌ Ошибка: Инструмент '{tool_name}' не реализован."

    def _execute_python(self, code):
        """Выполнение Python-кода с изоляцией и возвратом переменной result"""
        if not code:
            return "❌ Ошибка: Отсутствует код для выполнения."
        
        self.local_env["result"] = ""
        
        try:
            exec(code, self.local_env, self.local_env)
            res = self.local_env.get("result", "")
            if not str(res).strip():
                return "⚠️ Предупреждение: Код выполнен, но переменная 'result' пуста. Используйте 'result = ...'"
            return str(res)
        except Exception as e:
            return f"❌ Ошибка выполнения Python-кода:\n{traceback.format_exc()}"

    def _execute_shell(self, command):
        """Интерактивная командная оболочка с сохранением директории"""
        if not command:
            return "❌ Ошибка: Отсутствует команда терминала."

        # Обработка смены директорий
        cmd_stripped = command.strip()
        if cmd_stripped.startswith("cd "):
            new_dir = cmd_stripped[3:].strip().strip('"').strip("'")
            test_path = pathlib.Path(self.current_work_dir) / new_dir
            if test_path.exists() and test_path.is_dir():
                self.current_work_dir = str(test_path.resolve())
                return f"✅ Директория изменена на: {self.current_work_dir}"
            elif pathlib.Path(new_dir).exists() and pathlib.Path(new_dir).is_dir():
                self.current_work_dir = str(pathlib.Path(new_dir).resolve())
                return f"✅ Директория изменена на: {self.current_work_dir}"
            else:
                return f"❌ Ошибка: Директория не найдена: {new_dir}"

        try:
            result = subprocess.run(
                command,
                cwd=self.current_work_dir,
                capture_output=True,
                text=False,
                shell=True,
                timeout=45
            )

            def decode_output(raw_bytes):
                if not raw_bytes: return ""
                for encoding in ['cp866', 'utf-8', 'windows-1251']:
                    try: return raw_bytes.decode(encoding).strip()
                    except UnicodeDecodeError: continue
                return raw_bytes.decode('utf-8', errors='ignore').strip()

            stdout_text = decode_output(result.stdout)
            stderr_text = decode_output(result.stderr)

            output = stdout_text
            if stderr_text:
                output += f"\n[Ошибки/Потоки вывода stderr]:\n{stderr_text}"

            if not output.strip():
                return f"✅ Команда выполнена без вывода (код возврата: {result.returncode})"
            return output
        except subprocess.TimeoutExpired:
            return "⏰ Ошибка: Превышено время ожидания команды (45 секунд)."
        except Exception as e:
            return f"❌ Ошибка вызова терминала: {e}"