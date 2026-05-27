# modules/web_interface.py - Веб-интерфейс для Эльмы
import os
import threading
import json
from flask import Flask, render_template, request, Response, jsonify
from elma_core import BaseModule

class WebInterface(BaseModule):
    """Веб-интерфейс для общения с Эльмой"""
    
    def __init__(self, elma):
        super().__init__(elma)
        # Указываем правильный путь к папке templates (на уровень выше)
        template_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'templates')
        self.app = Flask(__name__, template_folder=template_dir)
        self.port = 5050
        self.host = "127.0.0.1"
        self.server_thread = None
        self._setup_routes()
    
    def get_description(self):
        return "Веб-интерфейс (Flask) для общения с Эльмой"
    
    def get_commands(self):
        return [
            ("/web_start", "Запустить веб-интерфейс"),
            ("/web_stop", "Остановить веб-интерфейс"),
            ("/web_status", "Статус веб-интерфейса")
        ]
    
    def _setup_routes(self):
        """Настройка маршрутов Flask"""
        
        @self.app.route('/')
        def index():
            return render_template('index.html')
        
        @self.app.route('/api/chat', methods=['POST'])
        def chat():
            """API для чата с поддержкой стриминга"""
            data = request.json
            user_message = data.get('message', '')
            
            if not user_message:
                return jsonify({"error": "Пустое сообщение"}), 400
            
            def generate():
                """Генератор для streaming-ответа"""
                # Получаем стриминг ответ от Эльмы
                response_gen = self.elma.chat.send_streaming_raw(user_message)
                
                for chunk in response_gen:
                    if chunk.startswith("[STATUS]"):
                        status_text = chunk[8:]
                        yield f"data: {json.dumps({'status': status_text, 'done': False}, ensure_ascii=False)}\n\n"
                    elif chunk.startswith("[SYSTEM_SIGNAL]"):
                        sig_text = chunk[15:]
                        yield f"data: {json.dumps({'system_signal': sig_text, 'done': False}, ensure_ascii=False)}\n\n"
                    elif chunk.startswith("[TEXT]"):
                        text_chunk = chunk[6:]
                        yield f"data: {json.dumps({'text': text_chunk, 'done': False}, ensure_ascii=False)}\n\n"
                    else:
                        yield f"data: {json.dumps({'text': chunk, 'done': False}, ensure_ascii=False)}\n\n"
                
                yield f"data: {json.dumps({'done': True}, ensure_ascii=False)}\n\n"
            
            return Response(generate(), mimetype='text/event-stream')
        
        @self.app.route('/api/status', methods=['GET'])
        def status():
            """Проверка статуса"""
            return jsonify({"status": "ok", "model": self.elma.chat.model})
    
    def on_load(self):
        """При загрузке модуля автоматически запускаем веб-интерфейс"""
        print(f"   🌐 Веб-интерфейс будет доступен по адресу: http://{self.host}:{self.port}")
        self.start_server()
    
    def start_server(self):
        """Запуск Flask сервера в отдельном потоке"""
        if self.server_thread and self.server_thread.is_alive():
            return "🌐 Веб-интерфейс уже запущен"
        
        def run():
            self.app.run(host=self.host, port=self.port, debug=False, use_reloader=False)
        
        self.server_thread = threading.Thread(target=run, daemon=True)
        self.server_thread.start()
        return f"✅ Веб-интерфейс запущен на http://{self.host}:{self.port}"
    
    def stop_server(self):
        """Остановка сервера (заглушка, Flask сложно остановить из потока)"""
        return "⚠️ Для остановки перезапустите Эльму"
    
    def handle_command(self, command, args=None):
        """Обработка команд управления веб-интерфейсом"""
        if command == "/web_start":
            return self.start_server()
        elif command == "/web_status":
            if self.server_thread and self.server_thread.is_alive():
                return f"✅ Веб-интерфейс запущен на http://{self.host}:{self.port}"
            return "❌ Веб-интерфейс не запущен"
        elif command == "/web_stop":
            return self.stop_server()
        return None