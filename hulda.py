# -*- coding: utf-8 -*-
"""Hulda — глаз в шапке 3D-окна открывает панель со списком вкладок.

По клику панель сворачивается штатным кликом по её шапке, а список
появляется на освободившемся месте прямо в N-панели.
Состояние вкладки показано только цветом кнопки.
"""

import bpy
import json
import math
import os

try:
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader

    _DRAW_OK = True
except Exception:  # pragma: no cover - без GPU/blf панель падает в обычный popup
    _DRAW_OK = False

bl_info = {
    "name": "Hulda",
    "author": "Brekka",
    "version": (1, 20, 0),
    "blender": (4, 2, 0),
    "location": "3D View > Header",
    "description": "Скрытие и возврат вкладок боковой панели (Hulda)",
    "category": "Interface",
}

_SELF = {"Hulda", "◉"}
_PROTECTED = {"Item"} | _SELF
_HIDDEN = {}
_DEFAULT = ("Animation", "Edit")
_SYNC = False
_RU = {
    "Item": "Элемент",
    "Tool": "Инструмент",
    "View": "Вид",
    "Animation": "Анимация",
    "Edit": "Правка",
    "3D Print": "3D Print",
    "Mold": "Mold",
    "Brekka": "Brekka",
}


def _mix(color, other, factor):
    return tuple(color[i] + (other[i] - color[i]) * factor for i in range(4))


def _ui_region(area):
    try:
        return next((r for r in area.regions if r.type == 'UI'), None)
    except Exception:
        return None


def _hwnd():
    try:
        import ctypes
        import os
        from ctypes import wintypes

        u = ctypes.windll.user32
        pid = os.getpid()
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def callback(hwnd, _param):
            proc = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(proc))
            if proc.value == pid:
                buf = ctypes.create_unicode_buffer(512)
                u.GetWindowTextW(hwnd, buf, 512)
                if buf.value and u.IsWindowVisible(hwnd):
                    found.append(hwnd)
            return True

        u.EnumWindows(callback, 0)
        return found[0] if found else None
    except Exception:
        return None


def _click_panel_header(area):
    """Клик по шапке верхней панели N-панели: свернуть/развернуть её."""
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return False
    try:
        ui = _ui_region(area)
        if ui is None or ui.width <= 8 or ui.height <= 8:
            return None
        hwnd = _hwnd()
        if not hwnd:
            return None
        u = ctypes.windll.user32
        rect = wintypes.RECT()
        u.GetClientRect(hwnd, ctypes.byref(rect))
        x = int(ui.x + 40)
        y = int(ui.y + ui.height - 16)
        if x < 0 or y < 0 or x >= rect.right or y >= rect.bottom:
            return None
        lp = ((rect.bottom - y) << 16) | (x & 0xFFFF)
        u.PostMessageW(hwnd, 0x0200, 0, lp)
        u.PostMessageW(hwnd, 0x0201, 1, lp)
        u.PostMessageW(hwnd, 0x0202, 0, lp)
        return (x, y)
    except Exception:
        return None


def _state_path():
    return os.path.join(bpy.utils.user_resource('CONFIG'), "hulda.json")


def _read_state():
    try:
        with open(_state_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("hidden"), list):
            return [str(x) for x in data["hidden"]]
    except Exception:
        pass
    return list(_DEFAULT)


def _write_state():
    try:
        with open(_state_path(), "w", encoding="utf-8") as f:
            json.dump({"hidden": sorted(_HIDDEN.keys())}, f,
                      ensure_ascii=False, indent=1)
    except Exception:
        pass


def _panels(cat=None):
    out = []
    for cls in list(bpy.types.Panel.__subclasses__()):
        try:
            if getattr(cls, "bl_space_type", "") != 'VIEW_3D':
                continue
            if getattr(cls, "bl_region_type", "") != 'UI':
                continue
            if not getattr(cls, "is_registered", False):
                continue
            c = getattr(cls, "bl_category", "")
            if cat is not None and c != cat:
                continue
            out.append(cls)
        except Exception:
            pass
    return out


