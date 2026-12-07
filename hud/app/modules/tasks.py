"""Lista 'Foco Hoje' persistida em tasks.json dentro da instalação local."""

import json
import os
import tempfile
import time

from ..config import ROOT


class TaskStore:
    """CRUD mínimo e atômico; chamado somente na thread da interface."""

    def __init__(self, path=None):
        self.path = str(path or (ROOT / "tasks.json"))

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                value = json.load(handle)
            if isinstance(value, dict):
                value = value.get("tasks", [])
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        except (OSError, ValueError):
            pass
        return []

    def save(self, items):
        payload = {"tasks": items[:50], "updated": time.strftime("%Y-%m-%d %H:%M:%S")}
        directory = os.path.dirname(self.path) or str(ROOT)
        os.makedirs(directory, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=directory, delete=False, suffix=".tmp")
        try:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.close()
            os.replace(handle.name, self.path)
        except (OSError, ValueError):
            try:
                handle.close()
            except Exception:
                pass
            try:
                os.unlink(handle.name)
            except OSError:
                pass

    @staticmethod
    def _new_id():
        return "%d-%d" % (int(time.time() * 1000), int(time.perf_counter() * 1000) % 1000)

    def add(self, text):
        value = " ".join(str(text or "").split())
        if not value:
            return self.load()
        items = self.load()
        items.append({
            "id": self._new_id(), "text": value[:160], "done": False,
            "created": time.strftime("%Y-%m-%d %H:%M"),
        })
        self.save(items)
        return items

    def toggle(self, task_id):
        items = self.load()
        for item in items:
            if str(item.get("id")) == str(task_id):
                item["done"] = not bool(item.get("done"))
                item["completed"] = time.strftime("%Y-%m-%d %H:%M") if item["done"] else ""
                break
        self.save(items)
        return items

    def remove(self, task_id):
        items = [item for item in self.load() if str(item.get("id")) != str(task_id)]
        self.save(items)
        return items
