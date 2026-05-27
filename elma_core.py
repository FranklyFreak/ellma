# elma_core.py - Модульное ядро Эльмы
import os
import sys
import importlib.util
import inspect
from pathlib import Path
import hashlib
import time as time_module

class BaseModule:
    """Базовый класс для всех динамических модулей Эльмы"""
    
    def __init__(self, elma):
        self.elma = elma
        self.name = self.__class__.__name__
    
    def on_load(self):
        """Вызывается сразу после успешной сборки и загрузки модуля в ядро"""
        pass
    
    def get_description(self):
        """Возвращает текстовое описание назначения модуля"""
        return "Базовый модуль"
    
    def get_commands(self):
        """Возвращает список внутренних CLI-команд модуля"""
        return []
    
    def handle_command(self, command, args=None):
        """Интерфейс для перехвата и обработки системных команд ядра"""
        return None


class ElmaCore:
    """Ядро Эльмы - изолированное управление жизненным циклом модулей в RAM"""
    
    def __init__(self, elma_instance):
        self.elma = elma_instance
        self.modules = {}
        self.modules_dir = Path(__file__).parent / "modules"
        self.modules_dir.mkdir(exist_ok=True)
        
        # РЕШЕНИЕ: Реестр теперь полностью виртуальный. Живет строго в RAM.
        # Больше никаких физических .registry.json на жестком диске.
        self.loaded_modules = {}
        print("[LOG] Виртуальный реестр модулей развернут внутри оперативной памяти")
    
    def _get_file_hash(self, filepath):
        """Вычисляет MD5-хеш файла для отслеживания динамических изменений кода на лету"""
        try:
            with open(filepath, 'rb') as f:
                return hashlib.md5(f.read()).hexdigest()
        except IOError as e:
            print(f"[ERROR] Не удалось вычислить хеш-сумму файла {filepath.name}: {e}")
            return ""
    
    def scan_and_load_modules(self):
        """
        Сканирует директорию modules, отслеживает изменения через хеш-суммы в RAM,
        загружает новые модули и выполняет горячую перезагрузку (Hot Reload) измененных.
        """
        print("\n[LOG] Сканирование папки расширений на наличие новых конфигураций...")
        
        if not self.modules_dir.exists():
            print(f"[WARN] Директория {self.modules_dir} не найдена. Создание пустой папки.")
            self.modules_dir.mkdir(exist_ok=True)
            return []
            
        python_files = list(self.modules_dir.glob("*.py"))
        python_files = [f for f in python_files if f.name != "__init__.py"]
        
        print(f"[LOG] Обнаружено скриптов в директории: {len(python_files)}")
        for f in python_files:
            print(f"     - {f.name}")
            
        updated_or_new_modules = []
        
        for module_file in python_files:
            module_name = module_file.stem
            current_hash = self._get_file_hash(module_file)
            
            # Логика Hot Reload: если модуль уже в памяти, проверяем его хеш
            if module_name in self.loaded_modules:
                if self.loaded_modules[module_name].get('hash') == current_hash:
                    # Изменений нет — пропускаем сборку, экономя ресурсы
                    continue
                else:
                    print(f"   [HOT RELOAD] Обнаружены изменения в {module_name}.py. Пересборка...")
            else:
                print(f"   [COMPILING] Регистрация нового модуля: {module_name}...")
                
            updated_or_new_modules.append(module_name)
            self._load_single_module(module_file, module_name, current_hash)
        
        if updated_or_new_modules:
            print(f"[INFO] Модули успешно синхронизированы в RAM: {', '.join(updated_or_new_modules)}")
        else:
            print("[INFO] Все модули актуальны. Пересборка не требуется.")
            
        return updated_or_new_modules
    
    def _load_single_module(self, module_file, module_name, current_hash):
        """Динамически компилирует и импортирует Python-скрипт в изолированную область памяти ядра"""
        try:
            # Создаем изолированную спецификацию модуля
            spec = importlib.util.spec_from_file_location(
                f"modules.{module_name}", 
                module_file
            )
            if spec is None or spec.loader is None:
                print(f"  [ERROR] Не удалось создать спецификацию импорта для {module_name}")
                return
                
            module = importlib.util.module_from_spec(spec)
            
            # Жестко прописываем модуль в глобальный системный кэш Python для корректных относительных импортов
            sys.modules[f"modules.{module_name}"] = module
            
            # Выполняем код скрипта внутри контекста созданного модуля
            spec.loader.exec_module(module)
            
            is_valid_extension = False
            for name, obj in inspect.getmembers(module):
                if (inspect.isclass(obj) and 
                    issubclass(obj, BaseModule) and 
                    obj != BaseModule):
                    
                    # Инициализируем модуль, передавая ему ссылку на экземпляр Эльмы
                    module_instance = obj(self.elma)
                    self.modules[module_name] = module_instance
                    
                    # Фиксируем состояние модуля во внутреннем RAM-реестре
                    self.loaded_modules[module_name] = {
                        'hash': current_hash,
                        'loaded_at': time_module.time()
                    }
                    
                    # Вызываем триггер успешной инициализации самого модуля
                    module_instance.on_load()
                    print(f"  [SUCCESS] Модуль '{module_name}' инициализирован. Инфо: {module_instance.get_description()}")
                    is_valid_extension = True
                    break
            
            if not is_valid_extension:
                print(f"  [WARN] Скрипт {module_name}.py успешно выполнен, но в нем не найден класс, наследующий BaseModule")
                    
        except Exception as e:
            print(f"  [CRITICAL] Критическая ошибка парсинга или выполнения скрипта {module_name}: {e}")
            import traceback
            traceback.print_exc()
    
    def get_all_modules(self):
        """Возвращает словарь всех активных модулей из оперативной памяти"""
        return self.modules
    
    def get_module(self, name):
        """Возвращает конкретный модуль по его строковому имени"""
        return self.modules.get(name)
        
    def get_limiter(self):
        return self.get_module("smart_limiter")
    
    def execute_command(self, command, args=None):
        """Сканирует модули на перехват жестких CLI-команд (начинающихся на / или текстовых)"""
        for module in self.modules.values():
            if hasattr(module, 'handle_command'):
                try:
                    result = module.handle_command(command, args)
                    if result is not None:
                        return result
                except Exception as e:
                    print(f"[ERROR] Ошибка выполнения команды модулем {module.name}: {e}")
        return None