"""Flask 试织页：录入纹样/重复次数/浮线上限，按需查看布面并试改单格。"""

from threading import Lock

from flask import Flask, jsonify, render_template, request

from .fabric import (
    MAX_SAMPLE_COLS,
    MAX_SAMPLE_ROWS,
    MAX_SEARCH_LIMIT,
    MAX_VIEW,
    Fabric,
    FabricError,
)

_MISSING = object()


def _int_arg(data, name, default=_MISSING):
    """从 JSON 中取整数字段；缺省时用 default，未给默认值则报参数错误。"""
    v = data.get(name)
    if v is None:
        if default is _MISSING:
            raise FabricError(f"缺少参数 {name}")
        return default
    if isinstance(v, bool) or not isinstance(v, int):
        raise FabricError(f"{name} 必须是整数")
    return v


def create_app():
    app = Flask(__name__)
    state = {"fabric": None}
    lock = Lock()

    # ------------------------------------------------------------------ #
    # 序列化辅助
    # ------------------------------------------------------------------ #
    def seg_h(line, run):
        s, e, v = run
        return {
            "kind": "h",
            "row": line,
            "col_start": s,
            "col_end": e - 1,
            "start": [line, s],
            "end": [line, e - 1],
            "value": v,
            "length": e - s,
        }

    def seg_v(line, run):
        s, e, v = run
        return {
            "kind": "v",
            "col": line,
            "row_start": s,
            "row_end": e - 1,
            "start": [s, line],
            "end": [e - 1, line],
            "value": v,
            "length": e - s,
        }

    def require_fabric():
        fabric = state["fabric"]
        if fabric is None:
            raise FabricError("尚未建立布面，请先在上方录入纹样并开织")
        return fabric

    @app.errorhandler(FabricError)
    def handle_fabric_error(err):
        return jsonify({"error": str(err)}), 400

    # ------------------------------------------------------------------ #
    # 页面
    # ------------------------------------------------------------------ #
    @app.get("/")
    def index():
        return render_template(
            "index.html",
            max_view=MAX_VIEW,
            max_sample_rows=MAX_SAMPLE_ROWS,
            max_sample_cols=MAX_SAMPLE_COLS,
            max_search_limit=MAX_SEARCH_LIMIT,
        )

    # ------------------------------------------------------------------ #
    # API
    # ------------------------------------------------------------------ #
    @app.post("/api/fabric")
    def create_fabric():
        """建立一块新布面（录入纹样、横竖重复次数、浮线长度上限）。"""
        data = request.get_json(force=True, silent=True) or {}
        with lock:
            fabric = Fabric(
                data.get("pattern"),
                data.get("rep_h"),
                data.get("rep_w"),
                data.get("max_float"),
            )
            state["fabric"] = fabric
            return jsonify({"ok": True, "fabric": fabric.snapshot()})

    @app.get("/api/fabric")
    def get_fabric():
        with lock:
            fabric = require_fabric()
            return jsonify({"ok": True, "fabric": fabric.snapshot()})

    @app.post("/api/sample/find")
    def sample_find():
        """按样片在试织稿上找候选位置。

        ``{sample, col, start_row, limit}``：``col`` 是样片最左一根经线的列号，
        ``start_row`` 是起始纬号的查找范围下端，``limit`` 取纬号最小的前几个
        （默认 20，最多 ``MAX_SEARCH_LIMIT``）。返回候选总数和每个候选的
        左上角坐标 ``(row, col)``。
        """
        data = request.get_json(force=True, silent=True) or {}
        if "sample" not in data:
            raise FabricError("缺少参数 sample")
        with lock:
            fabric = require_fabric()
            col = _int_arg(data, "col")
            start_row = _int_arg(data, "start_row", 0)
            limit = _int_arg(data, "limit", 20)
            total, rows = fabric.find_sample(
                data["sample"], col, start_row, limit
            )
            return jsonify({
                "ok": True,
                "total": total,
                "limit": limit,
                "col": col,
                "candidates": [
                    {"row": r, "col": col, "corner": [r, col]} for r in rows
                ],
            })

    @app.post("/api/sample/verify")
    def sample_verify():
        """核对样片在指定左上角是否仍然成立（供翻格/撤改后复查已选位置）。"""
        data = request.get_json(force=True, silent=True) or {}
        if "sample" not in data:
            raise FabricError("缺少参数 sample")
        with lock:
            fabric = require_fabric()
            r0 = _int_arg(data, "row")
            c0 = _int_arg(data, "col")
            parsed = fabric.parse_sample(data["sample"])
            fits = fabric.sample_fits(r0, c0, parsed)
            ok = fits and fabric.sample_matches(r0, c0, parsed)
            mismatches = []
            if fits:
                actual = fabric.sample_col_values(r0, c0, parsed)
                for i, srow in enumerate(parsed):
                    for j, want in enumerate(srow):
                        if want is not None and actual[i][j] != want:
                            mismatches.append({
                                "r": r0 + i, "c": c0 + j,
                                "expected": want, "actual": actual[i][j],
                            })
            return jsonify({
                "ok": True,
                "matches": ok,
                "fits": fits,
                "corner": [r0, c0],
                "mismatches": mismatches,
            })

    @app.get("/api/view")
    def view():
        """返回从 (r0, c0) 起最多 30×30 格的窗口，及与窗口相交的超限整段。

        超限段按整行/整列计算（含窗外格），只按“是否与窗口相交”筛选，
        因此换到别处查看时，窗外改动造成的浮线照样计入。
        """
        with lock:
            fabric = require_fabric()
            r0 = request.args.get("r0", 0, type=int)
            c0 = request.args.get("c0", 0, type=int)
            rows = request.args.get("rows", MAX_VIEW, type=int)
            cols = request.args.get("cols", MAX_VIEW, type=int)
            if rows <= 0 or cols <= 0 or rows > MAX_VIEW or cols > MAX_VIEW:
                raise FabricError(f"窗口单边需在 1..{MAX_VIEW} 格之间")
            r0 = max(0, min(r0, fabric.height - 1))
            c0 = max(0, min(c0, fabric.width - 1))
            r1 = min(fabric.height, r0 + rows)
            c1 = min(fabric.width, c0 + cols)

            cells = [
                [fabric.value_at(r, c) for c in range(c0, c1)]
                for r in range(r0, r1)
            ]
            edited = []
            for r in range(r0, r1):
                line_edits = fabric.row_edits.get(r)
                if line_edits:
                    for c in line_edits:
                        if c0 <= c < c1:
                            edited.append((r - r0, c - c0))

            horizontal, vertical = [], []
            for r in range(r0, r1):
                for run in fabric.overlimit_intersecting("h", r, c0, c1):
                    horizontal.append(seg_h(r, run))
            for c in range(c0, c1):
                for run in fabric.overlimit_intersecting("v", c, r0, r1):
                    vertical.append(seg_v(c, run))

            return jsonify({
                "ok": True,
                "window": {"r0": r0, "c0": c0, "r1": r1, "c1": c1},
                "cells": cells,
                "edited": sorted(edited),
                "segments": {"horizontal": horizontal, "vertical": vertical},
            })

    @app.post("/api/cell/flip")
    def cell_flip():
        """点格翻转：只翻转所选位置，并回报该行、该列超限段的新增与消失。"""
        data = request.get_json(force=True, silent=True) or {}
        with lock:
            fabric = require_fabric()
            action, diff_h, diff_v = fabric.flip(
                int(data["r"]), int(data["c"])
            )
            return jsonify({
                "ok": True,
                "action": action,
                "value": fabric.value_at(action["r"], action["c"]),
                "edited": (
                    action["r"] in fabric.row_edits
                    and action["c"] in fabric.row_edits[action["r"]]
                ),
                "row_diff": diff_h,
                "col_diff": diff_v,
            })

    @app.post("/api/cell/revert")
    def cell_revert():
        """撤掉单格改动：该格恢复基础纹样值，并回报行、列超限段变化。"""
        data = request.get_json(force=True, silent=True) or {}
        with lock:
            fabric = require_fabric()
            action, diff_h, diff_v = fabric.revert(
                int(data["r"]), int(data["c"])
            )
            return jsonify({
                "ok": True,
                "action": action,
                "value": fabric.value_at(action["r"], action["c"]),
                "edited": False,
                "row_diff": diff_h,
                "col_diff": diff_v,
            })

    return app