def _hide(cat):
    if not cat or cat in _HIDDEN or cat in _PROTECTED:
        return
    classes = _panels(cat)
    if not classes:
        return
    for cls in classes:
        try:
            bpy.utils.unregister_class(cls)
            _HIDDEN.setdefault(cat, []).append(cls)
        except Exception:
            pass
    _write_state()


def _show(cat):
    classes = _HIDDEN.pop(cat, [])
    for cls in classes:
        try:
            bpy.utils.register_class(cls)
        except Exception:
            pass
    _write_state()


def _sync_tabs(context):
    global _SYNC
    scene = getattr(context, "scene", None)
    if scene is None or not hasattr(scene, "hulda_tabs"):
        return
    items = scene.hulda_tabs
    cats = set()
    for cls in _panels():
        cats.add(cls.bl_category)
    cats |= set(_HIDDEN.keys())
    cats -= _SELF
    _SYNC = True
    try:
        for it in list(items):
            if it.name not in cats:
                idx = items.find(it.name)
                if idx >= 0:
                    items.remove(idx)
        for cat in cats:
            idx = items.find(cat)
            if idx < 0:
                it = items.add()
                it.name = cat
            else:
                it = items[idx]
            it.visible = cat not in _HIDDEN
    finally:
        _SYNC = False


def _tab_update(self, context):
    if _SYNC or not self.name or self.name in _PROTECTED:
        return
    if self.visible:
        _show(self.name)
    else:
        _hide(self.name)


class HULDA_Tab(bpy.types.PropertyGroup):
    name: bpy.props.StringProperty()
    visible: bpy.props.BoolProperty(default=True, update=_tab_update)


def _apply_saved():
    for cat in _read_state():
        if cat in _PROTECTED:
            _show(cat)
            continue
        _hide(cat)
    try:
        _sync_tabs(bpy.context)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Overlay-панель по центру 3D-окна
# ---------------------------------------------------------------------------

