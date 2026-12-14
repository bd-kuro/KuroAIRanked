"""Every page of the app registers itself here with @page("route-name", ...).

Each module in this package is imported once (import_all) so its @page decorators run. One module per page or
small group of pages; modules never import each other's pages, only qt.widgets / qt.shell / qt.common."""
import importlib
import pkgutil
import traceback

ROUTES = {}
_loaded = False
BROKEN = {}      # module name -> traceback, when a page module fails to import (shown instead of crashing)


def page(*names):
    def deco(cls):
        for n in names:
            ROUTES[n] = cls
        return cls
    return deco


def import_all():
    global _loaded
    if _loaded:
        return
    _loaded = True
    for m in pkgutil.iter_modules(__path__):
        try:
            importlib.import_module(__name__ + "." + m.name)
        except Exception:
            BROKEN[m.name] = traceback.format_exc()
            traceback.print_exc()


def resolve(name):
    import_all()
    return ROUTES.get(name or "play") or (ROUTES.get("play") if not name else None)
