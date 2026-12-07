"""Worker base: executa poll() em QThread e para sem travar a interface.

O estado de primeiro plano é controlado por `set_throttled()`: com a HUD oculta
ou em MODO STEALTH os pollers esperam intervalos longos no QWaitCondition;
`refresh()` (Alt+Space, troca de aba ou comando 'atualizar tudo') acorda a
thread e força uma coleta imediata.
"""

from PySide6.QtCore import QMutex, QObject, QThread, QWaitCondition, Signal


class Poller(QThread):
    updated = Signal(object)
    failed = Signal(str)

    def __init__(self, interval_ms, parent=None):
        super().__init__(parent)
        self.interval_ms = max(200, int(interval_ms))
        self.throttled_interval_ms = max(self.interval_ms * 10, 300000)
        self._mutex = QMutex()
        self._wake = QWaitCondition()
        self._active = True
        self._throttled = False
        self._force = False

    def poll(self):
        raise NotImplementedError

    def set_throttled(self, throttled):
        """Pausa/espaça a coleta sem encerrar a thread."""
        self._mutex.lock()
        self._throttled = bool(throttled)
        if not self._throttled:
            self._force = True
        self._wake.wakeAll()
        self._mutex.unlock()

    def refresh(self):
        """Acorda o QWaitCondition e executa poll() imediatamente."""
        self._mutex.lock()
        self._force = True
        self._wake.wakeAll()
        self._mutex.unlock()

    def stop(self):
        self._mutex.lock()
        self._active = False
        self._wake.wakeAll()
        self._mutex.unlock()
        if self.isRunning():
            self.wait(4000)

    def run(self):
        while True:
            self._mutex.lock()
            if not self._active:
                self._mutex.unlock()
                break
            throttled = self._throttled
            force = self._force
            self._force = False
            self._mutex.unlock()

            if throttled and not force:
                self._mutex.lock()
                if self._active and self._throttled and not self._force:
                    self._wake.wait(self._mutex, self.throttled_interval_ms)
                force = self._force
                self._force = False
                active = self._active
                self._mutex.unlock()
                if not active:
                    break
                if not force:
                    continue

            try:
                result = self.poll()
                self.updated.emit(result)
            except Exception as exc:  # nunca derruba a thread por causa de uma fonte
                self.failed.emit("%s: %s" % (type(exc).__name__, exc))
            self._mutex.lock()
            if self._active:
                self._wake.wait(self._mutex, self.interval_ms)
            self._force = False
            self._mutex.unlock()