class _Panel:
    PAD = 6.0
    ROW_H = 21.0
    ROW_GAP = 5.0
    SEP_H = 11.0
    RADIUS = 8.0
    FONT = 11.0
    ICON = 13.0
    SIDE_GAP = 10.0
    TAB_STRIP = 18.0
    HEADER_H = 40.0
    MIN_WIDTH = 140.0

    def __init__(self):
        self.area = None
        self.region = None
        self.region_ptr = None
        self.handler = None
        self.owner = None
        self.hover = -1
        self.collapsed_by_us = False
        self.pending_click = False
        self.click_xy = (0, 0)
        self.cache = None  # (panel_rect, [(row_rect, row), ...], scale)

    # -- вспомогательное ---------------------------------------------------
    @staticmethod
    def _ui_scale():
        try:
            scale = float(bpy.context.preferences.system.ui_scale)
        except Exception:
            return 1.0
        return scale if scale >= 0.5 else 1.0

    @staticmethod
    def _palette():
        try:
            themes = bpy.context.preferences.themes[0]
            ui = themes.user_interface
        except Exception:
            themes = None
            ui = None

        def pick(style, attr, fallback):
            try:
                col = getattr(getattr(ui, style), attr)
                return (float(col[0]), float(col[1]), float(col[2]), float(col[3]))
            except Exception:
                return fallback

        def panel(attr, fallback):
            try:
                col = getattr(themes, attr)
                return (float(col[0]), float(col[1]), float(col[2]), 1.0)
            except Exception:
                return fallback

        return {
            "side": panel("panel_back", (0.239, 0.239, 0.239, 1.0)),
            "bg": (0.185, 0.185, 0.185, 1.0),
            "border": pick("wcol_menu_back", "outline", (0.141, 0.141, 0.141, 1.0)),
            "btn": pick("wcol_regular", "inner", (0.329, 0.329, 0.329, 1.0)),
            "active": (0.286, 0.455, 0.722, 1.0),
            "text": pick("wcol_regular", "text", (0.902, 0.902, 0.902, 1.0)),
            "text_dim": pick("wcol_menu_back", "text", (0.6, 0.6, 0.6, 1.0)),
        }

    def _rows(self):
        scene = bpy.context.scene
        items = list(getattr(scene, "hulda_tabs", []) or []) if scene else []
        items = [it for it in items if it.name not in _SELF]
        top = [it for it in items if it.name in _PROTECTED]
        rest = [it for it in items if it.name not in _PROTECTED]
        rest.sort(key=lambda x: _RU.get(x.name, x.name))
        rows = [("tab", it.name, _RU.get(it.name, it.name), True, it.visible)
                for it in rest]
        # Защищённые вкладки — неактивной кнопкой в самом низу списка.
        rows += [("tab", it.name, _RU.get(it.name, it.name), False, True)
                 for it in top]
        rows.append(("sep", "", "", True, True))
        rows.append(("action", "show_all", "Показать все", True, True))
        return rows

    def _layout(self, region):
        scale = self._ui_scale()
        rows = self._rows()
        pad = self.PAD * scale
        row_h = self.ROW_H * scale
        gap = self.ROW_GAP * scale
        sep_h = self.SEP_H * scale

        left = self.SIDE_GAP * scale
        right = region.width - (self.SIDE_GAP + self.TAB_STRIP) * scale
        width = max(self.MIN_WIDTH * scale, right - left)
        right = left + width

        height = pad * 2.0 + gap * (len(rows) - 1)
        for row in rows:
            height += sep_h if row[0] == "sep" else row_h

        top = region.height - self.HEADER_H * scale
        top = max(top, height + 4.0 * scale)
        bottom = top - height
        panel = (left, bottom, right, top)

        items = []
        y = panel[3] - pad
        for row in rows:
            h = sep_h if row[0] == "sep" else row_h
            y -= h
            items.append(((panel[0] + pad, y, panel[2] - pad, y + h), row))
            y -= gap
        self.cache = (panel, items, scale)
        return self.cache

    def _hit(self, x, y):
        if not self.cache:
            return -1
        for idx, (rect, _row) in enumerate(self.cache[1]):
            if rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]:
                return idx
        return -1

    def _inside(self, x, y):
        if not self.cache:
            return False
        panel = self.cache[0]
        return panel[0] <= x <= panel[2] and panel[1] <= y <= panel[3]

    # -- отрисовка ---------------------------------------------------------
    @staticmethod
    def _fill(shader, verts, color):
        batch = batch_for_shader(shader, 'TRIS', {"pos": verts})
        shader.bind()
        shader.uniform_float("color", color)
        batch.draw(shader)

    @classmethod
    def _round_rect(cls, shader, x0, y0, x1, y1, radius, color, segments=12):
        radius = min(radius, (x1 - x0) * 0.5, (y1 - y0) * 0.5)
        pts = []
        corners = (
            (x1 - radius, y0 + radius, -90.0, 0.0),
            (x1 - radius, y1 - radius, 0.0, 90.0),
            (x0 + radius, y1 - radius, 90.0, 180.0),
            (x0 + radius, y0 + radius, 180.0, 270.0),
        )
        for cx, cy, a0, a1 in corners:
            for i in range(segments + 1):
                ang = math.radians(a0 + (a1 - a0) * i / segments)
                pts.append((cx + radius * math.cos(ang),
                            cy + radius * math.sin(ang)))
        center = ((x0 + x1) * 0.5, (y0 + y1) * 0.5)
        verts = []
        for i in range(len(pts)):
            verts.append(center)
            verts.append(pts[i])
            verts.append(pts[(i + 1) % len(pts)])
        cls._fill(shader, verts, color)

    @staticmethod
    def _text(x, y, text, size, color):
        font = 0
        blf.size(font, size)
        blf.color(font, color[0], color[1], color[2], color[3])
        blf.position(font, x, y, 0)
        blf.draw(font, text)

    def _button(self, shader, rect, scale, colors, active, hovered):
        x0, y0, x1, y1 = rect
        radius = self.RADIUS * scale
        fill = colors["active"] if active else colors["btn"]
        if hovered:
            fill = _mix(fill, (1.0, 1.0, 1.0, 1.0), 0.13)
        self._round_rect(shader, x0, y0, x1, y1, radius, fill)

    def _paint(self, region):
        if not _DRAW_OK:
            return
        panel, items, scale = self._layout(region)
        colors = self._palette()

        shader = None
        for name in ('UNIFORM_COLOR', '2D_UNIFORM_COLOR', 'POLYLINE_UNIFORM_COLOR'):
            try:
                shader = gpu.shader.from_builtin(name)
                break
            except Exception:
                shader = None
        if shader is None:
            return

        gpu.state.blend_set('ALPHA')
        radius = self.RADIUS * scale
        font_size = self.FONT * scale
        try:
            # Мягкая кромка, чтобы скругления не выглядели «покусанными».
            edge = list(colors["bg"])
            edge[3] = 0.35
            self._round_rect(shader, panel[0] - 1.0, panel[1] - 1.0,
                             panel[2] + 1.0, panel[3] + 1.0,
                             radius + 2.0, tuple(edge))
            self._round_rect(shader, panel[0], panel[1],
                             panel[2], panel[3], radius + 1.0, colors["bg"])

            for idx, (rect, row) in enumerate(items):
                kind = row[0]
                if kind == "sep" or rect[3] > panel[3] or rect[1] < panel[1]:
                    continue
                cy = (rect[1] + rect[3]) * 0.5
                label = row[2]
                enabled = row[3]

                if not enabled:
                    # Неактивная кнопка (вкладку нельзя скрыть).
                    fill = _mix(colors["btn"], colors["bg"], 0.65)
                    self._round_rect(shader, rect[0], rect[1], rect[2], rect[3],
                                     radius, fill)
                    blf.size(0, font_size)
                    tw = blf.dimensions(0, label)[0]
                    self._text((rect[0] + rect[2]) * 0.5 - tw * 0.5,
                               cy - font_size * 0.34, label, font_size,
                               colors["text_dim"])
                    continue

                active = bool(row[4]) if kind == "tab" else False
                self._button(shader, rect, scale, colors, active,
                             idx == self.hover)
                blf.size(0, font_size)
                tw = blf.dimensions(0, label)[0]
                self._text((rect[0] + rect[2]) * 0.5 - tw * 0.5,
                           cy - font_size * 0.34, label, font_size,
                           (1.0, 1.0, 1.0, 1.0) if active else colors["text"])
        finally:
            try:
                gpu.state.line_width_set(1.0)
            except Exception:
                pass
            try:
                gpu.state.blend_set('NONE')
            except Exception:
                pass

    def _draw(self):
        try:
            context = bpy.context
            region = getattr(context, "region", None)
            if region is None or self.region_ptr is None:
                return
            if region.as_pointer() != self.region_ptr:
                return
            self._paint(region)
        except Exception:
            pass

    # -- жизненный цикл ----------------------------------------------------
    def _tag_redraw(self):
        try:
            self.area.tag_redraw()
        except Exception:
            pass

    def open(self, context, area, region):
        self.close()
        self.area = area
        self.region = region
        self.region_ptr = region.as_pointer()
        self.hover = -1
        try:
            _sync_tabs(context)
        except Exception:
            pass
        self.handler = bpy.types.SpaceView3D.draw_handler_add(
            self._draw, (), 'UI', 'POST_PIXEL')
        self._tag_redraw()

    def close(self):
        if self.handler is not None:
            try:
                bpy.types.SpaceView3D.draw_handler_remove(self.handler, 'UI')
            except Exception:
                pass
            self.handler = None
        if self.collapsed_by_us:
            # Вернуть панель в развёрнутое состояние тем же кликом по шапке.
            try:
                _click_panel_header(self.area)
            except Exception:
                pass
        self.collapsed_by_us = False
        self.pending_click = False
        self.hover = -1
        self.cache = None
        self.owner = None
        area = self.area
        self.area = None
        self.region = None
        self.region_ptr = None
        try:
            if area is not None:
                area.tag_redraw()
        except Exception:
            pass

    def is_open(self):
        return self.handler is not None

    # -- события -----------------------------------------------------------
    def _mouse(self, event):
        region = self.region
        return (event.mouse_x - region.x, event.mouse_y - region.y)

    def _activate(self, idx, context):
        if not self.cache:
            return
        row = self.cache[1][idx][1]
        kind, name, _label, enabled = row[0], row[1], row[2], row[3]
        if kind == "action":
            for cat in list(_HIDDEN.keys()):
                _show(cat)
            _sync_tabs(context)
        elif kind == "tab" and enabled and name not in _PROTECTED:
            if name in _HIDDEN:
                _show(name)
            else:
                _hide(name)
            _sync_tabs(context)
        self._tag_redraw()

    def modal(self, op, context, event):
        try:
            if self.owner is not op or not self.is_open():
                return {'CANCELLED'}
            if self.pending_click and event.type == 'LEFTMOUSE' \
                    and event.value == 'PRESS':
                if (abs(event.mouse_x - self.click_xy[0]) < 40
                        and abs(event.mouse_y - self.click_xy[1]) < 40):
                    self.pending_click = False
                    return {'PASS_THROUGH'}
            if event.type == 'MOUSEMOVE':
                x, y = self._mouse(event)
                idx = self._hit(x, y)
                if idx != self.hover:
                    self.hover = idx
                    self._tag_redraw()
                return {'RUNNING_MODAL'}
            if event.type in {'LEFTMOUSE', 'RIGHTMOUSE'} and event.value == 'PRESS':
                x, y = self._mouse(event)
                if event.type == 'LEFTMOUSE':
                    idx = self._hit(x, y)
                    if idx >= 0:
                        self._activate(idx, context)
                        return {'RUNNING_MODAL'}
                if self._inside(x, y):
                    return {'RUNNING_MODAL'}
                self.close()
                return {'CANCELLED'}
            if event.type in {'ESC', 'RET', 'NUMPAD_ENTER'}:
                self.close()
                return {'CANCELLED'}
            if event.type in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE',
                              'WHEELINMOUSE', 'WHEELOUTMOUSE'}:
                return {'RUNNING_MODAL'}
            return {'RUNNING_MODAL'}
        except ReferenceError:
            self.close()
            return {'CANCELLED'}


