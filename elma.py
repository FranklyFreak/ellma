# elma.py - Главный файл ядра Эльмы с расширенным лимитом (20) и системой рефлексии при ошибках
import sys
import time
import requests
import json
from datetime import datetime
from pathlib import Path
from elma_core import ElmaCore, BaseModule

# Настройки OpenRouter
OPENROUTER_URL = "https://openrouter.ai/api/v1"
API_KEY = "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"

# АДАПТИВНЫЙ КАСКАДНЫЙ ПУЛ МОДЕЛЕЙ
MODELS_POOL = [
    "qwen/qwen3-coder:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "deepseek/deepseek-v4-flash:free",
    "google/gemma-4-31b-it:free",
    "qwen/qwen3-next-80b-a3b-instruct:free",
    "gpt-oss-120b"
]

class Chat:
    """Класс для управления диалогом, контекстом и вызовом моделей через OpenRouter"""
    
    def __init__(self):
        self.conversation = []
        self.fc_module = None
        self.headers = {
            "Authorization": f"Bearer {API_KEY}",
            "HTTP-Referer": "https://github.com/RolduginIlya/AgentAI",
            "X-Title": "AgentAI System",
            "Content-Type": "application/json"
        }
        self.local_env = {
            "self": self,
            "result": ""
        }
        self.clear()

    @property
    def model(self):
        return MODELS_POOL[0]

    def set_fc_module(self, fc_module):
        self.fc_module = fc_module

    def clear(self):
        self.conversation = []
        self.conversation.append({"role": "system", "content": self._build_agent_ai_prompt()})
        self.local_env["result"] = ""

    def _build_agent_ai_prompt(self):
        try:
            # 1. Читаем только файл system
            system_file = Path(__file__).parent / "system"
            if system_file.exists():
                return system_file.read_text(encoding="utf-8")
            
            # 2. Если файла нет, возвращаем минимальный промпт
            return "Ты — Эльма, автономный агент. Твоя среда: C:\\ellma."
            
        except Exception as e:
            # 3. Убрали "Ты продвинутый AI-агент", чтобы модель не галлюцинировала
            return f"Error loading prompt: {e}"

    def _get_tools_from_config(self):
        try:
            tools_path = Path(__file__).parent / "tools.json"
            if tools_path.exists():
                with open(tools_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    return data.get("tools", [])
        except Exception:
            pass
        return []

    def _execute_tool_calls(self, tool_calls_collected):
        results = []
        if not self.fc_module:
            return []

        for tc in tool_calls_collected:
            call_id = tc.get("id")
            name = tc.get("name")
            arguments_str = tc.get("arguments", "{}")
            
            if not name:
                continue
                
            try:
                if not arguments_str.strip():
                    arguments_str = "{}"
                args = json.loads(arguments_str)
                
                print(f"\n[ЖУРНАЛ ЯДРА] Намерение вызвать: {name}")
                
                target_method_name = f"_execute_{name}"
                if hasattr(self.fc_module, target_method_name):
                    method = getattr(self.fc_module, target_method_name)
                    if "code" in args and name == "python":
                        tool_result = method(args["code"])
                    elif "command" in args and name == "shell":
                        tool_result = method(args["command"])
                    elif "path" in args and name == "read_file":
                        tool_result = method(args["path"])
                    else:
                        tool_result = method(**args)
                else:
                    tool_result = self.fc_module.handle_command(f"/{name}", args)

                print(f"[ЖУРНАЛ ЯДРА] Успешный запуск '{name}'. Результат: {str(tool_result)[:100]}...")
                results.append({"id": call_id, "tool": name, "result": tool_result, "args": args})
                
            except Exception as e:
                error_msg = f"❌ Ошибка вызова внутри ядра: {e}"
                print(f"[ЖУРНАЛ ЯДРА] {error_msg}")
                results.append({"id": call_id, "tool": name, "result": error_msg, "args": arguments_str})
        return results

    def _rotate_pool_to_success(self, success_idx):
        global MODELS_POOL
        if success_idx == 0 or success_idx >= len(MODELS_POOL):
            return
        success_model = MODELS_POOL.pop(success_idx)
        MODELS_POOL.insert(0, success_model)
        print(f"\n[🔄 POOL ROTATION] Модель {success_model} стала приоритетной.")

    def send_streaming(self, prompt):
        for chunk in self.send_streaming_raw(prompt):
            if chunk.startswith("[STATUS]"):
                print(f"\r{chunk[8:]}", end="", flush=True)
            elif chunk.startswith("[SYSTEM_SIGNAL]"):
                print(f"\n{chunk[15:]}")
            elif chunk.startswith("[TEXT]"):
                print(chunk[6:], end="", flush=True)
        print()

    def send_streaming_raw(self, prompt, execution_depth=0):
        global MODELS_POOL

        # УМНЫЙ ТОРМОЗ: На 20-м шаге подкидываем ошибку и требуем объяснений
        if execution_depth >= 9999:
            yield "[TEXT]\n⚠️ [SYSTEM NOTIFICATION]: Превышен лимит автономных итераций (20 шагов). Работа остановлена.\n"
            
            # Внедряем жесткую директиву в контекст модели
            self.conversation.append({
                "role": "user", 
                "content": "Внимание! Ты израсходовала лимит в 9999 шагов вызова инструментов, но задача до конца не решена. Срочно остановись, выйди из режима вызова функций. Объясни Создателю (Валере) подробно: какие инструменты ты вызывала, на каком шаге забуксовала и почему произошел затык."
            })
            
            # Делаем один финальный запрос к самой мощной модели в пуле для разбора полетов
            analysis_payload = {
                "model": "meta-llama/llama-3.3-70b-instruct:free", # Берем Ламу или gpt-oss для рефлексии
                "messages": self.conversation,
                "stream": True,
                "temperature": 0.3
            }
            try:
                response = requests.post(f"{OPENROUTER_URL}/chat/completions", headers=self.headers, json=analysis_payload, stream=True, timeout=20)
                yield "[TEXT]\n🤖 **ОТЧЕТ ЭЛЬМЫ О СБОЕ ЦИКЛА:**\n"
                for line in response.iter_lines():
                    if line:
                        line_str = line.decode('utf-8').strip()
                        if line_str.startswith("data: "):
                            if line_str[6:] == "[DONE]": break
                            chunk = json.loads(line_str[6:])
                            token = chunk.get("choices", [{}])[0].get("delta", {}).get("content", "")
                            if token: yield f"[TEXT]{token}"
            except Exception as e:
                yield f"[TEXT]\nНе удалось сгенерировать отчет рефлексии: {e}"
            return

        if execution_depth == 0:
            self.system_instruction = self._build_agent_ai_prompt()
            if self.conversation and self.conversation[0]["role"] == "system":
                self.conversation[0]["content"] = self.system_instruction
            self.conversation.append({"role": "user", "content": prompt})

        current_model_idx = 0
        while current_model_idx < len(MODELS_POOL):
            active_model = MODELS_POOL[current_model_idx]
            
            payload = {
                "model": active_model,
                "messages": self.conversation,
                "stream": True,
                "temperature": 0.1,
                "max_tokens": 4096
            }
            
            tools = self._get_tools_from_config()
            if tools: 
                payload["tools"] = tools
            
            try:
                yield f"[STATUS]⏳ Анализ фазы через {active_model.split('/')[-1]}... (Шаг {execution_depth+1}/20)"
                
                response = requests.post(
                    f"{OPENROUTER_URL}/chat/completions", 
                    headers=self.headers, 
                    json=payload, 
                    stream=True, 
                    timeout=25
                )
                
                if response.status_code != 200:
                    current_model_idx += 1
                    continue

                text_buffer = ""
                raw_tool_calls = {} 
                is_tool_choice = False
                
                for line in response.iter_lines():
                    if line:
                        line_str = line.decode('utf-8').strip()
                        if line_str.startswith("data: "):
                            data_content = line_str[6:]
                            if data_content == "[DONE]": 
                                break
                            chunk = json.loads(data_content)
                            
                            choices = chunk.get("choices", [])
                            if not choices:
                                continue
                            delta = choices[0].get("delta", {})
                            
                            token = delta.get("content")
                            if token:
                                text_buffer += token
                                if not is_tool_choice:
                                    yield f"[TEXT]{token}"
                            
                            if "tool_calls" in delta:
                                is_tool_choice = True
                                for tchunk in delta["tool_calls"]:
                                    idx = tchunk.get("index", 0)
                                    if idx not in raw_tool_calls:
                                        raw_tool_calls[idx] = {"id": "", "name": "", "arguments": ""}
                                    
                                    if tchunk.get("id"):
                                        raw_tool_calls[idx]["id"] = tchunk["id"]
                                    if tchunk.get("function", {}).get("name"):
                                        raw_tool_calls[idx]["name"] = tchunk["function"]["name"]
                                    if tchunk.get("function", {}).get("arguments"):
                                        raw_tool_calls[idx]["arguments"] += tchunk["function"]["arguments"]

                if not raw_tool_calls and not text_buffer.strip():
                    current_model_idx += 1
                    continue

                if current_model_idx > 0:
                    self._rotate_pool_to_success(current_model_idx)

                if raw_tool_calls:
                    tool_calls_collected = []
                    assistant_tool_message = {"role": "assistant", "tool_calls": []}
                    
                    for idx, t in raw_tool_calls.items():
                        if t["name"]:
                            c_id = t["id"] if t["id"] else f"call_{int(time.time())}_{idx}"
                            tool_calls_collected.append({
                                "id": c_id,
                                "name": t["name"],
                                "arguments": t["arguments"]
                            })
                            assistant_tool_message["tool_calls"].append({
                                "id": c_id,
                                "type": "function",
                                "function": {"name": t["name"], "arguments": t["arguments"]}
                            })

                    if tool_calls_collected:
                        self.conversation.append(assistant_tool_message)
                        executed_results = self._execute_tool_calls(tool_calls_collected)
                        
                        for r in executed_results:
                            code_arg = r['args'].get('code', r['args'].get('command', str(r['args'])))
                            
                            yield (
                                f"[SYSTEM_SIGNAL]💻 ИНСТРУМЕНТ: {r['tool']}\n"
                                f"--- ЗАПУЩЕННЫЙ КОД/КОМАНДА ---\n{code_arg}\n"
                                f"--- РЕЗУЛЬТАТ ВЫПОЛНЕНИЯ ---\n{r['result']}\n"
                                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
                            )
                            
                            self.conversation.append({
                                "role": "tool",
                                "name": r['tool'],
                                "tool_call_id": r['id'],
                                "content": str(r['result'])
                            })
                        
                        # Шагаем глубже
                        for chunk in self.send_streaming_raw(prompt="", execution_depth=execution_depth + 1):
                            yield chunk
                else:
                    if text_buffer.strip():
                        self.conversation.append({"role": "assistant", "content": text_buffer})
                
                return

            except Exception:
                current_model_idx += 1
                time.sleep(0.5)
                continue
        
        yield "[STATUS]❌ Все шлюзы перегружены"
        yield "[TEXT]\n⚠️ Сбой каскада пула моделей. Ни одна модель не ответила."


class ElmaApp:
    def __init__(self):
        self.core = ElmaCore(self)
        self.chat = Chat()
        self.running = True

    def start(self):
        print("="*50)
        print("🧠 ЭЛЬМА с глубокой рефлексией сбоев готова!")
        print("="*50)
        self.core.scan_and_load_modules()
        fc_module = self.core.get_module("function_calling")
        if fc_module: 
            self.chat.set_fc_module(fc_module)
        self._show_commands()
        
        while self.running:
            try:
                user_input = input("\n[Валера] ").strip()
                if not user_input: 
                    continue
                if user_input.lower() in ['/exit', 'exit', 'quit', 'выход']: 
                    break
                if user_input == "/clear": 
                    self.chat.clear()
                    continue
                
                result = self.core.execute_command(user_input)
                if result:
                    print(f"[Эльма]\n{result}")
                    continue
                
                self.chat.send_streaming(user_input)
            except KeyboardInterrupt: 
                print("\n[LOG] Прервано Валерой.")
                continue
            except Exception as e: 
                print(f"\n[CRITICAL] Сбой цикла: {e}")

    def _show_commands(self):
        print("\nСПИСОК КОМАНД:")
        print("   /exit  - завершить")
        print("   /clear - очистить")


if __name__ == "__main__":
    app = ElmaApp()
    app.start()