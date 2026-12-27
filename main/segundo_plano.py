"""Cola limitada para sincronizaciones que no condicionan el acceso."""
import logging
from queue import Queue, Full
from threading import Lock, Thread

log = logging.getLogger(__name__)


class SegundoPlano:
    def __init__(self, workers=2, capacidad=64):
        self.cola = Queue(maxsize=capacidad)
        self.workers = workers
        self.lock = Lock()
        self.pendientes = set()
        self.iniciado = False

    def enviar(self, clave, funcion, *args):
        with self.lock:
            if clave in self.pendientes:
                return False
            if not self.iniciado:
                for i in range(self.workers):
                    Thread(target=self._trabajar, name=f"sincronizacion-{i}", daemon=True).start()
                self.iniciado = True
            self.pendientes.add(clave)
            try:
                self.cola.put_nowait((clave, funcion, args))
            except Full:
                self.pendientes.remove(clave)
                log.warning("Sincronización pospuesta: cola llena")
                return False
        return True

    def _trabajar(self):
        while True:
            clave, funcion, args = self.cola.get()
            try:
                funcion(*args)
            except Exception as exc:
                log.warning("Falló sincronización: %s", type(exc).__name__)
            finally:
                with self.lock:
                    self.pendientes.discard(clave)
                self.cola.task_done()