_PANEL = _Panel()


class HULDA_OT_popup(bpy.types.Operator):
    bl_idname = "hulda.popup"
    bl_label = "Hulda"
    bl_description = "Список вкладок боковой панели"
    bl_options = {'REGISTER'}

    def invoke(self, context, event):
        area = getattr(context, "area", None)
        if _DRAW_OK and area is not None and area.type == 'VIEW_3D':
            space = area.spaces[0] if area.spaces else None
            if space is not None and not space.show_region_ui:
                # N-панель выключена — просто раскрываем её для настройки.
                space.show_region_ui = True
                area.tag_redraw()
                return {'FINISHED'}
            region = _ui_region(area)
            if region is not None:
                try:
                    point = _click_panel_header(area)
                    _PANEL.open(context, area, region)
                    _PANEL.owner = self
                    _PANEL.collapsed_by_us = point is not None
                    _PANEL.pending_click = point is not None
                    _PANEL.click_xy = point or (0, 0)
                    context.window_manager.modal_handler_add(self)
                    return {'RUNNING_MODAL'}
                except Exception:
                    _PANEL.close()
        return context.window_manager.invoke_popup(self, width=230)

    def modal(self, context, event):
        return _PANEL.modal(self, context, event)

    def draw(self, context):
        layout = self.layout
        scene = getattr(context, "scene", None)
        items = list(scene.hulda_tabs) if scene is not None and hasattr(scene, "hulda_tabs") else []
        items = [it for it in items if it.name not in _SELF]
        top = [it for it in items if it.name in _PROTECTED]
        rest = sorted((it for it in items if it.name not in _PROTECTED),
                      key=lambda x: _RU.get(x.name, x.name))
        for it in rest:
            op = layout.operator("hulda.toggle", text=_RU.get(it.name, it.name),
                                 depress=it.visible)
            op.category = it.name
        for it in top:
            row = layout.row()
            row.enabled = False
            row.operator("hulda.toggle", text=_RU.get(it.name, it.name))
        layout.separator()
        layout.operator("hulda.show_all", text="Показать все",
                        icon='RESTRICT_VIEW_OFF')

    def execute(self, context):
        return {'FINISHED'}


