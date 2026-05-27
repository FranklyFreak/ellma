# modules/smart_limiter.py
import hashlib
from elma_core import BaseModule

class SmartLimiter(BaseModule):
    def __init__(self, elma):
        super().__init__(elma)
        self.budget = 20
        self.history = {} # Хэш команды -> количество вызовов
        
    def get_description(self):
        return "Умный контроллер ресурсов (Smart Limiter). Предотвращает зацикливание."

    def can_proceed(self, tool_name, command, error_occurred=False):
        """
        Логика штрафов:
        - Новая команда: -0.5 очка (обучение)
        - Повтор команды: -1.0 очко
        - Команда с ошибкой: -1.5 очка
        """
        cmd_hash = hashlib.md5(f"{tool_name}:{command}".encode()).hexdigest()
        
        cost = 0.5
        if cmd_hash in self.history:
            cost = 1.0
        if error_occurred:
            cost += 0.5
            
        self.budget -= cost
        self.history[cmd_hash] = self.history.get(cmd_hash, 0) + 1
        
        return self.budget > 0, self.budget

    def reset_budget(self):
        self.budget = 20
        self.history = {}