class HULDA_OT_toggle(bpy.types.Operator):
    bl_idname = "hulda.toggle"
    bl_label = "Вкладка"
    bl_description = "Скрыть или показать вкладку боковой панели"
    bl_options = {'REGISTER'}

    category: bpy.props.StringProperty()

    def execute(self, context):
        if not self.category or self.category in _PROTECTED:
            return {'CANCELLED'}
        if self.category in _HIDDEN:
            _show(self.category)
        else:
            _hide(self.category)
        _sync_tabs(context)
        return {'FINISHED'}


class HULDA_OT_show_all(bpy.types.Operator):
    bl_idname = "hulda.show_all"
    bl_label = "Показать все вкладки"
    bl_description = "Вернуть все скрытые вкладки"
    bl_options = {'REGISTER'}

    def execute(self, context):
        for cat in list(_HIDDEN.keys()):
            _show(cat)
        _sync_tabs(context)
        return {'FINISHED'}


def _draw_header(self, context):
    self.layout.operator("hulda.popup", text="", icon='HIDE_OFF')


@bpy.app.handlers.persistent
def _on_load(_dummy=None):
    try:
        _PANEL.close()
    except Exception:
        pass
    try:
        _apply_saved()
    except Exception:
        pass


@bpy.app.handlers.persistent
def _on_exit(*_args):
    try:
        _PANEL.close()
    except Exception:
        pass
    for cat in list(_HIDDEN.keys()):
        try:
            _show(cat)
        except Exception:
            pass


_CLASSES = (HULDA_Tab, HULDA_OT_popup, HULDA_OT_toggle, HULDA_OT_show_all)


def register():
    try:
        bpy.types.VIEW3D_HT_header.remove(_draw_header)
    except Exception:
        pass
    for cls in _CLASSES:
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
        bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, "hulda_tabs"):
        bpy.types.Scene.hulda_tabs = bpy.props.CollectionProperty(type=HULDA_Tab)
    bpy.types.VIEW3D_HT_header.append(_draw_header)
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)
    if _on_exit not in bpy.app.handlers.exit_pre:
        bpy.app.handlers.exit_pre.append(_on_exit)
    if not bpy.app.timers.is_registered(_apply_saved):
        bpy.app.timers.register(_apply_saved, first_interval=1.5)


def unregister():
    try:
        _PANEL.close()
    except Exception:
        pass
    if bpy.app.timers.is_registered(_apply_saved):
        bpy.app.timers.unregister(_apply_saved)
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if _on_exit in bpy.app.handlers.exit_pre:
        bpy.app.handlers.exit_pre.remove(_on_exit)
    try:
        bpy.types.VIEW3D_HT_header.remove(_draw_header)
    except Exception:
        pass
    for cat in list(_HIDDEN.keys()):
        _show(cat)
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass
